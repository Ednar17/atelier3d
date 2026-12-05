"""Briques techniques : configuration, connexion à la base, défenses HTTP bas niveau, outils."""
import asyncio
import threading
import time

import pytest
from starlette.requests import Request

import app.admin_password as admin_password
import app.main as main_module
from app.admin_auth import verify_password
from app.catalog import Catalog, CatalogCache
from app.db import init_db, make_engine
from app.workshop import PRINTER
from app.security import BodyLimitMiddleware, RateLimiter, SecurityHeadersMiddleware
from app.settings import Settings, load_settings
from tests.conftest import make_client


# ── Configuration ──────────────────────────────────────────────────────────
def test_configuration_lue_dans_l_environnement(monkeypatch, tmp_path):
    for name, value in {
        "DATABASE_URL": "sqlite://", "TRUST_PROXY": "1", "ALLOWED_HOSTS": " a.example , b.example ,",
        "STATIC_DIR": str(tmp_path), "RATE_LIMIT_PER_MINUTE": "7", "ORDER_LIMIT_PER_MINUTE": "3",
        "CATALOG_TTL_SECONDS": "-5", "ADMIN_PASSWORD_HASH": "  scrypt:aa:bb  ", "ADMIN_SESSION_HOURS": "2",
        "ADMIN_LOGIN_LIMIT_PER_MINUTE": "9",
    }.items():
        monkeypatch.setenv(name, value)
    s = load_settings()
    assert s.database_url == "sqlite://" and s.trust_proxy is True
    assert s.allowed_hosts == ("a.example", "b.example") and s.static_dir == tmp_path
    assert (s.rate_limit_per_minute, s.order_limit_per_minute, s.admin_login_limit_per_minute) == (7, 3, 9)
    assert s.catalog_ttl_seconds == 0                # une durée négative est ramenée à « pas de cache »
    assert s.admin_password_hash == "scrypt:aa:bb" and s.admin_session_hours == 2


def test_configuration_par_defaut_prudente(monkeypatch):
    for name in ("DATABASE_URL", "TRUST_PROXY", "ALLOWED_HOSTS", "STATIC_DIR", "ADMIN_PASSWORD_HASH", "CATALOG_TTL_SECONDS"):
        monkeypatch.delenv(name, raising=False)
    s = load_settings()
    assert s == Settings()
    assert s.trust_proxy is False and s.admin_password_hash == "" and "localhost" in s.allowed_hosts


