"""Protections contre un client malveillant : payer au prix qu'il a lui-même déclaré, remplir le disque
avec des commandes jamais payées."""
import asyncio
import logging
import time
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy.orm import Session

from app.models import Order
from tests.conftest import CONTACT, make_client
from tests.functional.test_slicing import STL, FakeSlicer, order_and_send, with_slicer


def place(client, *items):
    r = client.post("/api/orders", json={"contact": CONTACT, "items": list(items)})
    assert r.status_code == 201, r.text
    return r.json()


def pay(client, placed):
    return client.post(f"/api/orders/{placed['id']}/pay", json={"token": placed["trackingToken"]})


def track(client, placed):
    return client.get(f"/api/track/{placed['trackingToken']}").json()


def send(client, placed, index=0, body=STL):
    return client.put(f"/api/orders/{placed['id']}/files/{index}", params={"name": "cube.stl"}, content=body,
                      headers={"content-type": "application/octet-stream", "x-upload-token": placed["uploadToken"]})


# ── Faille 2 : le prix d'une pièce vient de mesures déclarées par le navigateur ──
def test_pas_de_paiement_avant_le_prix_ferme(print_item):
    client = make_client(payment_provider="simulation")
    est = client.post("/api/quotes/print", json={k: print_item[k] for k in ("geometry", "options", "qty")}).json()
    with_slicer(client, FakeSlicer(seconds=est["seconds"], part=est["grams"], support=est["supportGrams"]))  # prix conforme
    placed = place(client, print_item)                       # fichier pas encore envoyé : rien n'est vérifié
    assert pay(client, placed).status_code == 409
    assert "en cours de vérification" in pay(client, placed).json()["error"]
    tracked = track(client, placed)
    assert tracked["canPay"] is False and "en cours de vérification" in tracked["payNote"]
    assert send(client, placed).status_code == 204          # tranché aussitôt (moteur simulé, synchrone)
    tracked = track(client, placed)
    assert tracked["canPay"] is True and tracked["payNote"] == ""
    assert pay(client, placed).status_code == 200


def test_prix_ferme_trop_eloigne_le_gerant_confirme_avant_tout_paiement(print_item):
    client = make_client(payment_provider="simulation")
    with_slicer(client, FakeSlicer(seconds=36000, part=400))   # la pièce réelle est bien plus grosse que déclaré
    placed = order_and_send(client, print_item)
    r = pay(client, placed)
    assert r.status_code == 409 and "confirmer le prix" in r.json()["error"]
    assert "confirmer le prix" in track(client, placed)["payNote"]


def test_deux_pieces_une_seule_verifiee_paiement_refuse(print_item):
    """Chaque pièce doit avoir son prix ferme : une seule pièce tranchée ne rend pas la commande payable."""
    client = make_client(payment_provider="simulation")
    est = client.post("/api/quotes/print", json={k: print_item[k] for k in ("geometry", "options", "qty")}).json()
    with_slicer(client, FakeSlicer(seconds=est["seconds"], part=est["grams"], support=est["supportGrams"]))
    placed = place(client, print_item, {**print_item, "name": "autre.stl"})
    assert send(client, placed, 0).status_code == 204          # la première est tranchée, pas la seconde
    r = pay(client, placed)
    assert r.status_code == 409 and "en cours de vérification" in r.json()["error"]
    assert track(client, placed)["canPay"] is False
    assert send(client, placed, 1).status_code == 204
    assert pay(client, placed).status_code == 200


def test_sans_trancheur_une_piece_sur_mesure_n_est_pas_payable_en_ligne(print_item, product_item):
    """Sans trancheur, le prix d'une pièce ne repose que sur les mesures déclarées : jamais encaissé en ligne,
    l'atelier le confirme. Les produits du catalogue, eux, ont un prix connu du serveur."""
    client = make_client(payment_provider="simulation")
    for items in ((print_item,), (product_item, print_item)):
        placed = place(client, *items)
        r = pay(client, placed)
        assert r.status_code == 409 and "confirmer le prix" in r.json()["error"]
        assert client.post(f"/api/track/{placed['trackingToken']}/pay", json={}).status_code == 409
        tracked = track(client, placed)
        assert tracked["canPay"] is False and "confirmer le prix" in tracked["payNote"]
    placed = place(client, product_item)
    assert track(client, placed)["canPay"] is True and pay(client, placed).status_code == 200


