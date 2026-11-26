"""Tests fonctionnels : l'API vue de l'extérieur, base de données comprise."""
import copy

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Order, OrderLine, Product
from tests.conftest import CONTACT, make_client


# ── Catalogue ──────────────────────────────────────────────────────────────
def test_config_expose_le_catalogue_sans_les_tarifs_internes(client):
    r = client.get("/api/config")
    assert r.status_code == 200
    data = r.json()
    assert data["bed"] == [256, 256, 256]
    assert [t["id"] for t in data["technologies"] if t["enabled"]] == ["fdm"]
    assert {m["id"] for m in data["materials"]} == {"pla", "petg", "abs", "asa", "tpu"}
    assert len(data["products"]) == 8 and data["products"][0]["priceCents"] == 990
    assert "pricePerKgCents" not in r.text and "machine" not in r.text


def test_produit_desactive_absent_du_catalogue_et_non_commandable(client, product_item):
    with Session(client.app.state.engine) as s, s.begin():
        s.get(Product, "crochet").active = False
    assert "crochet" not in {p["id"] for p in client.get("/api/config").json()["products"]}
    assert client.post("/api/orders", json={"contact": CONTACT, "items": [product_item]}).status_code == 422


# ── Devis d'impression ─────────────────────────────────────────────────────
def test_devis_impression(client, print_item):
    body = {k: print_item[k] for k in ("geometry", "options", "qty")}
    r = client.post("/api/quotes/print", json=body)
    assert r.status_code == 200
    e = r.json()
    assert e["totalCents"] == e["unitCents"] * 1 + e["setupCents"]
    assert e["supportCents"] == 150 and e["grams"] > 0 and e["seconds"] > 0


def test_devis_reference_inconnue(client, print_item):
    body = copy.deepcopy({k: print_item[k] for k in ("geometry", "options", "qty")})
    body["options"]["material"] = "adamantium"
    r = client.post("/api/quotes/print", json=body)
    assert r.status_code == 422 and r.json() == {"error": "Référence inconnue.", "field": "options.material"}


# ── Commandes : le serveur fait autorité ───────────────────────────────────
def test_chiffrage_commande_mixte(client, product_item, print_item):
    r = client.post("/api/orders/quote", json={"items": [product_item, print_item]})
    assert r.status_code == 200
    q = r.json()
    assert q["lines"][0] == {"type": "product", "name": "Crochet mural", "details": "Noir", "qty": 2,
                             "unitCents": 490, "feeCents": 0, "totalCents": 980, "verified": True}
    assert q["totalCents"] == sum(line["totalCents"] for line in q["lines"])
    assert q["needsReview"] is True and q["currency"] == "EUR"


def test_un_prix_envoye_par_le_client_est_refuse(client, product_item):
    r = client.post("/api/orders", json={"contact": CONTACT, "items": [{**product_item, "unitCents": 1}]})
    assert r.status_code == 422


def test_commande_enregistree_au_prix_du_serveur(client, product_item, print_item):
    r = client.post("/api/orders", json={"contact": CONTACT, "items": [product_item, print_item]})
    assert r.status_code == 201
    created = r.json()
    assert created["status"] == "pending_payment" and len(created["id"]) == 36
    with Session(client.app.state.engine) as s:
        order = s.get(Order, created["id"])
        assert order.total_cents == created["totalCents"] and order.needs_review is True
        lines = s.scalars(select(OrderLine).where(OrderLine.order_id == order.id).order_by(OrderLine.id)).all()
        assert [line.type for line in lines] == ["product", "print"]
        assert lines[0].total_cents == 980 and lines[0].spec["id"] == "crochet"
        assert lines[1].spec["geometry"]["supportVolume"] == 20000


def test_commande_invalide_rien_n_est_enregistre(client, product_item):
    bad = {**product_item, "id": "inexistant"}
    assert client.post("/api/orders", json={"contact": CONTACT, "items": [product_item, bad]}).status_code == 422
    with Session(client.app.state.engine) as s:
        assert s.scalars(select(Order)).all() == []


def test_injection_sql_dans_une_reference_sans_effet(client, product_item):
    r = client.post("/api/orders", json={"contact": CONTACT, "items": [{**product_item, "id": "x'; DROP TABLE orders; --"}]})
    assert r.status_code == 422
    assert client.post("/api/orders", json={"contact": CONTACT, "items": [product_item]}).status_code == 201  # la table existe toujours


def test_erreur_de_validation_sans_echo_de_l_entree(client, product_item):
    r = client.post("/api/orders", json={"contact": CONTACT, "items": [{**product_item, "qty": "<script>alert(1)</script>"}]})
    assert r.status_code == 422
    assert r.json() == {"error": "Requête invalide.", "fields": ["items.0.product.qty"]}
    assert "script" not in r.text


