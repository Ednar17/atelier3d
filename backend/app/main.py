"""Application FastAPI : API de devis/commande + service du front Angular compilé.

Lancer en local :  uvicorn app.main:app --port 8000   (depuis le dossier backend/)
"""
import logging
from collections.abc import Iterator
from dataclasses import asdict

from fastapi import APIRouter, Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from .admin import build_admin_router
from .catalog import Catalog, CatalogCache
from .db import init_db, make_engine
from .orders import OrderError, create_order, estimate_print, quote_order
from .schemas import ConfigOut, OrderCreated, OrderCreateRequest, OrderQuote, OrderRequest, PrintEstimate, PrintQuoteRequest
from .security import BodyLimitMiddleware, RateLimiter, SecurityHeadersMiddleware, json_only, same_origin
from .settings import Settings, load_settings
from .workshop import PRINTER, TECHNOLOGIES

log = logging.getLogger("atelier3d")


class SpaStaticFiles(StaticFiles):
    """Sert le front compilé ; toute route applicative (/boutique…) renvoie index.html."""

    async def get_response(self, path: str, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            if exc.status_code == 404 and "." not in path.rsplit("/", 1)[-1]:
                return await super().get_response("index.html", scope)
            raise


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    # Documentation interactive désactivée : elle charge des scripts externes et décrit l'API aux curieux.
    app = FastAPI(title="Atelier 3D", docs_url=None, redoc_url=None, openapi_url=None)

    engine = make_engine(settings.database_url)
    session_factory = init_db(engine)
    app.state.engine = engine
    catalog_cache = CatalogCache(session_factory, settings.catalog_ttl_seconds)
    app.state.catalog_cache = catalog_cache

    def get_catalog() -> Catalog:
        return catalog_cache.get()

    def get_session() -> Iterator[Session]:
        # Une transaction par requête. Rien n'est écrit tant que la route n'a pas appelé
        # session.commit() ; toute erreur, et toute sortie sans commit, annule l'ensemble.
        with session_factory() as session:
            try:
                yield session
            except BaseException:
                session.rollback()
                raise

    read_limit = RateLimiter(settings.rate_limit_per_minute, trust_proxy=settings.trust_proxy)
    order_limit = RateLimiter(settings.order_limit_per_minute, trust_proxy=settings.trust_proxy)
    write_guards = [Depends(same_origin), Depends(json_only)]

    api = APIRouter(prefix="/api")

    @api.get("/config", response_model=ConfigOut, dependencies=[Depends(read_limit)])
    def get_config(catalog: Catalog = Depends(get_catalog)):
        return ConfigOut(
            bed=PRINTER.bed,
            min_unit_cents=round(catalog.pricing.min_unit_price * 100),
            technologies=[asdict(t) for t in TECHNOLOGIES],
            materials=catalog.materials,
            qualities=catalog.qualities,
            colors=catalog.colors,
            products=catalog.products,
        )

    @api.post("/quotes/print", response_model=PrintEstimate, dependencies=[Depends(read_limit), *write_guards])
    def quote_print(body: PrintQuoteRequest, catalog: Catalog = Depends(get_catalog)):
        return asdict(estimate_print(catalog, body.geometry, body.options, body.qty))

    @api.post("/orders/quote", response_model=OrderQuote, dependencies=[Depends(read_limit), *write_guards])
    def quote(body: OrderRequest, catalog: Catalog = Depends(get_catalog)):
        return quote_order(catalog, body)

    @api.post("/orders", response_model=OrderCreated, status_code=201, dependencies=[Depends(order_limit), *write_guards])
    def place_order(body: OrderCreateRequest, session: Session = Depends(get_session), catalog: Catalog = Depends(get_catalog)):
        order, quoted = create_order(session, catalog, body)
        created = OrderCreated(id=order.id, status=order.status, **quoted.model_dump())
        # Validation AVANT de répondre : si l'enregistrement échoue, le client reçoit une
        # erreur et rien n'est conservé. Une commande et ses lignes sont écrites ensemble ou pas du tout.
        session.commit()
        return created

    # Avant la route « attrape-tout » ci-dessous, sinon /api/admin/* répondrait toujours 404.
    api.include_router(build_admin_router(settings, get_session, catalog_cache, write_guards))

    @api.api_route("/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def api_not_found(rest: str):
        raise StarletteHTTPException(404, "Introuvable")

    app.include_router(api)

    # Deux sondes. /healthz, appelée en boucle par l'orchestrateur, ne touche pas la base :
    # elle ne coûte rien et laisse une base facturée à l'usage se mettre en veille.
    # /readyz vérifie la base ; à utiliser au déploiement ou pour le diagnostic.
    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    def readyz(session: Session = Depends(get_session)):
        session.execute(select(1))
        return {"status": "ok"}

    # ── Erreurs : format unique, jamais de détail interne ni d'écho de l'entrée ──
    @app.exception_handler(OrderError)
    async def on_order_error(_: Request, exc: OrderError):
        return JSONResponse({"error": exc.message, "field": exc.field}, status_code=422)

    @app.exception_handler(RequestValidationError)
    async def on_invalid(_: Request, exc: RequestValidationError):
        fields = [".".join(str(p) for p in e["loc"] if p != "body") for e in exc.errors()][:10]
        return JSONResponse({"error": "Requête invalide.", "fields": fields}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def on_http_error(_: Request, exc: StarletteHTTPException):
        return JSONResponse({"error": str(exc.detail)}, status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(Exception)
    async def on_crash(_: Request, exc: Exception):
        log.exception("Erreur non gérée", exc_info=exc)  # détail dans les journaux serveur uniquement
        return JSONResponse({"error": "Erreur interne."}, status_code=500)

    if settings.static_dir and settings.static_dir.is_dir():
        app.mount("/", SpaStaticFiles(directory=settings.static_dir, html=True), name="front")

    # Le dernier ajouté est le plus externe : hôte → en-têtes → compression → taille → application.
    app.add_middleware(BodyLimitMiddleware, max_bytes=64 * 1024)
    # Compression gzip des réponses de plus de 1 Ko : scripts, lecteur STEP (7 Mo) et catalogue
    # voyagent 3 à 4 fois plus légers. Les réponses ne mêlent jamais secret et saisie du visiteur.
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
    app.add_middleware(SecurityHeadersMiddleware, trust_proxy=settings.trust_proxy, catalog_max_age=int(settings.catalog_ttl_seconds))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
    return app


def __getattr__(name: str):
    # `uvicorn app.main:app` construit l'application à la demande ; les tests appellent create_app().
    if name == "app":
        return create_app()
    raise AttributeError(name)