def test_sans_paiement_en_ligne_aucune_note(print_item):
    client = make_client()
    with_slicer(client, FakeSlicer())
    placed = place(client, print_item)
    tracked = track(client, placed)
    assert tracked["canPay"] is False and tracked["payNote"] == ""


# ── Faille 1 : remplir le disque avec des commandes jamais payées ──
def test_quota_de_fichiers_par_commande(print_item):
    client = make_client(order_upload_max_mb=150 / 1024 / 1024)     # 150 octets pour toute la commande
    placed = place(client, print_item, {**print_item, "name": "autre.stl"})
    assert send(client, placed, 0).status_code == 204                # 100 octets
    assert send(client, placed, 1).status_code == 413                # il n'en reste que 50
    assert list(client.app.state.files.directory.iterdir()) != []    # le premier est gardé


def test_quota_tenu_sous_envois_simultanes(print_item):
    """Deux envois simultanés sur deux lignes de la même commande : le second ne doit pas lire le reste du
    quota avant que le premier ne soit enregistré. Ordre des événements imposé, sans dépendre du hasard :
    le premier envoi est retenu au milieu de son fichier tant que le second n'a pas fini ou n'attend pas."""
    client = make_client(order_upload_max_mb=150 / 1024 / 1024)      # 150 octets pour toute la commande
    placed = place(client, print_item, {**print_item, "name": "autre.stl"})
    app = client.app

    async def scenario():
        first_half, release = asyncio.Event(), asyncio.Event()

        async def held_body():
            yield STL[:50]
            first_half.set()
            await release.wait()
            yield STL[50:]

        async def body():
            yield STL

        def put(index, content):
            return http.put(f"/api/orders/{placed['id']}/files/{index}", params={"name": "cube.stl"}, content=content(),
                            headers={"content-type": "application/octet-stream", "x-upload-token": placed["uploadToken"]})

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as http:
            first = asyncio.create_task(put(0, held_body))
            await asyncio.wait_for(first_half.wait(), 10)
            second = asyncio.create_task(put(1, body))
            locks = getattr(app.state, "upload_locks", None)
            for _ in range(1000):                    # le second a fini, ou il attend son tour
                if second.done() or (locks is not None and locks.waiting(placed["id"])):
                    break
                await asyncio.sleep(0.01)
            release.set()
            return (await first).status_code, (await second).status_code

    codes = asyncio.run(scenario())
    stored = sum(f.stat().st_size for f in app.state.files.directory.iterdir())
    assert stored <= 150 and codes == (204, 413), (codes, stored)


def test_disque_presque_plein_envoi_refuse_sans_rien_ecrire(print_item, caplog):
    client = make_client(min_free_disk_mb=10 ** 12)                  # réserve impossible à tenir
    placed = place(client, print_item)
    r = send(client, placed)
    assert r.status_code == 507 and "demandera le fichier" in r.json()["error"]
    assert list(client.app.state.files.directory.iterdir()) == []
    assert "moins de" in caplog.text


def age(client, order_id, days, note=""):
    with Session(client.app.state.engine) as s:
        order = s.get(Order, order_id)
        order.created_at = datetime.now(UTC) - timedelta(days=days)
        order.note = note
        s.commit()


def exists(client, order_id):
    with Session(client.app.state.engine) as s:
        return s.get(Order, order_id) is not None


