"""Suivi des commandes : états, historique, page publique, e-mails (SMTP simulé)."""
import smtplib
from datetime import UTC, datetime

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.db import init_db, make_engine
from app.mailer import Mailer
from app.models import Order, OrderEvent
from app.settings import Settings
from app.tracking import STATUSES, TRANSITIONS, compose, notify
from tests.conftest import CONTACT, make_client
from tests.functional.test_admin import PASSWORD, admin_client


class FakeMailer:
    """Remplace le serveur SMTP : garde les messages, ou échoue sur demande."""

    def __init__(self, enabled=True, fail=False):
        self.enabled, self.fail, self.sent = enabled, fail, []

    def send(self, to, subject, body):
        if self.fail:
            raise smtplib.SMTPException("serveur injoignable")
        self.sent.append((to, subject, body))


@pytest.fixture
def admin():
    client = admin_client()
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    client.app.state.mailer = FakeMailer()
    return client


def place(client, *items):
    r = client.post("/api/orders", json={"contact": CONTACT, "items": list(items)})
    assert r.status_code == 201
    return r.json()


def move(client, order, status, **extra):
    return client.put(f"/api/admin/orders/{order['id']}/status", json={"status": status, **extra})


def events(client, order_id):
    with Session(client.app.state.engine) as s:
        return [(e.status, e.email_status) for e in s.get(Order, order_id).events]


# ── États et transitions ───────────────────────────────────────────────────
def test_parcours_complet_horodate_avec_un_e_mail_a_chaque_etape(admin, product_item):
    order = place(admin, product_item)
    for status in ("paid", "printing", "shipped", "done"):
        r = move(admin, order, status, **({"trackingNumber": "6A123456789"} if status == "shipped" else {}))
        assert r.status_code == 200 and r.json()["status"] == status
    out = r.json()
    assert out["next"] == [] and out["trackingNumber"] == "6A123456789"
    assert [e["status"] for e in out["events"]] == ["pending_payment", "paid", "printing", "shipped", "done"]
    assert all(e["at"] for e in out["events"])
    assert events(admin, order["id"]) == [(s, "sent") for s in ("pending_payment", "paid", "printing", "shipped", "done")]
    mails = admin.app.state.mailer.sent
    assert [to for to, _, _ in mails] == [CONTACT["email"]] * 5
    assert "attente de paiement" in mails[0][1] and "expédiée" in mails[3][1]
    assert "6A123456789" in mails[3][2]
    assert f"/suivi/{order['trackingToken']}" in mails[0][2]


def test_retrait_a_l_atelier_et_annulation(admin, product_item):
    order = place(admin, product_item)
    move(admin, order, "paid")
    move(admin, order, "printing")
    assert move(admin, order, "ready").json()["next"] == ["done"]
    other = place(admin, product_item)
    assert move(admin, other, "cancelled").json()["next"] == []


@pytest.mark.parametrize("path, status", [
    ([], "printing"), ([], "done"), ([], "shipped"), (["paid", "printing", "shipped"], "cancelled"),
    (["cancelled"], "paid"), ([], "pending_payment"),
])
def test_transitions_interdites_refusees_sans_rien_changer(admin, product_item, path, status):
    order = place(admin, product_item)
    for step in path:
        move(admin, order, step)
    before = events(admin, order["id"])
    r = move(admin, order, status)
    assert r.status_code == 409 and "impossible" in r.json()["error"]
    assert events(admin, order["id"]) == before


def test_tableau_des_transitions_coherent():
    assert set(TRANSITIONS) == set(STATUSES)
    assert all(set(targets) <= set(STATUSES) for targets in TRANSITIONS.values())


@pytest.mark.parametrize("body", [{"status": "volee"}, {"status": "paid", "trackingNumber": "x" * 101}, {"status": "paid", "x": 1}])
def test_saisie_d_etat_invalide(admin, product_item, body):
    order = place(admin, product_item)
    assert admin.put(f"/api/admin/orders/{order['id']}/status", json=body).status_code == 422


def test_commande_inconnue(admin):
    unknown = "00000000-0000-4000-8000-000000000000"
    assert admin.put(f"/api/admin/orders/{unknown}/status", json={"status": "paid"}).status_code == 404
    assert admin.put(f"/api/admin/orders/{unknown}/note", json={"note": "x"}).status_code == 404


def test_le_numero_de_suivi_n_est_garde_qu_a_l_expedition(admin, product_item):
    order = place(admin, product_item)
    assert move(admin, order, "paid", trackingNumber="ignoré").json()["trackingNumber"] == ""


