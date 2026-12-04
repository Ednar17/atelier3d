"""W1 : un e-mail part tout de suite ou il est abandonné (« failed »), jamais remis à plus tard.

Plus de file d'attente des confirmations : chacune de ses versions a produit un défaut grave (file bloquée par
une adresse refusée, vidée par une panne, bloquée par une adresse non ASCII, double envoi)."""
import smtplib
import threading
import time

import pytest

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from app import tracking
from app.models import Order
from app.security import RateLimiter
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
    second = order_for(client, "deux@exemple.fr", product_item).json()      # plafond atteint : abandonnée
    assert move(client, first, "paid").status_code == 200
    assert move(client, first, "printing").status_code == 200
    assert events(client, first["id"]) == [("pending_payment", "sent"), ("paid", "sent"), ("printing", "sent")]
    assert events(client, second["id"]) == [("pending_payment", "failed")]
    assert len(mailer.sent) == 3


def test_au_dela_du_plafond_la_confirmation_est_abandonnee_jamais_remise(product_item, monkeypatch, caplog):
    import logging

    client = make_client(mail_limit_per_hour=2)
    client.app.state.mailer = mailer = FakeMailer()
    placed = [order_for(client, f"client{i}@exemple.fr", product_item).json() for i in range(4)]
    assert [to for to, _, _ in mailer.sent] == ["client0@exemple.fr", "client1@exemple.fr"]
    assert [events(client, p["id"]) for p in placed[2:]] == [[("pending_payment", "failed")]] * 2
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("plafond" in e and "non envoyée" in e for e in warnings), warnings
    later(monkeypatch)                                                # une heure plus tard
    after = order_for(client, "client4@exemple.fr", product_item).json()
    assert events(client, after["id"]) == [("pending_payment", "sent")]
    assert [to for to, _, _ in mailer.sent] == ["client0@exemple.fr", "client1@exemple.fr", "client4@exemple.fr"]
    assert [events(client, p["id"]) for p in placed[2:]] == [[("pending_payment", "failed")]] * 2   # jamais renvoyées


def test_aucun_releve_ni_tache_reguliere(product_item):
    """Plus de file : ni relevé appelable, ni fil qui tourne toutes les 60 s."""
    app = make_client().app
    with TestClient(app):
        assert not hasattr(app.state, "release_mail")
        assert not hasattr(app.state, "mail_release_seconds")
        assert "e-mails-en-attente" not in [t.name for t in threading.enumerate()]
    assert not hasattr(tracking, "release_held")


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


ECHECS = [smtplib.SMTPRecipientsRefused({"x@exemple.fr": (550, b"inconnu")}),
          smtplib.SMTPRecipientsRefused({"x@exemple.fr": (450, b"boite pleine")}),
          smtplib.SMTPNotSupportedError("SMTPUTF8 not supported by server"),          # G3 : adresse non ASCII
          smtplib.SMTPDataError(554, b"message refuse"),
          smtplib.SMTPAuthenticationError(535, b"mot de passe expire"),
          smtplib.SMTPServerDisconnected("coupure"),
          ConnectionRefusedError("injoignable"), RuntimeError("imprevu")]


@pytest.mark.parametrize("erreur", ECHECS, ids=lambda e: type(e).__name__)
def test_un_echec_d_envoi_ne_touche_que_cet_e_mail(product_item, erreur, caplog):
    """Adresse refusée, adresse non ASCII sans SMTPUTF8, panne, message refusé, toute exception : « failed » pour
    cet e-mail seul, erreur au journal, aucun nouvel essai ; les suivants partent normalement."""
    client = make_client(mail_limit_per_hour=10)
    client.app.state.mailer = mailer = Selon({"josé@exemple.fr": erreur})
    placed = [order_for(client, a, product_item).json() for a in ("a@exemple.fr", "josé@exemple.fr", "b@exemple.fr")]
    assert [events(client, p["id"]) for p in placed] == [[("pending_payment", "sent")], [("pending_payment", "failed")],
                                                         [("pending_payment", "sent")]]
    assert [to for to, _, _ in mailer.sent] == ["a@exemple.fr", "b@exemple.fr"]
    assert mailer.essais == 1                                         # jamais réessayée
    assert "e-mail non envoyé" in caplog.text
    order_for(client, "c@exemple.fr", product_item)
    assert mailer.essais == 1 and len(mailer.sent) == 3