# ── Défenses HTTP ──────────────────────────────────────────────────────────
def test_en_tetes_de_securite_sur_toutes_les_reponses(client):
    for path in ("/api/config", "/healthz", "/api/inconnu"):
        h = client.get(path).headers
        assert "default-src 'self'" in h["content-security-policy"]
        assert "unsafe-inline" not in h["content-security-policy"]
        assert h["x-content-type-options"] == "nosniff" and h["x-frame-options"] == "DENY"
        assert h["referrer-policy"] == "no-referrer" and h["cache-control"] == "no-store"


def test_hsts_uniquement_derriere_un_proxy_https_de_confiance(client):
    assert "strict-transport-security" not in client.get("/healthz", headers={"x-forwarded-proto": "https"}).headers
    trusted = make_client(trust_proxy=True)
    assert "strict-transport-security" in trusted.get("/healthz", headers={"x-forwarded-proto": "https"}).headers


def test_origine_etrangere_refusee(client, product_item):
    r = client.post("/api/orders", json={"contact": CONTACT, "items": [product_item]}, headers={"origin": "https://site-pirate.example"})
    assert r.status_code == 403
    ok = client.post("/api/orders", json={"contact": CONTACT, "items": [product_item]}, headers={"origin": "http://testserver"})
    assert ok.status_code == 201


def test_hote_inconnu_refuse(client):
    assert client.get("/api/config", headers={"host": "pirate.example"}).status_code == 400


def test_content_type_json_obligatoire(client):
    r = client.post("/api/orders", content='{"items":[]}', headers={"content-type": "text/plain"})
    assert r.status_code == 415


def test_json_invalide(client):
    r = client.post("/api/orders", content="{pas du json", headers={"content-type": "application/json"})
    assert r.status_code == 422 and r.json()["error"] == "Requête invalide."


def test_corps_trop_volumineux(client):
    r = client.post("/api/orders", content=b"x" * 70_000, headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_limite_de_debit_sur_les_commandes(product_item):
    limited = make_client(order_limit_per_minute=3)
    codes = [limited.post("/api/orders", json={"contact": CONTACT, "items": [product_item]}).status_code for _ in range(5)]
    assert codes == [201, 201, 201, 429, 429]
    assert limited.post("/api/orders", json={"contact": CONTACT, "items": [product_item]}).headers["retry-after"] == "60"


def test_methodes_et_routes_inconnues(client):
    assert client.get("/api/orders").status_code in (404, 405)
    assert client.delete("/api/config").status_code in (404, 405)
    assert client.get("/api/admin").status_code == 404
    assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404


def test_erreur_interne_sans_detail(client, monkeypatch):
    import app.main as main

    def boom(*_a, **_k):
        raise RuntimeError("mot de passe = hunter2")

    monkeypatch.setattr(main, "quote_order", boom)
    r = client.post("/api/orders/quote", json={"items": [{"type": "product", "id": "crochet", "color": "noir", "qty": 1}]})
    assert r.status_code == 500 and r.json() == {"error": "Erreur interne."}


# ── Service du front compilé ───────────────────────────────────────────────
def _static_client(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>Atelier 3D</title>", encoding="utf-8")
    (tmp_path / "main-ABCD1234.js").write_text("console.log(1)", encoding="utf-8")
    secret = tmp_path.parent / "secret.txt"
    secret.write_text("confidentiel", encoding="utf-8")
    return make_client(static_dir=tmp_path)


def test_front_servi_avec_routes_applicatives(tmp_path):
    c = _static_client(tmp_path)
    assert "Atelier 3D" in c.get("/").text
    assert "Atelier 3D" in c.get("/boutique").text  # route Angular → index.html
    js = c.get("/main-ABCD1234.js")
    assert js.status_code == 200 and "immutable" in js.headers["cache-control"]
    assert c.get("/").headers["cache-control"] == "no-cache"
    assert c.get("/absent.js").status_code == 404


def test_eval_autorise_uniquement_dans_le_worker_step(tmp_path):
    (tmp_path / "occt").mkdir()
    (tmp_path / "occt" / "step-worker.js").write_text("// worker", encoding="utf-8")
    c = _static_client(tmp_path)
    page = c.get("/").headers["content-security-policy"]
    worker = c.get("/occt/step-worker.js").headers["content-security-policy"]
    assert "unsafe-eval" not in page and "script-src 'self';" in page
    assert "'unsafe-eval'" in worker and "default-src 'none'" in worker


def test_impossible_de_sortir_du_dossier_public(tmp_path):
    c = _static_client(tmp_path)
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/..%2fsecret.txt", "/%2e%2e%5csecret.txt", "/a/../../secret.txt"):
        r = c.get(path)
        assert "confidentiel" not in r.text, path