def test_commandes_impayees_effacees_avec_leurs_fichiers(print_item, product_item, monkeypatch, caplog):
    caplog.set_level(logging.INFO, logger="atelier3d")
    client = make_client(payment_provider="simulation", unpaid_retention_days=30)
    with_slicer(client, FakeSlicer())
    files = client.app.state.files
    old = order_and_send(client, print_item)
    annotated = place(client, product_item)
    recent = place(client, product_item)
    with Session(client.app.state.engine) as s:
        keys = [k for line in s.get(Order, old["id"]).lines for k in (line.file_key, line.gcode_key)]
    age(client, old["id"], 40)
    age(client, annotated["id"], 40, note="client rappelé, paie jeudi")
    age(client, recent["id"], 5)

    place(client, product_item)                                      # moins d'une heure après le démarrage : rien
    assert exists(client, old["id"])
    later = time.time() + 7200
    monkeypatch.setattr(time, "time", lambda: later)
    place(client, product_item)                                      # passé l'heure : la purge tourne
    assert not exists(client, old["id"])
    assert all(files.path(key) is None for key in keys)               # fichier du client et G-code effacés
    assert exists(client, annotated["id"]) and exists(client, recent["id"])
    assert "1 commande(s) impayée(s)" in caplog.text


def test_la_purge_n_efface_jamais_une_commande_facturee(product_item, monkeypatch):
    """Garde-fou : même impayée et ancienne, une commande qui porte un numéro de facture reste."""
    client = make_client(payment_provider="simulation", unpaid_retention_days=30)
    billed = place(client, product_item)
    age(client, billed["id"], 40)
    with Session(client.app.state.engine) as s:
        s.get(Order, billed["id"]).invoice_number = 7
        s.commit()
    purge_now(client, product_item, monkeypatch)
    assert exists(client, billed["id"])


def purge_now(client, product_item, monkeypatch):
    later = time.time() + 7200                                       # passé l'heure : la purge tourne
    monkeypatch.setattr(time, "time", lambda: later)
    place(client, product_item)
    monkeypatch.undo()


def test_la_purge_garde_une_commande_dont_le_paiement_est_ouvert(product_item, monkeypatch):
    """Le client a ouvert sa page de paiement : l'argent peut encore arriver (paiement différé).
    Effacer la commande, ce serait encaisser pour une commande disparue."""
    client = make_client(payment_provider="simulation", unpaid_retention_days=30)
    placed = place(client, product_item)
    url = pay(client, placed).json()["url"]
    age(client, placed["id"], 40)
    purge_now(client, product_item, monkeypatch)
    assert exists(client, placed["id"])
    client.get(url, follow_redirects=False)                          # le paiement arrive enfin
    assert track(client, placed)["status"] == "paid"


def test_un_paiement_sans_commande_a_honorer_laisse_une_erreur(product_item, caplog):
    """Argent reçu pour une commande effacée ou annulée : une ligne d'erreur avec la référence du paiement
    et le montant, pour rembourser. Une notification rejouée d'un paiement déjà appliqué reste muette."""
    client = make_client(payment_provider="simulation")
    gone, cancelled, paid = (place(client, product_item) for _ in range(3))
    urls = {name: pay(client, placed).json()["url"] for name, placed in
            (("gone", gone), ("cancelled", cancelled), ("paid", paid))}
    with Session(client.app.state.engine) as s:
        s.delete(s.get(Order, gone["id"]))
        s.get(Order, cancelled["id"]).status = "cancelled"
        s.commit()
    client.get(urls["paid"], follow_redirects=False)
    caplog.clear()
    for name in ("gone", "cancelled", "paid"):                        # « paid » : notification rejouée
        assert client.get(urls[name], follow_redirects=False).status_code == 303
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert len(errors) == 2, errors
    for name, placed in (("gone", gone), ("cancelled", cancelled)):
        reference = urls[name].rsplit("/", 1)[-1]
        assert any(reference in e and str(placed["totalCents"]) in e and "rembourser" in e for e in errors), errors
    assert track(client, cancelled)["status"] == "cancelled"