def test_m4_une_confirmation_ne_part_jamais_deux_fois(product_item):
    """La tâche d'envoi relancée pour un événement déjà traité (envoyé ou abandonné) n'envoie rien."""
    client = make_client(mail_limit_per_hour=10)
    client.app.state.mailer = mailer = FakeMailer()
    placed = order_for(client, "a@exemple.fr", product_item).json()
    with Session(client.app.state.engine) as s:
        event_id = s.get(Order, placed["id"]).events[0].id
    budget = RateLimiter(10, window_seconds=3600)
    tracking.notify(sessionmaker(client.app.state.engine), mailer, event_id, "http://test/", budget)
    tracking.notify(sessionmaker(client.app.state.engine), mailer, event_id, "http://test/")
    assert len(mailer.sent) == 1
    assert events(client, placed["id"]) == [("pending_payment", "sent")]


def test_une_ancienne_confirmation_en_attente_n_est_jamais_envoyee(product_item):
    """Base mise à niveau avec des confirmations restées « pending » (ancienne file) : elles le restent, ne partent
    ni au démarrage, ni avec la commande suivante."""
    client = make_client()
    client.app.state.mailer = mailer = FakeMailer()
    old = order_for(client, "ancien@exemple.fr", product_item).json()
    with Session(client.app.state.engine) as s:
        s.get(Order, old["id"]).events[0].email_status = "pending"
        s.commit()
    mailer.sent.clear()
    with TestClient(client.app) as started:
        started.app.state.mailer = mailer
        assert order_for(started, "nouveau@exemple.fr", product_item).status_code == 201
    assert [to for to, _, _ in mailer.sent] == ["nouveau@exemple.fr"]
    assert events(client, old["id"]) == [("pending_payment", "pending")]


# ── Revue Fable 6 ──────────────────────────────────────────────────────────
def test_paiement_en_ligne_recu_hors_plafond(product_item):
    """L'e-mail « payée » d'un paiement en ligne reçu part même quand le plafond des confirmations est atteint."""
    client = admin_client(payment_provider="simulation", mail_limit_per_hour=1)
    client.app.state.mailer = mailer = FakeMailer()
    order_for(client, "a@exemple.fr", product_item)                    # remplit le plafond
    b = order_for(client, "b@exemple.fr", product_item).json()
    assert events(client, b["id"]) == [("pending_payment", "failed")]
    url = client.post(f"/api/orders/{b['id']}/pay", json={"token": b["trackingToken"]}).json()["url"]
    assert client.get(url, follow_redirects=False).status_code == 303
    assert events(client, b["id"]) == [("pending_payment", "failed"), ("paid", "sent")]
    assert [to for to, _, _ in mailer.sent] == ["a@exemple.fr", "b@exemple.fr"]


def test_les_echecs_d_envoi_ne_consomment_pas_le_plafond(product_item):
    """N échecs (SMTP en panne) puis le serveur revient : les confirmations suivantes partent sous le plafond."""
    client = make_client(mail_limit_per_hour=2)
    client.app.state.mailer = mailer = FakeMailer(fail=True)
    failed = [order_for(client, f"panne{i}@exemple.fr", product_item).json() for i in range(3)]
    assert [events(client, p["id"]) for p in failed] == [[("pending_payment", "failed")]] * 3
    mailer.fail = False
    placed = [order_for(client, f"c{i}@exemple.fr", product_item).json() for i in range(3)]
    assert [events(client, p["id"]) for p in placed] == [[("pending_payment", "sent")]] * 2 + \
        [[("pending_payment", "failed")]]                                # le plafond compte les envois réussis
    assert [to for to, _, _ in mailer.sent] == ["c0@exemple.fr", "c1@exemple.fr"]


def test_une_erreur_de_composition_donne_failed(product_item, monkeypatch, caplog):
    """Toute exception, composition du message comprise : « failed » + journal, plafond intact."""
    client = make_client(mail_limit_per_hour=1)
    client.app.state.mailer = mailer = FakeMailer()

    def casse(*args):
        raise KeyError("statut sans message")

    monkeypatch.setattr(tracking, "compose", casse)
    first = order_for(client, "a@exemple.fr", product_item).json()
    assert events(client, first["id"]) == [("pending_payment", "failed")]
    assert "e-mail non envoyé" in caplog.text
    monkeypatch.undo()
    second = order_for(client, "b@exemple.fr", product_item).json()
    assert events(client, second["id"]) == [("pending_payment", "sent")]
    assert [to for to, _, _ in mailer.sent] == ["b@exemple.fr"]
