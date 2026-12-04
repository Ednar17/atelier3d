"""U2 : le plafond global d'e-mails ne fait jamais perdre un e-mail légitime."""
import smtplib
import time

import pytest

from fastapi.testclient import TestClient

from app.settings import load_settings
from tests.conftest import make_client
from tests.functional.test_admin import PASSWORD, admin_client
from tests.functional.test_tracking import FakeMailer, events, move, order_for


def later(monkeypatch, seconds=3601):
    moment = time.monotonic() + seconds
    monkeypatch.setattr(time, "monotonic", lambda: moment)


def test_e_mails_du_gerant_et_du_paiement_hors_plafond(product_item):
    client = admin_client(mail_limit_per_hour=1)
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    client.app.state.mailer = mailer = FakeMailer()
    first = order_for(client, "un@exemple.fr", product_item).json()
    second = order_for(client, "deux@exemple.fr", product_item).json()      # plafond atteint : en attente
    assert move(client, first, "paid").status_code == 200
    assert move(client, first, "printing").status_code == 200
    assert events(client, first["id"]) == [("pending_payment", "sent"), ("paid", "sent"), ("printing", "sent")]
    assert events(client, second["id"]) == [("pending_payment", "pending")]
    assert len(mailer.sent) == 3


def test_confirmation_retenue_part_ensuite_dans_l_ordre(product_item, monkeypatch):
    client = make_client(mail_limit_per_hour=2)
    client.app.state.mailer = mailer = FakeMailer()
    placed = [order_for(client, f"client{i}@exemple.fr", product_item).json() for i in range(5)]
    assert [to for to, _, _ in mailer.sent] == ["client0@exemple.fr", "client1@exemple.fr"]
    assert [events(client, p["id"]) for p in placed[2:]] == [[("pending_payment", "pending")]] * 3
    assert client.app.state.release_mail() == 0                       # toujours dans l'heure : rien ne part
    later(monkeypatch)                                                # une heure plus tard, sans le gérant
    assert client.app.state.release_mail() == 2                       # les deux plus anciennes, dans l'ordre
    assert [to for to, _, _ in mailer.sent][2:] == ["client2@exemple.fr", "client3@exemple.fr"]
    assert events(client, placed[2]["id"]) == [("pending_payment", "sent")]
    assert events(client, placed[4]["id"]) == [("pending_payment", "pending")]


def test_les_confirmations_en_attente_partent_seules(product_item, monkeypatch, tmp_path):
    """Sans aucune requête : la tâche de fond du site les envoie dès que le plafond le permet. Base dans un
    fichier : la tâche de fond a sa propre connexion, comme en production."""
    app = make_client(mail_limit_per_hour=1, public_url="https://atelier.example",
                      database_url=f"sqlite:///{(tmp_path / 'a.db').as_posix()}").app
    app.state.mail_release_seconds = 0.01
    with TestClient(app) as client:
        app.state.mailer = mailer = FakeMailer()
        placed = [order_for(client, f"client{i}@exemple.fr", product_item).json() for i in range(2)]
        later(monkeypatch)
        for _ in range(500):
            if len(mailer.sent) == 2:
                break
            time.sleep(0.01)
    assert [to for to, _, _ in mailer.sent] == ["client0@exemple.fr", "client1@exemple.fr"]
    assert events(client, placed[1]["id"]) == [("pending_payment", "sent")]
    assert "https://atelier.example/suivi/" in mailer.sent[1][2]


def test_une_adresse_ip_ne_consomme_pas_le_plafond_seule(product_item):
    client = make_client(order_limit_per_hour=3, trust_proxy=True)
    client.app.state.mailer = FakeMailer()
    codes = [order_for(client, f"c{i}@exemple.fr", product_item, ip="203.0.113.9").status_code for i in range(4)]
    assert codes == [201, 201, 201, 429]
    assert order_for(client, "c9@exemple.fr", product_item, ip="198.51.100.1").status_code == 201