def test_pas_de_purge_sans_paiement_en_ligne_ou_si_desactivee(product_item, monkeypatch):
    for settings in ({}, {"payment_provider": "simulation", "unpaid_retention_days": 0}):
        client = make_client(**settings)
        placed = place(client, product_item)
        age(client, placed["id"], 400)
        later = time.time() + 7200
        monkeypatch.setattr(time, "time", lambda later=later: later)
        place(client, product_item)
        assert exists(client, placed["id"])                          # règlement hors ligne : on attend
        monkeypatch.undo()


def opened(client, order_id, days_ago):
    """La page de paiement a été ouverte il y a `days_ago` jours."""
    with Session(client.app.state.engine) as s:
        s.get(Order, order_id).payment_open_since = int(time.time() - days_ago * 86400)
        s.commit()


def test_la_protection_du_paiement_ouvert_a_une_echeance(product_item, monkeypatch, caplog):
    """Une session de paiement vit au plus 24 h chez le prestataire ; un paiement différé (prélèvement,
    virement) peut encore être confirmé des jours après. Passé 35 jours, plus rien ne peut arriver :
    la commande redevient purgeable. Un paiement qui arriverait quand même reste tracé (« à rembourser »)."""
    client = make_client(payment_provider="simulation", unpaid_retention_days=30)
    expired, waiting = place(client, product_item), place(client, product_item)
    url = pay(client, expired).json()["url"]
    pay(client, waiting)
    for placed in (expired, waiting):
        age(client, placed["id"], 40)
    opened(client, expired["id"], 36)
    opened(client, waiting["id"], 34)                                # SEPA : jusqu'à ~20 jours calendaires
    purge_now(client, product_item, monkeypatch)
    assert not exists(client, expired["id"])
    assert exists(client, waiting["id"])
    caplog.clear()
    assert client.get(url, follow_redirects=False).status_code == 303     # l'argent arrive malgré tout
    reference = url.rsplit("/", 1)[-1]
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    assert any(reference in e and str(expired["totalCents"]) in e and "rembourser" in e for e in errors), errors


def test_une_page_de_paiement_ouverte_pendant_la_purge_sauve_la_commande(product_item, monkeypatch, tmp_path):
    """La purge recontrôle sa condition au moment d'effacer : un client qui ouvre sa page de paiement entre
    la sélection et l'effacement garde sa commande."""
    import app.main

    client = make_client(payment_provider="simulation", unpaid_retention_days=30,
                         database_url=f"sqlite:///{(tmp_path / 'purge.db').as_posix()}")
    placed = place(client, product_item)
    age(client, placed["id"], 40)
    select_stale = app.main.unpaid_to_purge

    def selected_then_opened(*args, **kwargs):
        stale = select_stale(*args, **kwargs)
        assert [o.id for o in stale] == [placed["id"]]
        with Session(client.app.state.engine) as s:                  # un autre client, une autre connexion
            order = s.get(Order, placed["id"])
            order.payment_ref, order.payment_open_since = "cs_test_ouverte", int(time.time())
            s.commit()
        return stale

    monkeypatch.setattr(app.main, "unpaid_to_purge", selected_then_opened)
    purge_now(client, product_item, monkeypatch)
    assert exists(client, placed["id"])


def test_un_deuxieme_encaissement_n_est_jamais_pris_pour_un_rejeu(product_item, caplog):
    """Le gérant a marqué « payée » à la main une commande dont la page de paiement était ouverte : le
    paiement en ligne qui arrive ensuite est un deuxième encaissement, à rembourser (référence, montant).
    La même notification rejouée après un paiement en ligne appliqué reste, elle, sans effet et sans erreur."""
    from tests.functional.test_admin import PASSWORD, admin_client

    client = admin_client(payment_provider="simulation")
    by_hand, online = place(client, product_item), place(client, product_item)
    urls = {placed["id"]: pay(client, placed).json()["url"] for placed in (by_hand, online)}
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    assert client.put(f"/api/admin/orders/{by_hand['id']}/status", json={"status": "paid"}).status_code == 200
    assert client.get(urls[online["id"]], follow_redirects=False).status_code == 303    # appliqué
    caplog.clear()
    assert client.get(urls[online["id"]], follow_redirects=False).status_code == 303    # rejoué
    assert [r for r in caplog.records if r.levelno >= logging.ERROR] == []
    assert client.get(urls[by_hand["id"]], follow_redirects=False).status_code == 303   # deuxième encaissement
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    reference = urls[by_hand["id"]].rsplit("/", 1)[-1]
    assert len(errors) == 1 and reference in errors[0] and str(by_hand["totalCents"]) in errors[0], errors
    assert "rembourser" in errors[0]
    assert track(client, by_hand)["status"] == track(client, online)["status"] == "paid"