def test_changer_l_etat_exige_une_session_et_la_meme_origine(admin, product_item):
    order = place(admin, product_item)
    r = admin.put(f"/api/admin/orders/{order['id']}/status", json={"status": "paid"}, headers={"origin": "https://pirate.example"})
    assert r.status_code == 403
    anonymous = admin_client()
    assert anonymous.put(f"/api/admin/orders/{order['id']}/status", json={"status": "paid"}).status_code == 401


# ── Note interne, filtre ───────────────────────────────────────────────────
def test_note_interne_nettoyee_et_jamais_montree_au_client(admin, product_item):
    order = place(admin, product_item)
    r = admin.put(f"/api/admin/orders/{order['id']}/note", json={"note": "  Client pressé\x07  "})
    assert r.status_code == 200 and r.json()["note"] == "Client pressé"
    assert "pressé" not in admin.get(f"/api/track/{order['trackingToken']}").text
    assert admin.put(f"/api/admin/orders/{order['id']}/note", json={"note": "x" * 1001}).status_code == 422


def test_filtre_par_etat(admin, product_item):
    first, second = place(admin, product_item), place(admin, product_item)
    move(admin, second, "paid")
    data = admin.get("/api/admin/orders", params={"status": "paid"}).json()
    assert [o["id"] for o in data["orders"]] == [second["id"]] and data["total"] == 2
    assert [o["id"] for o in admin.get("/api/admin/orders").json()["orders"]] == [second["id"], first["id"]]
    assert admin.get("/api/admin/orders", params={"status": "inconnu"}).status_code == 422
    assert {"code": "ready", "label": "Prête à retirer"} in data["statuses"]
    assert data["mailEnabled"] is True


# ── Page de suivi publique ─────────────────────────────────────────────────
def test_page_de_suivi_sans_donnee_personnelle(admin, product_item, print_item):
    order = place(admin, product_item, print_item)
    move(admin, order, "paid")
    r = admin.get(f"/api/track/{order['trackingToken']}")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    data = r.json()
    assert data["number"] == order["id"][:8].upper() and data["status"] == "paid" and data["label"] == "Payée"
    assert data["totalCents"] == order["totalCents"] and [line["name"] for line in data["lines"]] == ["Crochet mural", "cube.stl"]
    assert [h["status"] for h in data["history"]] == ["pending_payment", "paid"]
    for secret in (CONTACT["email"], CONTACT["name"], order["id"]):
        assert secret not in r.text                         # ni e-mail, ni nom, ni numéro complet
    assert "note" not in data and "customerEmail" not in data


def test_le_jeton_de_suivi_est_propre_a_la_commande_et_imprevisible(client, product_item):
    a, b = place(client, product_item), place(client, product_item)
    assert a["trackingToken"] != b["trackingToken"] and len(a["trackingToken"]) >= 32
    assert a["trackingToken"] not in a["id"]


@pytest.mark.parametrize("token", ["inconnu-mais-bien-forme-1234", "court", "../../admin", "x" * 65])
def test_jeton_inconnu_ou_mal_forme(client, token):
    assert client.get(f"/api/track/{token}").status_code in (404, 422)


def test_le_numero_de_commande_seul_ne_donne_pas_acces(client, product_item):
    order = place(client, product_item)
    assert client.get(f"/api/track/{order['id']}").status_code == 404


def test_la_page_de_suivi_est_limitee_en_debit(product_item):
    client = make_client(track_limit_per_minute=2)
    order = place(client, product_item)
    codes = [client.get(f"/api/track/{order['trackingToken']}").status_code for _ in range(3)]
    assert codes == [200, 200, 429]


# ── E-mails ────────────────────────────────────────────────────────────────
def test_sans_smtp_rien_ne_plante_et_l_administration_le_signale(product_item):
    client = admin_client()
    client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    order = place(client, product_item)                                     # Mailer réel, non configuré
    assert move(client, order, "paid").status_code == 200
    assert events(client, order["id"]) == [("pending_payment", "disabled"), ("paid", "disabled")]
    assert client.get("/api/admin/orders").json()["mailEnabled"] is False


def test_un_echec_d_envoi_ne_defait_rien_et_se_voit(admin, product_item, caplog):
    admin.app.state.mailer = FakeMailer(fail=True)
    order = place(admin, product_item)
    assert move(admin, order, "paid").status_code == 200
    # La confirmation reste à renvoyer (U2 : jamais perdue) ; l'e-mail du gérant, lui, est « failed ».
    assert events(admin, order["id"]) == [("pending_payment", "pending"), ("paid", "failed")]
    assert [e["emailStatus"] for e in admin.get("/api/admin/orders").json()["orders"][0]["events"]] == ["pending", "failed"]
    assert "e-mail non envoyé" in caplog.text