def test_limite_par_boite_seulement_si_les_e_mails_sont_actifs(product_item):
    client = make_client(order_email_limit_per_hour=1)               # e-mails désactivés
    codes = [order_for(client, "meme@exemple.fr", product_item).status_code for _ in range(3)]
    assert codes == [201, 201, 201]


def test_limite_par_heure_reglable(monkeypatch):
    monkeypatch.setenv("ORDER_LIMIT_PER_HOUR", "7")
    assert load_settings().order_limit_per_hour == 7


def test_une_panne_de_la_tache_de_fond_est_journalisee_et_elle_continue(caplog):
    import threading

    app = make_client().app
    app.state.mail_release_seconds = 0.01
    calls = []
    twice = threading.Event()

    def failing():
        calls.append(1)
        if len(calls) >= 2:
            twice.set()
        raise RuntimeError("base indisponible")

    app.state.release_mail = failing
    with TestClient(app):
        assert twice.wait(5)
    assert "e-mails en attente" in caplog.text


# ── U2, suite (revue Fable 4, audit 5) ─────────────────────────────────────
def retenue(**overrides):
    """Plafond de 1 : la confirmation de « a » part, celle de « b » est retenue."""
    client = admin_client(mail_limit_per_hour=1, **overrides)
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    client.app.state.mailer = mailer = FakeMailer()
    a = order_for(client, "a@exemple.fr", {"type": "product", "id": "crochet", "color": "noir", "qty": 1}).json()
    b = order_for(client, "b@exemple.fr", {"type": "product", "id": "crochet", "color": "noir", "qty": 1}).json()
    assert events(client, b["id"]) == [("pending_payment", "pending")]
    return client, mailer, a, b


def test_g1_une_panne_smtp_ne_perd_pas_la_confirmation_retenue(monkeypatch):
    client, mailer, _, b = retenue()
    later(monkeypatch)
    mailer.fail = True
    assert client.app.state.release_mail() == 0                       # SMTP en panne : nouvel essai plus tard
    assert events(client, b["id"]) == [("pending_payment", "pending")]
    client.app.state.mailer = FakeMailer(enabled=False)               # envoi coupé : rien ne bouge, rien ne se perd
    assert client.app.state.release_mail() == 0
    assert events(client, b["id"]) == [("pending_payment", "pending")]
    client.app.state.mailer = mailer
    mailer.fail = False
    assert client.app.state.release_mail() == 1                       # la panne n'a pas consommé le plafond
    assert events(client, b["id"]) == [("pending_payment", "sent")]


def test_m1_l_etat_a_envoyer_est_en_base_des_la_commande(product_item, monkeypatch):
    """Arrêt juste après le 201 (la tâche de fond ne tourne jamais) : la reprise régulière l'envoie."""
    import app.main

    monkeypatch.setattr(app.main, "notify", lambda *args: None)
    client = make_client()
    client.app.state.mailer = mailer = FakeMailer()
    placed = order_for(client, "c@exemple.fr", product_item).json()
    assert events(client, placed["id"]) == [("pending_payment", "pending")]
    assert client.app.state.release_mail() == 1
    assert [to for to, _, _ in mailer.sent] == ["c@exemple.fr"]
    assert client.app.state.release_mail() == 0                       # jamais deux fois


def test_m2_confirmation_retenue_non_envoyee_si_la_commande_a_change(monkeypatch):
    client, mailer, _, b = retenue()
    assert move(client, b, "paid").status_code == 200                 # le client a payé entre-temps
    later(monkeypatch)
    assert client.app.state.release_mail() == 0
    assert events(client, b["id"]) == [("pending_payment", "skipped"), ("paid", "sent")]
    assert [s for to, s, _ in mailer.sent if to == "b@exemple.fr" and "attente" in s.lower()] == []