def test_paye_avant_la_mise_a_niveau_puis_paiement_en_ligne_a_verifier(tmp_path, caplog):
    """Base de la version précédente : commande marquée « payée » à la main, page de paiement ouverte
    (payment_ref posé), ou payée en ligne (payment_online_ref n'existait pas). Après la mise à niveau, la
    notification qui arrive peut être un rejeu comme un deuxième encaissement : « à vérifier »."""
    from sqlalchemy import inspect, text

    from app.db import make_engine
    from app.models import Base

    url = f"sqlite:///{(tmp_path / 'precedente.db').as_posix()}"
    engine = make_engine(url)
    Base.metadata.create_all(engine)
    with engine.begin() as connection:                               # colonnes ajoutées depuis : retirées
        for column, drop in (("payment_open_since", "ALTER TABLE orders DROP COLUMN payment_open_since"),
                             ("payment_online_ref", "ALTER TABLE orders DROP COLUMN payment_online_ref")):
            if column in {c["name"] for c in inspect(connection).get_columns("orders")}:
                connection.execute(text(drop))
    reference, order_id = "sim_" + "a" * 24, "0a1b2c3d-0000-4000-8000-000000000001"
    with engine.begin() as connection:
        connection.execute(text(
            "INSERT INTO orders (id, status, total_cents, currency, needs_review, created_at, payment_ref) "
            "VALUES (:id, 'paid', 980, 'EUR', 0, '2026-11-01', :ref)"), {"id": order_id, "ref": reference})
        connection.execute(text("INSERT INTO order_events (order_id, status, at, email_status) "
                                "VALUES (:id, 'paid', '2026-11-02', 'sent')"), {"id": order_id})
    engine.dispose()
    client = make_client(payment_provider="simulation", database_url=url)    # mise à niveau au démarrage
    client.app.state.payments.sessions[reference] = (order_id, 980, "/")
    caplog.clear()
    assert client.get(f"/api/payments/simulation/{reference}", follow_redirects=False).status_code == 303
    errors = [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR]
    # Payée à la main ou rejeu d'un paiement en ligne appliqué avant la mise à niveau : impossible de
    # trancher, la référence est celle de la page ouverte. Le gérant vérifie, il ne rembourse pas d'office.
    assert len(errors) == 1 and reference in errors[0] and "980" in errors[0] and "à vérifier" in errors[0], errors
    assert "rembourser" not in errors[0]


def test_purge_pendant_l_ouverture_du_paiement_reponse_propre(product_item, monkeypatch):
    """La purge efface la commande pendant que le client ouvre sa page de paiement (création de la
    session chez le prestataire) : réponse propre, jamais une erreur 500."""
    client = make_client(payment_provider="simulation")
    placed = place(client, product_item)
    provider = client.app.state.payments
    create = provider.create_checkout

    def purged_meanwhile(**kwargs):
        checkout = create(**kwargs)
        with Session(client.app.state.engine) as s:                  # la purge, dans une autre session
            s.delete(s.get(Order, placed["id"]))
            s.commit()
        return checkout

    monkeypatch.setattr(provider, "create_checkout", purged_meanwhile)
    r = pay(client, placed)
    assert r.status_code in (404, 409), r.text
    assert "n'existe plus" in r.json()["error"]


def test_la_protection_dure_35_jours():
    from app.orders import PAYMENT_HOLD_SECONDS
    assert PAYMENT_HOLD_SECONDS == 35 * 86400
