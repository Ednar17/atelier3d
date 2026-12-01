"""Vitrine : réalisations, délais, fiches matières, textes de l'atelier, pages légales, référencement."""
import os

import pytest
from sqlalchemy.orm import Session

from app.models import Order
from app.vitrine import image_type, lead_days
from tests.conftest import CONTACT
from tests.functional.test_admin import PASSWORD, admin_client
from tests.functional.test_sale import SHOP

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + b"\x00" * 64
CONTENT = {"about": "Atelier familial.\nImpression à la demande.", "contactEmail": "atelier@exemple.fr",
           "contactPhone": "+33 1 23 45 67 89", "contactAddress": "1 place du Marché\n69000 Lyon",
           "legalMentions": "", "cgv": "Article 1 – Objet.", "privacy": ""}


@pytest.fixture
def admin():
    client = admin_client()
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    return client


def add_photo(client, body=PNG, kind="image/png", alt="Vase spirale imprimé en PETG", **params):
    return client.post("/api/admin/gallery", content=body, params={"alt": alt, **params}, headers={"content-type": kind})


# ── Délais ─────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("base, per_day, seconds, expected", [
    (3, 8, 0, 3), (3, 8, 3600, 4), (3, 8, 8 * 3600, 4), (3, 8, 8 * 3600 + 1, 5), (3, 0, 10**6, 3), (0, 8, 3600, 1),
])
def test_delai_en_jours_ouvres(base, per_day, seconds, expected):
    assert lead_days(base, per_day, seconds) == expected