def test_fable4_aucun_fil_n_attend_pendant_un_envoi_smtp(product_item, monkeypatch, tmp_path):
    """Un envoi SMTP lent ne retient aucun autre fil : un deuxième relevé rend la main aussitôt."""
    import threading

    client = make_client(mail_limit_per_hour=1, database_url=f"sqlite:///{(tmp_path / 'a.db').as_posix()}")
    client.app.state.mailer = FakeMailer()
    order_for(client, "a@exemple.fr", product_item)
    order_for(client, "b@exemple.fr", product_item)                   # retenue
    later(monkeypatch)
    entered, go = threading.Event(), threading.Event()

    class Slow(FakeMailer):
        def send(self, to, subject, body):
            entered.set()
            go.wait(10)
            super().send(to, subject, body)

    client.app.state.mailer = slow = Slow()
    first = threading.Thread(target=client.app.state.release_mail)
    first.start()
    assert entered.wait(5)
    second = threading.Thread(target=client.app.state.release_mail)
    second.start()
    second.join(2)
    done = not second.is_alive()
    go.set()
    first.join(10)
    second.join(10)
    assert done                                                       # n'a pas attendu l'envoi SMTP
    assert [to for to, _, _ in slow.sent] == ["b@exemple.fr"]         # envoyé une seule fois


# ── V1 : un e-mail qui échoue ne bloque jamais les suivants (audit 5, G2) ──────
class Selon(FakeMailer):
    """SMTP qui échoue pour certaines adresses (exception donnée), envoie les autres."""

    def __init__(self, erreurs):
        super().__init__()
        self.erreurs, self.essais = erreurs, 0

    def send(self, to, subject, body):
        if to in self.erreurs:
            self.essais += 1
            raise self.erreurs[to]
        super().send(to, subject, body)


def en_file(monkeypatch, product_item, *adresses, **overrides):
    """Commandes dont la confirmation attend en base (« pending »), aucun envoi encore tenté."""
    import app.main
    from app import tracking

    monkeypatch.setattr(app.main, "notify", lambda *args: None)
    monkeypatch.setattr(tracking, "_attempts", {})                   # essais comptés en mémoire : base neuve
    client = make_client(**overrides)
    client.app.state.mailer = FakeMailer()
    return client, [order_for(client, a, product_item).json() for a in adresses]


def refus(adresse, code):
    return smtplib.SMTPRecipientsRefused({adresse: (code, b"refus")})


def test_v1_adresse_refusee_en_tete_de_file_les_suivantes_partent(monkeypatch, product_item):
    client, placed = en_file(monkeypatch, product_item, "inconnu@exemple.fr", "plein@exemple.fr", "b@exemple.fr",
                             "c@exemple.fr")
    client.app.state.mailer = mailer = Selon({"inconnu@exemple.fr": refus("inconnu@exemple.fr", 550),
                                              "plein@exemple.fr": refus("plein@exemple.fr", 552)})
    assert client.app.state.release_mail() == 2
    assert [to for to, _, _ in mailer.sent] == ["b@exemple.fr", "c@exemple.fr"]
    assert events(client, placed[0]["id"]) == [("pending_payment", "failed")]     # lisible par le gérant
    assert events(client, placed[1]["id"]) == [("pending_payment", "failed")]
    assert client.app.state.release_mail() == 0                                    # refus définitif : plus d'essai
    assert len(mailer.sent) == 2


class Panne(FakeMailer):
    """Serveur d'e-mails en panne pour tout le monde."""

    def __init__(self, erreur):
        super().__init__()
        self.erreur = erreur

    def send(self, to, subject, body):
        raise self.erreur


PANNES = [smtplib.SMTPAuthenticationError(535, b"mot de passe expire"),
          smtplib.SMTPSenderRefused(550, b"expediteur refuse", "atelier@exemple.fr"),
          smtplib.SMTPConnectError(554, b"connexion refusee"), smtplib.SMTPHeloError(554, b"HELO"),
          smtplib.SMTPServerDisconnected("coupure"), smtplib.SMTPResponseException(421, b"plus tard"),
          ConnectionRefusedError("injoignable"), TimeoutError("delai depasse")]


