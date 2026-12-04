"""U2 : le plafond global d'e-mails ne fait jamais perdre un e-mail légitime."""
import time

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