def test_delai_affiche_sur_le_devis_la_commande_et_l_e_mail(admin, print_item, product_item):
    est = admin.post("/api/quotes/print", json={k: print_item[k] for k in ("geometry", "options", "qty")}).json()
    assert est["leadDays"] == 3 + -(-est["seconds"] // (8 * 3600))
    assert admin.post("/api/orders/quote", json={"items": [product_item]}).json()["leadDays"] == 3
    assert admin.get("/api/config").json()["sale"]["leadDays"] == 3
    r = admin.put("/api/admin/shop", json={**SHOP, "leadDays": 5, "leadHoursPerDay": 0})
    assert r.status_code == 200 and r.json()["leadDays"] == 5
    sent = []
    admin.app.state.mailer = type("M", (), {"enabled": True, "send": lambda self, *a: sent.append(a)})()
    placed = admin.post("/api/orders", json={"contact": CONTACT, "items": [print_item]}).json()
    assert placed["leadDays"] == 5
    with Session(admin.app.state.engine) as s:
        assert s.get(Order, placed["id"]).lead_days == 5
    assert "Délai de fabrication estimé : 5 jours ouvrés" in sent[0][2]


@pytest.mark.parametrize("change", [{"leadDays": -1}, {"leadDays": 61}, {"leadHoursPerDay": 25}, {"leadDays": 2.5}])
def test_delais_invalides(admin, change):
    assert admin.put("/api/admin/shop", json={**SHOP, **change}).status_code == 422


# ── Fiches matières ────────────────────────────────────────────────────────
def test_fiche_conseil_par_matiere(admin):
    pla = {m["id"]: m for m in admin.get("/api/config").json()["materials"]}["pla"]
    assert pla["uses"] and pla["heat"].startswith("Se déforme") and "priceperkgcents" not in str(pla).lower()
    body = {"name": "Nylon", "density": 1.14, "pricePerKgCents": 6000, "speedFactor": 0.8, "uses": "Engrenages",
            "strength": "Très robuste", "heat": "Tient vers 100 °C", "look": "Mat\x07"}
    out = admin.put("/api/admin/materials/nylon", json=body).json()
    assert (out["uses"], out["look"]) == ("Engrenages", "Mat")
    assert admin.put("/api/admin/materials/nylon", json={**body, "uses": "x" * 201}).status_code == 422


# ── Textes de l'atelier et pages légales ───────────────────────────────────
def test_pages_legales_jamais_inventees(client):
    for slug, title in (("mentions-legales", "Mentions légales"), ("cgv", "Conditions générales de vente"),
                        ("confidentialite", "Politique de confidentialité")):
        page = client.get(f"/api/pages/{slug}").json()
        assert page["title"] == title and page["complete"] is False and page["content"] == ""
        assert page["sections"]                                         # gabarit à compléter
    assert client.get("/api/pages/inconnue").status_code == 404
    assert client.get("/api/config").json()["site"]["pages"] == {"mentions-legales": False, "cgv": False, "confidentialite": False}


def test_le_gerant_redige_ses_textes(admin):
    state = admin.get("/api/admin/state").json()
    assert state["content"]["about"] == ""
    r = admin.put("/api/admin/content", json={**CONTENT, "about": "  Atelier familial.\nImpression à la demande.\x07 "})
    assert r.status_code == 200 and r.json()["about"] == CONTENT["about"]
    assert admin.put("/api/admin/content", json=CONTENT).json()["contactEmail"] == "atelier@exemple.fr"
    site = admin.get("/api/config").json()["site"]
    assert site["about"] == CONTENT["about"] and site["contactPhone"] == "+33 1 23 45 67 89"
    assert site["pages"] == {"mentions-legales": False, "cgv": True, "confidentialite": False}
    cgv = admin.get("/api/pages/cgv").json()
    assert cgv["complete"] is True and cgv["content"] == "Article 1 – Objet." and cgv["sections"] == []


@pytest.mark.parametrize("change", [{"contactEmail": "pas-une-adresse"}, {"contactPhone": "<script>"},
                                    {"about": "x" * 2001}, {"inconnu": "x"}])
def test_textes_invalides(admin, change):
    assert admin.put("/api/admin/content", json={**CONTENT, **change}).status_code == 422


def test_textes_exigent_une_session(admin):
    admin.post("/api/admin/logout")
    assert admin.put("/api/admin/content", json=CONTENT).status_code == 401
    assert add_photo(admin).status_code == 401


# ── Réalisations ───────────────────────────────────────────────────────────
def test_galerie_vide_par_defaut(client):
    assert client.get("/api/config").json()["gallery"] == []


def test_ajouter_modifier_retirer_une_realisation(admin):
    r = add_photo(admin, caption="Vase", material="PETG")
    assert r.status_code == 201
    photo = r.json()
    assert photo["url"].startswith("medias/") and photo["url"].endswith(".png") and photo["position"] == 1
    assert add_photo(admin, JPEG, "image/jpeg").json()["position"] == 2
    assert add_photo(admin, WEBP, "image/webp").json()["url"].endswith(".webp")
    gallery = admin.get("/api/config").json()["gallery"]
    assert [p["alt"] for p in gallery][0] == "Vase spirale imprimé en PETG" and len(gallery) == 3
    media = admin.get("/" + photo["url"])
    assert media.status_code == 200 and media.content == PNG and media.headers["content-type"] == "image/png"
    assert "immutable" in media.headers["cache-control"] and media.headers["x-content-type-options"] == "nosniff"
    out = admin.put(f"/api/admin/gallery/{photo['id']}", json={"alt": "Vase en PETG", "caption": "", "position": 9}).json()
    assert out["alt"] == "Vase en PETG" and out["position"] == 9
    assert admin.put(f"/api/admin/gallery/{photo['id']}", json={"alt": "Vase"}).json()["position"] == 9
    assert [p["id"] for p in admin.get("/api/admin/state").json()["gallery"]][-1] == photo["id"]
    key = photo["url"].removeprefix("medias/")
    assert admin.delete(f"/api/admin/gallery/{photo['id']}").status_code == 204
    assert admin.get("/" + photo["url"]).status_code == 404 and key not in os.listdir(admin.app.state.files.directory)
    assert admin.delete(f"/api/admin/gallery/{photo['id']}").status_code == 404
    assert admin.put(f"/api/admin/gallery/{photo['id']}", json={"alt": "Vase"}).status_code == 404


@pytest.mark.parametrize("body, kind, params, status", [
    (PNG, "image/svg+xml", {}, 415), (b"<svg onload=alert(1)>", "image/png", {}, 415), (JPEG, "image/png", {}, 415),
    (PNG, "image/png", {"alt": "ab"}, 422), (PNG, "image/png", {"alt": ""}, 422),
    (b"\x89PNG\r\n\x1a\n" + b"\x00" * (2 * 1024 * 1024), "image/png", {}, 413),
    (b"\x00" * (3 * 1024 * 1024), "image/png", {}, 413),
])
def test_images_refusees(admin, body, kind, params, status):
    r = add_photo(admin, body, kind, **params)
    assert r.status_code == status
    assert admin.get("/api/config").json()["gallery"] == []
    assert not [f for f in os.listdir(admin.app.state.files.directory) if f.endswith((".png", ".jpg", ".webp"))]


def test_une_image_ratee_ne_laisse_rien(admin, monkeypatch):
    def failing_commit(self):
        raise RuntimeError("base injoignable")

    monkeypatch.setattr(Session, "commit", failing_commit)
    assert add_photo(admin).status_code == 500
    monkeypatch.undo()
    assert os.listdir(admin.app.state.files.directory) == []


def test_les_medias_ne_servent_jamais_les_fichiers_des_clients(admin, print_item):
    placed = admin.post("/api/orders", json={"contact": CONTACT, "items": [print_item]}).json()
    admin.put(f"/api/orders/{placed['id']}/files/0", params={"name": "a.stl"}, content=b"solid\n",
              headers={"content-type": "application/octet-stream", "x-upload-token": placed["uploadToken"]})
    (key,) = os.listdir(admin.app.state.files.directory)
    assert admin.get(f"/medias/{key}").status_code in (404, 422)
    assert admin.get("/medias/" + "0" * 32 + ".png").status_code == 404


def test_type_d_image_reconnu_au_contenu():
    assert (image_type(PNG), image_type(JPEG), image_type(WEBP), image_type(b"GIF89a")) == (
        "image/png", "image/jpeg", "image/webp", None)


# ── Référencement ──────────────────────────────────────────────────────────
def test_robots_et_plan_du_site(client):
    robots = client.get("/robots.txt")
    assert robots.status_code == 200 and robots.headers["content-type"].startswith("text/plain")
    for line in ("Disallow: /admin", "Disallow: /suivi/", "Disallow: /facture/", "Disallow: /api/",
                 "Sitemap: http://testserver/sitemap.xml"):
        assert line in robots.text
    sitemap = client.get("/sitemap.xml")
    assert sitemap.headers["content-type"].startswith("application/xml")
    assert "<loc>http://testserver/boutique</loc>" in sitemap.text and "<loc>http://testserver/cgv</loc>" in sitemap.text
    assert "/admin" not in sitemap.text and "/suivi" not in sitemap.text


def test_adresse_publique_dans_le_plan_du_site():
    from tests.conftest import make_client
    client = make_client(public_url="https://atelier.example.fr/")
    assert "<loc>https://atelier.example.fr/</loc>" in client.get("/sitemap.xml").text
