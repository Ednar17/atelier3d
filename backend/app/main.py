"""Application FastAPI : API de devis/commande + service du front Angular compilé.

Lancer en local :  uvicorn app.main:app --port 8000   (depuis le dossier backend/)
"""
import logging
import re
import time
from collections.abc import Iterator
from dataclasses import asdict
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, Header, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from .admin import build_admin_router
from .catalog import Catalog, CatalogCache
from .db import init_db, make_engine
from .files import FileStore, TooLarge, clean_name, extension
from .mailer import Mailer
from .models import Order
from .orders import (OrderError, close_uploads_if_complete, create_order, estimate_print, open_uploads, quote_order,
                     upload_allowed)
from .schemas import (MAX_LINES, ConfigOut, OrderCreated, OrderCreateRequest, OrderLineOut, OrderQuote, OrderRequest,
                      PrintEstimate, PrintQuoteRequest, TrackingEvent, TrackingOut)
from .security import BodyLimitMiddleware, RateLimiter, SecurityHeadersMiddleware, json_only, same_origin
from .settings import Settings, load_settings
from .tracking import STATUSES, notify
from .workshop import TECHNOLOGIES

log = logging.getLogger("atelier3d")

UPLOAD_PATH = re.compile(r"/api/orders/[0-9a-f-]{36}/files/\d+")
OrderId = Annotated[str, Path(pattern=r"^[0-9a-f-]{36}$")]
TrackingToken = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{20,64}$")]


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
    upload_max = int(settings.upload_max_mb * 1024 * 1024)
    files = FileStore(settings.upload_dir, upload_max)
    app.state.files = files
    app.state.mailer = Mailer(settings)

    def schedule_mail(background: BackgroundTasks, event_id: int, request: Request) -> None:
        """Après la validation en base : l'e-mail part en tâche de fond, la réponse n'attend pas."""
        base_url = settings.public_url or str(request.base_url)
        background.add_task(notify, session_factory, app.state.mailer, event_id, base_url)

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
    upload_limit = RateLimiter(settings.upload_limit_per_minute, trust_proxy=settings.trust_proxy)
    track_limit = RateLimiter(settings.track_limit_per_minute, trust_proxy=settings.trust_proxy)
    write_guards = [Depends(same_origin), Depends(json_only)]

    api = APIRouter(prefix="/api")

    @api.get("/config", response_model=ConfigOut, dependencies=[Depends(read_limit)])
    def get_config(catalog: Catalog = Depends(get_catalog)):
        return ConfigOut(
            bed=catalog.printer.bed,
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
    def place_order(body: OrderCreateRequest, request: Request, background: BackgroundTasks,
                    session: Session = Depends(get_session), catalog: Catalog = Depends(get_catalog)):
        order, quoted = create_order(session, catalog, body)
        token = open_uploads(order, time.time())
        created = OrderCreated(id=order.id, status=order.status, upload_token=token, tracking_token=order.tracking_token,
                               **quoted.model_dump())
        # Validation AVANT de répondre : si l'enregistrement échoue, le client reçoit une
        # erreur et rien n'est conservé. Une commande et ses lignes sont écrites ensemble ou pas du tout.
        session.commit()
        schedule_mail(background, order.events[0].id, request)     # confirmation au client
        return created

    @api.get("/track/{token}", response_model=TrackingOut, dependencies=[Depends(track_limit)])
    def track(token: TrackingToken, session: Session = Depends(get_session)):
        """Page de suivi : on y accède par le jeton aléatoire de la commande, jamais par son numéro."""
        order = session.scalars(select(Order).where(Order.tracking_token == token)
                                .options(selectinload(Order.lines), selectinload(Order.events))).first()
        if order is None:
            raise HTTPException(404, "Introuvable")
        return TrackingOut(
            number=order.id[:8].upper(), status=order.status, label=STATUSES[order.status], created_at=order.created_at,
            lines=[OrderLineOut.model_validate(line) for line in sorted(order.lines, key=lambda line: line.id)],
            total_cents=order.total_cents, currency=order.currency, tracking_number=order.tracking_number,
            history=[TrackingEvent(status=e.status, label=STATUSES[e.status], at=e.at) for e in order.events],
        )

    @api.put("/orders/{order_id}/files/{index}", status_code=204, dependencies=[Depends(upload_limit), Depends(same_origin)])
    async def upload_file(order_id: OrderId, index: Annotated[int, Path(ge=0, lt=MAX_LINES)],
                          name: Annotated[str, Query(min_length=1, max_length=255)], request: Request,
                          x_upload_token: Annotated[str, Header(max_length=128)] = ""):
        """Fichier d'origine d'une ligne « impression », envoyé juste après la commande.
        Corps : le fichier brut. Exige le jeton remis par POST /api/orders : pas d'envoi anonyme."""
        if not request.headers.get("content-type", "").lower().startswith("application/octet-stream"):
            raise HTTPException(415, "Content-Type application/octet-stream attendu.")
        ext = extension(name)
        if ext is None:
            raise OrderError("Format refusé : STL, STEP, 3MF ou OBJ.", "name")
        with session_factory() as session:
            order = session.get(Order, order_id)
            # Commande inconnue, jeton faux ou périmé : même réponse, rien à apprendre.
            if not upload_allowed(order, x_upload_token, time.time()):
                raise HTTPException(403, "Envoi non autorisé.")
            lines = sorted(order.lines, key=lambda line: line.id)
            if index >= len(lines):
                raise HTTPException(404, "Introuvable")
            line = lines[index]
            if line.type != "print" or line.file_key:
                raise HTTPException(409, "Cette ligne n'attend pas de fichier.")
            try:
                key, size = await files.save(request.stream(), ext)
            except TooLarge:
                raise HTTPException(413, "Fichier trop volumineux.") from None
            try:
                line.file_key, line.file_name, line.file_size = key, clean_name(name), size
                close_uploads_if_complete(order)
                session.commit()
            except BaseException:
                session.rollback()
                files.delete(key)      # pas de fichier orphelin si l'enregistrement échoue
                raise
        log.info("fichier reçu pour la commande %s (%d octets)", order_id[:8], size)

    # Avant la route « attrape-tout » ci-dessous, sinon /api/admin/* répondrait toujours 404.
    api.include_router(build_admin_router(settings, get_session, catalog_cache, write_guards, files, schedule_mail,
                                          lambda: app.state.mailer.enabled))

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
    # Seule la route d'envoi des fichiers accepte de gros corps (avec une marge : le flux est aussi
    # mesuré pendant la réception, et un fichier de plus de upload_max octets y est refusé).
    app.add_middleware(BodyLimitMiddleware, max_bytes=64 * 1024, large=(UPLOAD_PATH, upload_max + 64 * 1024))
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