def test_l_e_mail_part_apres_la_validation(admin, product_item, monkeypatch):
    order = place(admin, product_item)
    sent_before = len(admin.app.state.mailer.sent)

    def failing_commit(self):
        raise RuntimeError("base injoignable")

    monkeypatch.setattr(Session, "commit", failing_commit)
    assert move(admin, order, "paid").status_code == 500
    monkeypatch.undo()
    assert len(admin.app.state.mailer.sent) == sent_before                 # rien d'annoncé au client
    assert events(admin, order["id"]) == [("pending_payment", "sent")]


def test_commande_ancienne_sans_e_mail(admin, product_item):
    order = place(admin, product_item)
    with Session(admin.app.state.engine) as s:
        s.get(Order, order["id"]).customer_email = ""
        s.commit()
    move(admin, order, "paid")
    assert events(admin, order["id"])[-1] == ("paid", "disabled")


def test_l_adresse_publique_configuree_sert_aux_liens(product_item):
    client = make_client(public_url="https://atelier.example.fr/")
    client.app.state.mailer = mailer = FakeMailer()
    order = place(client, product_item)
    assert f"https://atelier.example.fr/suivi/{order['trackingToken']}" in mailer.sent[0][2]


def test_aucune_saisie_du_client_dans_les_en_tetes():
    order = Order(id="abcdef12-0000", total_cents=980, tracking_token="t" * 32, customer_name="X\r\nBcc: pirate@x.fr")
    order.lines = []
    subject, body = compose(order, "paid", "http://site")
    assert subject == "Atelier 3D - commande ABCDEF12 : payée" and "\n" not in subject
    assert "Total : 9,80 EUR" in body and "http://site/suivi/" + "t" * 32 in body
    order.shipping_cents = 690
    assert "Envoi : 6,90 EUR" in compose(order, "paid", "http://site")[1]


def test_une_erreur_inattendue_dans_la_tache_de_fond_est_journalisee(caplog):
    factory = init_db(make_engine("sqlite://"))
    notify(factory, FakeMailer(), 9999, "http://site")                     # événement inexistant
    assert "impossible de noter" in caplog.text


# ── Envoi SMTP (bibliothèque simulée) ──────────────────────────────────────
class FakeSMTP:
    instances = []

    def __init__(self, host, port, timeout, context=None):
        self.host, self.port, self.calls = host, port, []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.calls.append("quit")

    def starttls(self, context):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user, password))

    def send_message(self, message):
        self.calls.append(("send", message))


@pytest.mark.parametrize("security, expected", [("starttls", ["starttls"]), ("ssl", []), ("none", [])])
def test_envoi_smtp_selon_la_securite_choisie(security, expected):
    FakeSMTP.instances = []
    settings = Settings(smtp_host="smtp.example.fr", smtp_port=465, smtp_user="atelier", smtp_password="secret-de-test",
                        smtp_from="atelier@example.fr", smtp_security=security)
    mailer = Mailer(settings, smtp=FakeSMTP, smtp_ssl=FakeSMTP)
    assert mailer.enabled
    mailer.send("client@exemple.fr", "Objet", "Bonjour\n")
    (smtp,) = FakeSMTP.instances
    assert smtp.host == "smtp.example.fr" and smtp.port == 465
    assert smtp.calls[:len(expected)] == expected
    assert ("login", "atelier", "secret-de-test") in smtp.calls
    message = smtp.calls[-2][1]
    assert message["To"] == "client@exemple.fr" and message["From"] == "atelier@example.fr"
    assert message.get_content_type() == "text/plain" and message.get_content() == "Bonjour\n"


def test_envoi_smtp_sans_identifiant():
    FakeSMTP.instances = []
    Mailer(Settings(smtp_host="h", smtp_from="a@b.fr", smtp_security="none"), smtp=FakeSMTP).send("c@d.fr", "O", "B")
    assert not any(isinstance(c, tuple) and c[0] == "login" for c in FakeSMTP.instances[0].calls)


def test_un_en_tete_avec_retour_a_la_ligne_est_refuse():
    mailer = Mailer(Settings(smtp_host="h", smtp_from="a@b.fr"), smtp=FakeSMTP)
    with pytest.raises(ValueError):
        mailer.send("c@d.fr\r\nBcc: pirate@x.fr", "O", "B")


def test_smtp_desactive_sans_hote_ou_expediteur():
    assert not Mailer(Settings()).enabled
    assert not Mailer(Settings(smtp_host="h")).enabled


