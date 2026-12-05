"""Liste de contrôle avant l'ouverture : chaque point est calculé à partir de l'état réel."""
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from app.checklist import checklist
from app.models import BackupStatus
from tests.functional.test_admin import PASSWORD, PRICING, admin_client
from tests.functional.test_sale import SHOP
from tests.functional.test_vitrine import CONTENT


@pytest.fixture
def admin():
    client = admin_client()
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    return client


def items(client, **headers):
    r = client.get("/api/admin/checklist", headers=headers)
    assert r.status_code == 200
    return {c["id"]: c for c in r.json()}


def backup(client, success=None, error=""):
    with Session(client.app.state.engine) as s:
        row = s.get(BackupStatus, 1) or BackupStatus(id=1)
        row.last_attempt, row.last_success, row.last_error = datetime.now(UTC), success, error
        s.merge(row)
        s.commit()


def test_un_site_neuf_n_est_pas_pret(admin):
    checks = items(admin)
    assert list(checks) == ["identifiants", "https", "pages-legales", "vendeur", "exemples", "sauvegarde", "e-mail", "paiement",
                           "tranchage"]
    assert not any(c["ok"] for k, c in checks.items() if k != "tranchage")   # sans paiement en ligne : sans objet
    assert "mentions légales, CGV, confidentialité" in checks["pages-legales"]["detail"]
    assert "Crochet mural" in checks["exemples"]["detail"] and "tarifs de départ" in checks["exemples"]["detail"]
    assert checks["sauvegarde"]["detail"] == "Aucune sauvegarde réussie enregistrée."


def test_chaque_point_suit_l_etat_reel(admin):
    admin.put("/api/admin/content", json={**CONTENT, "legalMentions": "Éditeur", "privacy": "Données"})
    admin.put("/api/admin/shop", json=SHOP)
    admin.put("/api/admin/pricing", json={**PRICING, "machineHourlyCents": 300})
    for product in admin.get("/api/admin/state").json()["products"]:
        admin.delete(f"/api/admin/products/{product['id']}")
    backup(admin, success=datetime.now(UTC) - timedelta(hours=2))
    admin.app.state.mailer = type("M", (), {"enabled": True})()
    admin.app.state.payments = type("P", (), {"name": "stripe"})()
    checks = items(admin, **{"x-forwarded-proto": "https"})
    assert {k: c["ok"] for k, c in checks.items()} == {
        "identifiants": False, "https": False, "pages-legales": True, "vendeur": True, "exemples": True,
        "sauvegarde": True, "e-mail": True, "paiement": True, "tranchage": False}                 # proxy non déclaré : en-tête ignoré
    assert "Dernière sauvegarde réussie" in checks["sauvegarde"]["detail"]


def test_https_derriere_le_proxy_ou_adresse_publique():
    client = admin_client(trust_proxy=True)
    client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    assert items(client, **{"x-forwarded-proto": "https"})["https"]["ok"] is True
    other = admin_client(public_url="https://atelier.example.fr", trust_proxy=True)
    other.base_url = "https://testserver"                          # cookie « Secure » : renvoyé en https seulement
    other.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    assert items(other)["https"]["ok"] is True


def test_adresse_publique_en_https_sans_proxy_declare_signalee(caplog):
    """PUBLIC_URL en https sans TRUST_PROXY : le cookie est quand même « Secure », mais le site ne voit ni le
    https (pas de HSTS) ni l'adresse des visiteurs (limites partagées) : la liste le dit, le démarrage aussi."""
    import logging
    caplog.set_level(logging.WARNING, logger="atelier3d")
    client = admin_client(public_url="https://atelier.example.fr")
    assert "TRUST_PROXY" in caplog.text and "PUBLIC_URL" in caplog.text
    client.base_url = "https://testserver"
    client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    check = items(client, **{"x-forwarded-proto": "https"})["https"]
    assert check["ok"] is False and "proxy non déclaré" in check["detail"] and "TRUST_PROXY=1" in check["detail"]
    caplog.clear()
    admin_client(public_url="https://atelier.example.fr", trust_proxy=True)
    admin_client(public_url="http://atelier.example.fr")
    assert "TRUST_PROXY" not in caplog.text


def test_paiement_en_ligne_sans_trancheur_signale(admin):
    offline = items(admin)["tranchage"]                                # paiement hors ligne : rien à signaler
    assert offline["ok"] is True and offline["detail"].startswith("Sans objet") and "aucun prix" in offline["detail"]
    assert "sans prix vérifié" in offline["label"]                    # ne se lit pas « prix vérifié »
    admin.app.state.payments = type("P", (), {"name": "stripe"})()
    check = items(admin)["tranchage"]
    assert check["ok"] is False and "Paiement en ligne actif sans trancheur" in check["detail"]
    admin.app.state.slicing.slicer = object()                          # trancheur configuré
    check = items(admin)["tranchage"]
    assert check["ok"] is True and "après vérification" in check["detail"]


def test_identifiants_personnels(admin):
    admin.put("/api/admin/account", json={"currentPassword": PASSWORD, "username": "camille", "newPassword": "un-autre-secret-solide"})
    assert items(admin)["identifiants"]["ok"] is True


def test_sauvegarde_trop_ancienne_ou_en_echec(admin):
    backup(admin, success=datetime.now(UTC) - timedelta(days=3))
    assert items(admin)["sauvegarde"]["ok"] is False
    backup(admin, success=datetime.now(UTC), error="pg_dump : connexion refusée")
    check = items(admin)["sauvegarde"]
    assert check["ok"] is False and "connexion refusée" in check["detail"]


def test_date_sans_fuseau_lue_en_utc(admin):
    with Session(admin.app.state.engine) as s:
        now = datetime(2026, 12, 1, 3, 0)
        s.add(BackupStatus(id=1, last_success=now, last_error=""))
        s.commit()
        result = {c.id: c for c in checklist(s, provisional=False, https=True, mail=True, payment="stripe",
                                            now=datetime(2026, 12, 1, 10, 0, tzinfo=UTC))}
    assert result["sauvegarde"].ok is True and "01/12/2026 03:00" in result["sauvegarde"].detail


def test_un_produit_d_exemple_modifie_ne_compte_plus(admin):
    for product in admin.get("/api/admin/state").json()["products"]:
        if product["id"] != "crochet":
            admin.delete(f"/api/admin/products/{product['id']}")
    body = {"name": "Crochet mural", "category": "Maison", "priceCents": 590, "icon": "hook"}
    admin.put("/api/admin/products/crochet", json=body)
    assert "Crochet" not in items(admin)["exemples"]["detail"]


def test_la_liste_exige_une_session():
    assert admin_client().get("/api/admin/checklist").status_code == 401