def test_application_construite_a_la_demande_pour_uvicorn(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    assert main_module.app.title == "Atelier 3D"
    with pytest.raises(AttributeError):
        main_module.inexistant


# ── Base de données ────────────────────────────────────────────────────────
def test_moteur_postgresql_avec_groupe_de_connexions_borne():
    engine = make_engine("postgresql+psycopg://utilisateur:secret@localhost:5432/atelier3d")   # aucune connexion ouverte ici
    assert engine.dialect.name == "postgresql"
    assert engine.pool.size() == 5 and engine.pool._pre_ping is True


def test_initialisation_idempotente_sans_doublon_ni_ecrasement():
    engine = make_engine("sqlite://")
    factory = init_db(engine)
    with factory.begin() as session:
        before = Catalog.load(session)
        from app.models import PricingRules
        session.get(PricingRules, 1).min_unit_cents = 777       # réglage fait par le gérant
        from app.models import PrinterSettings
        session.get(PrinterSettings, 1).time_factor = 1.3
    init_db(engine)                                             # redémarrage du serveur
    with factory() as session:
        after = Catalog.load(session)
    assert len(after.materials) == len(before.materials) == 5 and len(after.products) == 8
    assert after.pricing.min_unit_price == 7.77                 # le redémarrage ne remet pas les valeurs d'usine
    assert after.printer.time_factor == 1.3 and before.printer == PRINTER


# ── Cache du catalogue sous charge ─────────────────────────────────────────
def test_des_requetes_simultanees_ne_relisent_la_base_qu_une_fois(monkeypatch):
    cache = CatalogCache(init_db(make_engine("sqlite://")), ttl=60)
    real, loads = Catalog.load, []

    def slow_load(session):
        loads.append(1)
        time.sleep(0.15)
        return real(session)

    monkeypatch.setattr(Catalog, "load", staticmethod(slow_load))
    results = []
    threads = [threading.Thread(target=lambda: results.append(cache.get())) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(loads) == 1 and len({id(r) for r in results}) == 1


# ── Limite de débit ────────────────────────────────────────────────────────
def request_from(ip: str | None, forwarded: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "headers": headers, "client": (ip, 1234) if ip else None})


def test_limite_de_debit_par_adresse_avec_fenetre_glissante(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    limiter = RateLimiter(2, window_seconds=60)
    limiter(request_from("1.1.1.1"))
    limiter(request_from("1.1.1.1"))
    with pytest.raises(Exception) as refused:
        limiter(request_from("1.1.1.1"))
    assert refused.value.status_code == 429 and refused.value.headers["Retry-After"] == "60"
    limiter(request_from("2.2.2.2"))                 # une autre adresse n'est pas pénalisée
    limiter(request_from(None))                      # client inconnu : compté à part, sans plantage
    now[0] += 61
    limiter(request_from("1.1.1.1"))                 # la fenêtre a glissé


def test_x_forwarded_for_n_est_cru_que_derriere_un_proxy_de_confiance():
    untrusted = RateLimiter(1)
    untrusted(request_from("9.9.9.9", "1.1.1.1"))
    with pytest.raises(Exception):
        untrusted(request_from("9.9.9.9", "2.2.2.2"))    # changer l'en-tête ne contourne pas la limite

    trusted = RateLimiter(1, trust_proxy=True)
    trusted(request_from("10.0.0.1", "1.1.1.1"))          # le proxy annonce le client 1.1.1.1
    trusted(request_from("10.0.0.1", "2.2.2.2"))          # un autre client, derrière le même proxy
    with pytest.raises(Exception):
        trusted(request_from("10.0.0.1", "1.1.1.1"))
    trusted(request_from("8.8.8.8"))                      # sans en-tête : adresse de connexion


def test_un_client_ne_peut_pas_falsifier_son_adresse_derriere_le_proxy():
    """Le client écrit ce qu'il veut dans X-Forwarded-For ; seule l'adresse ajoutée en dernier par
    notre proxy compte. Sinon, changer l'en-tête à chaque requête rendrait la limite inutile."""
    limiter = RateLimiter(1, trust_proxy=True)
    limiter(request_from("10.0.0.1", "faux-1, 3.3.3.3"))
    with pytest.raises(Exception):
        limiter(request_from("10.0.0.1", "faux-2, 3.3.3.3"))
    with pytest.raises(Exception):
        limiter(request_from("10.0.0.1", "8.8.8.8, faux-3 ,  3.3.3.3 "))


def test_la_memoire_de_la_limite_de_debit_est_bornee(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    limiter = RateLimiter(5, window_seconds=60)
    for i in range(10_001):
        limiter(request_from(f"10.{i // 65536}.{(i // 256) % 256}.{i % 256}"))
    assert len(limiter._hits) == 10_001
    now[0] += 120
    limiter(request_from("172.16.0.1"))
    assert len(limiter._hits) == 1                   # les adresses inactives ont été oubliées


# ── Intergiciels ASGI ──────────────────────────────────────────────────────
def run(coroutine):
    return asyncio.run(coroutine)


def test_les_intergiciels_laissent_passer_ce_qui_n_est_pas_http():
    seen = []

    async def inner(scope, receive, send):
        seen.append(scope["type"])

    for middleware in (SecurityHeadersMiddleware(inner), BodyLimitMiddleware(inner)):
        run(middleware({"type": "lifespan"}, None, None))
    assert seen == ["lifespan", "lifespan"]


def test_corps_trop_gros_refuse_meme_sans_longueur_annoncee():
    """Envoi par morceaux (sans Content-Length) : la limite s'applique à ce qui est réellement reçu."""
    chunks = [{"type": "http.request", "body": b"x" * 600, "more_body": True},
              {"type": "http.request", "body": b"x" * 600, "more_body": False}]
    sent, read = [], []

    async def receive():
        return chunks.pop(0)

    async def send(message):
        sent.append(message)

    async def inner(scope, limited_receive, _send):
        while True:
            message = await limited_receive()
            read.append(len(message.get("body", b"")))
            if not message.get("more_body"):
                break

    run(BodyLimitMiddleware(inner, max_bytes=1000)({"type": "http", "headers": []}, receive, send))
    assert read == [600]                             # le second morceau a fait dépasser la limite
    assert sent[0]["status"] == 413 and b"volumineuse" in sent[1]["body"]


def test_evenement_de_deconnexion_transmis_tel_quel():
    sent = []

    async def receive():
        return {"type": "http.disconnect"}

    async def inner(scope, limited_receive, send):
        sent.append((await limited_receive())["type"])

    run(BodyLimitMiddleware(inner, max_bytes=10)({"type": "http", "headers": [(b"content-length", b"abc")]}, receive, None))
    assert sent == ["http.disconnect"]


# ── Outil de création du mot de passe ──────────────────────────────────────
def answers(monkeypatch, *values):
    pending = list(values)
    monkeypatch.setattr(admin_password.getpass, "getpass", lambda prompt="": pending.pop(0))


def test_outil_mot_de_passe_affiche_une_empreinte_et_jamais_le_mot_de_passe(monkeypatch, capsys):
    answers(monkeypatch, "un-mot-de-passe-long", "un-mot-de-passe-long")
    assert admin_password.main() == 0
    out = capsys.readouterr().out.strip()
    assert out.startswith("ADMIN_PASSWORD_HASH=scrypt:") and "un-mot-de-passe-long" not in out
    assert verify_password("un-mot-de-passe-long", out.split("=", 1)[1])


def test_outil_mot_de_passe_refuse_saisies_differentes_ou_trop_courtes(monkeypatch, capsys):
    answers(monkeypatch, "un-mot-de-passe-long", "un-autre-mot-de-passe")
    assert admin_password.main() == 1
    answers(monkeypatch, "court", "court")
    assert admin_password.main() == 1
    captured = capsys.readouterr()
    assert captured.out == "" and "diffèrent" in captured.err and "trop court" in captured.err


# ── Administration : position explicite à la création ──────────────────────
def test_position_choisie_a_la_creation():
    from tests.functional.test_admin import HASH, PASSWORD, PRODUCT
    client = make_client(admin_password_hash=HASH)
    client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    assert client.put("/api/admin/products/premier", json={**PRODUCT, "position": 0}).json()["position"] == 0
    assert client.put("/api/admin/products/suivant", json=PRODUCT).json()["position"] == 8


# ── Mise à niveau d'une base créée par une version antérieure ──────────────
def test_une_ancienne_base_est_mise_a_niveau_sans_perdre_ses_commandes(tmp_path):
    from sqlalchemy import inspect, text

    from app.db import upgrade_schema

    engine = make_engine(f"sqlite:///{(tmp_path / 'ancienne.db').as_posix()}")
    with engine.begin() as connection:               # schéma des commandes d'avant l'ajout du contact
        connection.execute(text(
            "CREATE TABLE orders (id VARCHAR(36) PRIMARY KEY, status VARCHAR(30), total_cents INTEGER NOT NULL, "
            "currency VARCHAR(3), needs_review BOOLEAN, created_at DATETIME)"))
        connection.execute(text("INSERT INTO orders VALUES ('ancienne-commande', 'pending_payment', 980, 'EUR', 0, '2026-01-01')"))

    init_db(engine)                                  # démarrage de la nouvelle version
    columns = {c["name"] for c in inspect(engine).get_columns("orders")}
    assert {"customer_email", "customer_name"} <= columns
    assert any(i["column_names"] == ["created_at"] for i in inspect(engine).get_indexes("orders"))
    with engine.connect() as connection:
        row = connection.execute(text("SELECT total_cents, customer_email FROM orders")).one()
    assert tuple(row) == (980, "")                   # la commande d'origine est intacte
    assert upgrade_schema(engine) == []              # rejouer la mise à niveau ne fait plus rien
    with engine.connect() as connection:             # table de la machine créée et remplie des réglages d'usine
        machine = connection.execute(text("SELECT bed_x, bed_y, bed_z, walls, time_factor FROM printer_settings")).one()
    assert tuple(machine) == (256, 256, 256, 3, 1.0)
    engine.dispose()


def test_configuration_des_e_mails_et_du_suivi(monkeypatch):
    for name, value in {"SMTP_HOST": " smtp.example.fr ", "SMTP_PORT": "465", "SMTP_USER": "atelier",
                        "SMTP_PASSWORD": "valeur-de-test", "SMTP_FROM": "atelier@example.fr", "SMTP_SECURITY": "SSL",
                        "PUBLIC_URL": "https://atelier.example.fr", "TRACK_LIMIT_PER_MINUTE": "12",
                        "UPLOAD_DIR": "/srv/fichiers", "UPLOAD_MAX_MB": "50", "UPLOAD_LIMIT_PER_MINUTE": "4"}.items():
        monkeypatch.setenv(name, value)
    s = load_settings()
    assert (s.smtp_host, s.smtp_port, s.smtp_user, s.smtp_from, s.smtp_security) == (
        "smtp.example.fr", 465, "atelier", "atelier@example.fr", "ssl")
    assert s.public_url == "https://atelier.example.fr" and s.track_limit_per_minute == 12
    assert (str(s.upload_dir).replace("\\", "/"), s.upload_max_mb, s.upload_limit_per_minute) == ("/srv/fichiers", 50, 4)
    monkeypatch.setenv("SMTP_SECURITY", "n'importe quoi")
    assert load_settings().smtp_security == "starttls"          # valeur inconnue : la plus sûre


def test_une_base_d_avant_l_echeance_du_paiement_est_mise_a_niveau(tmp_path):
    """Base créée par la version précédente (sans `payment_open_since`) : la colonne est ajoutée, et une
    commande en attente dont la page de paiement était déjà ouverte est protégée à partir de la mise à niveau
    (la date d'ouverture est inconnue). Les autres restent à 0."""

    from sqlalchemy import inspect, text

    from app.models import Base
    engine = make_engine(f"sqlite:///{(tmp_path / 'precedente.db').as_posix()}")
    Base.metadata.create_all(engine)
    with engine.begin() as connection:
        if "payment_open_since" in {c["name"] for c in inspect(connection).get_columns("orders")}:
            connection.execute(text("ALTER TABLE orders DROP COLUMN payment_open_since"))
    with engine.begin() as connection:
        for order_id, status, ref in (("ouverte", "pending_payment", "cs_1"), ("jamais", "pending_payment", ""),
                                      ("payee", "paid", "cs_2")):
            connection.execute(text(
                "INSERT INTO orders (id, status, total_cents, currency, needs_review, created_at, payment_ref) "
                "VALUES (:id, :status, 980, 'EUR', 0, '2026-01-01', :ref)"), {"id": order_id, "status": status, "ref": ref})
    before = int(time.time())
    init_db(engine)
    with engine.connect() as connection:
        rows = dict(connection.execute(text("SELECT id, payment_open_since FROM orders")).all())
    assert rows["ouverte"] >= before and rows["jamais"] == 0 and rows["payee"] == 0
