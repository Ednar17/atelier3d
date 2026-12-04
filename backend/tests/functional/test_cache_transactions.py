"""Cache du catalogue (moins de requêtes en base) et transactions (rien d'écrit à moitié)."""
import pytest
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

import app.main as main_module
from app.catalog import CatalogCache
from app.db import init_db, make_engine
from app.models import Order, OrderLine, Product
from tests.conftest import CONTACT, make_client


def count_selects(client) -> list[str]:
    """Enregistre chaque SELECT réellement envoyé à la base."""
    seen: list[str] = []

    @event.listens_for(client.app.state.engine, "before_cursor_execute")
    def record(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            seen.append(statement)

    return seen


def orders_in_db(client) -> tuple[int, int]:
    with Session(client.app.state.engine) as s:
        return s.scalar(select(func.count()).select_from(Order)), s.scalar(select(func.count()).select_from(OrderLine))


# ── Cache du catalogue ─────────────────────────────────────────────────────
def test_le_catalogue_n_est_lu_en_base_qu_une_fois_par_periode(product_item, print_item):
    client = make_client(catalog_ttl_seconds=60)
    selects = count_selects(client)
    for _ in range(5):
        assert client.get("/api/config").status_code == 200
        assert client.post("/api/quotes/print", json={k: print_item[k] for k in ("geometry", "options", "qty")}).status_code == 200
        assert client.post("/api/orders/quote", json={"items": [product_item, print_item]}).status_code == 200
    # 15 requêtes HTTP, une seule lecture du catalogue : 9 SELECT (tarifs, machine, vente, textes, galerie, matières, qualités, couleurs, produits).
    assert len(selects) == 9


def test_sans_cache_chaque_requete_relit_la_base(client):
    selects = count_selects(client)
    client.get("/api/config")
    client.get("/api/config")
    assert len(selects) == 18


def test_une_modification_en_base_apparait_apres_expiration_ou_invalidation(product_item):
    client = make_client(catalog_ttl_seconds=60)
    price = lambda: next(p for p in client.get("/api/config").json()["products"] if p["id"] == "crochet")["priceCents"]
    before = price()
    with Session(client.app.state.engine) as s, s.begin():
        s.get(Product, "crochet").price_cents = before + 100
    assert price() == before                      # encore la copie en mémoire
    client.app.state.catalog_cache.invalidate()
    assert price() == before + 100
    # Le prix facturé suit la même copie que le prix affiché.
    order = client.post("/api/orders", json={"contact": CONTACT, "items": [product_item]}).json()
    assert order["totalCents"] == (before + 100) * product_item["qty"]


def test_le_cache_expire_tout_seul():
    now = [1000.0]
    engine = make_engine("sqlite://")
    cache = CatalogCache(init_db(engine), ttl=60, clock=lambda: now[0])
    first = cache.get()
    assert cache.get() is first
    now[0] += 59
    assert cache.get() is first
    now[0] += 2
    assert cache.get() is not first


def test_le_catalogue_public_est_cachable_mais_jamais_un_devis_ni_une_commande(product_item):
    client = make_client(catalog_ttl_seconds=60)
    assert client.get("/api/config").headers["cache-control"] == "public, max-age=60"
    assert client.post("/api/orders/quote", json={"items": [product_item]}).headers["cache-control"] == "no-store"
    assert client.post("/api/orders", json={"contact": CONTACT, "items": [product_item]}).headers["cache-control"] == "no-store"
    assert make_client().get("/api/config").headers["cache-control"] == "no-store"   # cache coupé


# ── Sondes ─────────────────────────────────────────────────────────────────
def test_la_sonde_de_vie_ne_touche_pas_la_base_la_sonde_de_disponibilite_si(client):
    selects = count_selects(client)
    assert client.get("/healthz").json() == {"status": "ok"}
    assert selects == []
    assert client.get("/readyz").json() == {"status": "ok"}
    assert len(selects) == 1


# ── Transactions ───────────────────────────────────────────────────────────
def test_une_commande_et_ses_lignes_sont_ecrites_ensemble(client, product_item, print_item):
    assert client.post("/api/orders", json={"contact": CONTACT, "items": [product_item, print_item]}).status_code == 201
    assert orders_in_db(client) == (1, 2)


def test_une_panne_apres_l_ecriture_annule_toute_la_commande(client, product_item, print_item, monkeypatch):
    real = main_module.create_order

    def crash_after_write(session, catalog, request):
        real(session, catalog, request)          # commande et lignes envoyées à la base (flush)…
        raise RuntimeError("panne simulée")      # …puis la requête échoue avant la validation

    monkeypatch.setattr(main_module, "create_order", crash_after_write)
    r = client.post("/api/orders", json={"contact": CONTACT, "items": [product_item, print_item]})
    assert r.status_code == 500 and r.json() == {"error": "Erreur interne."}
    assert orders_in_db(client) == (0, 0)


def test_un_echec_de_validation_en_base_est_signale_au_client_et_rien_n_est_garde(client, product_item, monkeypatch):
    def failing_commit(self):
        raise RuntimeError("connexion à la base perdue")

    monkeypatch.setattr(Session, "commit", failing_commit)
    r = client.post("/api/orders", json={"contact": CONTACT, "items": [product_item]})
    monkeypatch.undo()
    # Le client ne reçoit jamais « commande enregistrée » si l'enregistrement a échoué.
    assert r.status_code == 500
    assert orders_in_db(client) == (0, 0)


def test_une_ligne_invalide_fait_echouer_toute_la_commande(client, product_item):
    bad = {**product_item, "id": "inconnu"}
    assert client.post("/api/orders", json={"contact": CONTACT, "items": [product_item, bad]}).status_code == 422
    assert orders_in_db(client) == (0, 0)


@pytest.mark.parametrize("path", ["/api/config", "/api/orders/quote", "/api/orders"])
def test_aucune_requete_ne_garde_de_connexion_a_la_base(tmp_path, product_item, path):
    # Base sur fichier : un vrai groupe de connexions, dont on peut compter les emprunts.
    client = make_client(database_url=f"sqlite:///{(tmp_path / 'test.db').as_posix()}", order_limit_per_minute=1000,
                         order_limit_per_hour=1000)
    for i in range(30):  # plus que la taille du groupe : une fuite bloquerait ici
        contact = {**CONTACT, "email": f"client{i}@exemple.fr"}   # une boîte par commande (limite par boîte, T2)
        body = {"items": [product_item], **({"contact": contact} if path == "/api/orders" else {})}
        r = client.get(path) if path == "/api/config" else client.post(path, json=body)
        assert r.status_code in (200, 201)
    assert client.app.state.engine.pool.checkedout() == 0
    if path == "/api/orders":                 # une commande refusée par la limite par boîte ne garde rien non plus
        from tests.functional.test_tracking import FakeMailer
        client.app.state.mailer = FakeMailer()     # limite par boîte : seulement si les e-mails partent (U2)
        for _ in range(6):
            client.post(path, json={"items": [product_item], "contact": CONTACT})
        assert client.app.state.engine.pool.checkedout() == 0
    client.app.state.engine.dispose()


# ── Compression ────────────────────────────────────────────────────────────
def test_les_reponses_volumineuses_sont_compressees(client):
    raw = client.get("/api/config", headers={"accept-encoding": "identity"})
    packed = client.get("/api/config", headers={"accept-encoding": "gzip"})
    assert "content-encoding" not in raw.headers
    assert packed.headers["content-encoding"] == "gzip" and "accept-encoding" in packed.headers["vary"].lower()
    assert packed.json() == raw.json()
    assert int(packed.headers["content-length"]) < len(raw.content) / 2
    # Les en-têtes de sécurité restent posés sur la réponse compressée.
    assert packed.headers["x-content-type-options"] == "nosniff" and "default-src 'self'" in packed.headers["content-security-policy"]


def test_les_petites_reponses_ne_sont_pas_compressees(client):
    assert "content-encoding" not in client.get("/healthz", headers={"accept-encoding": "gzip"}).headers


def test_les_commandes_sont_indexees_par_date():
    from app.models import Order
    assert any(index.columns.keys() == ["created_at"] for index in Order.__table__.indexes)