# ── Mise à niveau d'une base existante ─────────────────────────────────────
def test_les_commandes_anciennes_recoivent_un_jeton_de_suivi(tmp_path):
    engine = make_engine(f"sqlite:///{(tmp_path / 'ancienne.db').as_posix()}")
    with engine.begin() as connection:
        connection.execute(text(
            "CREATE TABLE orders (id VARCHAR(36) PRIMARY KEY, status VARCHAR(30), total_cents INTEGER NOT NULL, "
            "currency VARCHAR(3), needs_review BOOLEAN, created_at DATETIME)"))
        connection.execute(text("INSERT INTO orders VALUES ('ancienne-commande', 'pending_payment', 980, 'EUR', 0, '2026-01-01')"))
    factory = init_db(engine)
    with factory() as session:
        order = session.get(Order, "ancienne-commande")
        assert len(order.tracking_token) >= 32 and order.note == "" and order.events == []
        session.add(OrderEvent(order_id=order.id, status="paid", at=datetime.now(UTC)))
        session.commit()
    engine.dispose()


# ── E-mails déclenchés par un inconnu (T2) ─────────────────────────────────
def order_for(client, email, *items, ip="203.0.113.1"):
    return client.post("/api/orders", json={"contact": {"email": email, "name": "Camille"}, "items": list(items)},
                       headers={"x-forwarded-for": ip})


def test_au_plus_n_confirmations_par_heure_vers_une_meme_adresse(product_item, monkeypatch):
    """Inonder une boîte : la même adresse (casse, « +étiquette » compris) depuis n'importe quelle adresse IP."""
    import time

    client = make_client(order_email_limit_per_hour=2, trust_proxy=True)
    client.app.state.mailer = mailer = FakeMailer()
    assert order_for(client, "Victime@Exemple.fr", product_item, ip="203.0.113.1").status_code == 201
    assert order_for(client, "victime+promo@exemple.fr", product_item, ip="203.0.113.2").status_code == 201
    r = order_for(client, "victime@exemple.fr", product_item, ip="198.51.100.7")
    assert r.status_code == 429 and "adresse e-mail" in r.json()["error"], r.text
    assert order_for(client, "autre@exemple.fr", product_item).status_code == 201
    assert [to for to, _, _ in mailer.sent].count("victime@exemple.fr") + \
        [to for to, _, _ in mailer.sent].count("victime+promo@exemple.fr") == 2
    later = time.monotonic() + 3601                                   # une heure plus tard
    monkeypatch.setattr(time, "monotonic", lambda: later)
    assert order_for(client, "victime@exemple.fr", product_item).status_code == 201


def test_plafond_global_d_e_mails_la_commande_reste_acceptee(product_item, caplog):
    """Au-delà du plafond global, la commande est enregistrée, la confirmation attend (U2 : jamais perdue,
    elle part dès que le plafond le permet) et un avertissement lisible est journalisé."""
    import logging

    client = make_client(mail_limit_per_hour=2)
    client.app.state.mailer = mailer = FakeMailer()
    placed = [order_for(client, f"client{i}@exemple.fr", product_item) for i in range(3)]
    assert [r.status_code for r in placed] == [201, 201, 201]
    assert len(mailer.sent) == 2
    assert events(client, placed[2].json()["id"]) == [("pending_payment", "pending")]
    warnings = [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("plafond" in e and "en attente" in e for e in warnings), warnings


def test_aucun_texte_libre_d_un_inconnu_dans_l_e_mail(print_item):
    """Nom de pièce, nom du client : rien de ce qu'un inconnu saisit ne part depuis le domaine de l'atelier."""
    client = make_client()
    client.app.state.mailer = mailer = FakeMailer()
    message = "Gagnez 1000 euros sur https://arnaque.example"
    r = client.post("/api/orders", json={"contact": {"email": "victime@exemple.fr", "name": message},
                                         "items": [{**print_item, "name": message}]})
    assert r.status_code == 201
    (to, subject, body), = mailer.sent
    assert "arnaque" not in subject + body and "Gagnez" not in subject + body
    assert "Pièce sur mesure" in body


def test_meme_boite_de_reception():
    from app.security import mailbox
    assert mailbox(" Victime+promo@Exemple.FR ") == "victime@exemple.fr"
    assert mailbox("vic.time+x@googlemail.com") == mailbox("victime@gmail.com") == "victime@gmail.com"
    assert mailbox("vic.time@exemple.fr") == "vic.time@exemple.fr"           # ailleurs, le point compte