@pytest.mark.parametrize("erreur", PANNES, ids=lambda e: type(e).__name__)
def test_v1_une_panne_du_serveur_ne_vide_pas_la_file(monkeypatch, product_item, erreur, caplog):
    """Authentification, expéditeur, connexion, serveur : passagère pour tous, aucun essai compté, plafond intact."""
    client, placed = en_file(monkeypatch, product_item, "a@exemple.fr", "b@exemple.fr", mail_limit_per_hour=2)
    client.app.state.mailer = Panne(erreur)
    for _ in range(30):
        later(monkeypatch, 3600)
        assert client.app.state.release_mail() == 0
    assert [events(client, p["id"]) for p in placed] == [[("pending_payment", "pending")]] * 2
    assert "serveur d'e-mails indisponible" in caplog.text
    client.app.state.mailer = mailer = FakeMailer()                   # le serveur répond de nouveau
    assert client.app.state.release_mail() == 2                       # plafond de 2 non consommé par la panne
    assert [to for to, _, _ in mailer.sent] == ["a@exemple.fr", "b@exemple.fr"]


def test_v1_refus_passager_d_un_destinataire_puis_reprise(monkeypatch, product_item):
    client, placed = en_file(monkeypatch, product_item, "a@exemple.fr", "b@exemple.fr")
    client.app.state.mailer = Selon({"a@exemple.fr": refus("a@exemple.fr", 450)})
    assert client.app.state.release_mail() == 1                       # b part, a ne le retient pas
    assert [events(client, p["id"]) for p in placed] == [[("pending_payment", "pending")],
                                                         [("pending_payment", "sent")]]
    client.app.state.mailer = mailer = FakeMailer()
    later(monkeypatch, 5 * 60)
    assert client.app.state.release_mail() == 1
    assert [to for to, _, _ in mailer.sent] == ["a@exemple.fr"]


def test_v1_vingt_essais_espaces_de_cinq_minutes(monkeypatch, product_item):
    """Des relevés rapprochés (une commande chacun) ne comptent qu'un essai par période de 5 minutes."""
    client, placed = en_file(monkeypatch, product_item, "a@exemple.fr")
    client.app.state.mailer = mailer = Selon({"a@exemple.fr": refus("a@exemple.fr", 451)})
    for essai in range(1, 21):
        for _ in range(5):
            client.app.state.release_mail()
        assert mailer.essais == essai
        assert events(client, placed[0]["id"]) == [("pending_payment", "failed" if essai == 20 else "pending")]
        later(monkeypatch, 5 * 60)
    client.app.state.release_mail()
    assert mailer.essais == 20


def test_v1_borne_de_24_heures(monkeypatch, product_item):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy.orm import Session

    from app.models import Order

    def age(order_id, delta):
        with Session(client.app.state.engine) as s:
            s.get(Order, order_id).events[0].at = datetime.now(UTC) - delta
            s.commit()

    client, placed = en_file(monkeypatch, product_item, "a@exemple.fr", "b@exemple.fr")
    client.app.state.mailer = mailer = Selon({"a@exemple.fr": refus("a@exemple.fr", 451)})
    age(placed[0]["id"], timedelta(hours=23, minutes=50))
    assert client.app.state.release_mail() == 1
    assert events(client, placed[0]["id"]) == [("pending_payment", "pending")]
    age(placed[0]["id"], timedelta(hours=24, minutes=1))
    later(monkeypatch, 5 * 60)
    assert client.app.state.release_mail() == 0
    assert events(client, placed[0]["id"]) == [("pending_payment", "failed")]
    assert [to for to, _, _ in mailer.sent] == ["b@exemple.fr"]


def test_v1_element_poison_ne_bloque_pas_la_file(monkeypatch, product_item, caplog):
    from app import tracking

    real = tracking.compose

    def compose(order, status, base_url):
        if order.customer_email == "poison@exemple.fr":
            raise KeyError("état inconnu")
        return real(order, status, base_url)

    monkeypatch.setattr(tracking, "compose", compose)
    client, placed = en_file(monkeypatch, product_item, "poison@exemple.fr", "b@exemple.fr")
    client.app.state.mailer = mailer = FakeMailer()
    assert client.app.state.release_mail() == 1
    assert events(client, placed[0]["id"]) == [("pending_payment", "failed")]
    assert [to for to, _, _ in mailer.sent] == ["b@exemple.fr"]
    assert "illisible" in caplog.text
