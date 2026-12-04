"""Application FastAPI : API de devis/commande + service du front Angular compilé.

Lancer en local :  python -m app --port 8000   (depuis le dossier backend/ ; voir app/__main__.py)
"""
import hmac
import logging
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, FastAPI, Header, HTTPException, Path, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session, selectinload
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.staticfiles import StaticFiles

from .admin import build_admin_router
from .catalog import Catalog, CatalogCache
from .db import init_db, make_engine
from .files import BadContent, DiskFull, FileStore, KeyedLock, TooLarge, clean_name, extension
from .mailer import Mailer
from .payments import PaymentError, PaymentEvent, SimulatedProvider, make_provider
from .models import Order
from .orders import (OrderError, close_uploads_if_complete, create_order, estimate_print, open_uploads, payment_hold,
                     quote_order, still_purgeable, unpaid_to_purge, upload_allowed)
from .schemas import (MAX_LINES, ConfigOut, InvoiceOut, OrderCreated, OrderCreateRequest, OrderLineOut, OrderQuote,
                      OrderRequest, PageOut, Party, PayIn, PayOut, PhotoOut, PrintEstimate, PrintQuoteRequest, SaleOut,
                      SiteOut, TrackingEvent, TrackingOut, VatOut)
from .security import BodyLimitMiddleware, RateLimiter, SecurityHeadersMiddleware, json_only, mailbox, same_origin
from .settings import Settings, load_settings
from .shop import invoice_label
from .vitrine import MAX_IMAGE_BYTES, PAGES, lead_days, robots, sitemap
from .slicing import HttpSlicer, SliceQueue, orphan_gcode
from .tracking import STATUSES, TransitionError, advance, notify, release_held
from .workshop import TECHNOLOGIES

log = logging.getLogger("atelier3d")

UPLOAD_PATH = re.compile(r"/api/orders/[0-9a-f-]{36}/files/\d+")
GALLERY_PATH = re.compile(r"/api/admin/gallery")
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
    files = FileStore(settings.upload_dir, upload_max, int(settings.min_free_disk_mb * 1024 * 1024))
    order_upload_max = int(settings.order_upload_max_mb * 1024 * 1024)
    app.state.files = files
    app.state.upload_locks = KeyedLock()       # un envoi à la fois par commande : le quota tient
    app.state.mailer = Mailer(settings)
    # Prestataire de paiement (None : paiement en ligne désactivé, règlement hors ligne).
    app.state.payments = make_provider(settings.payment_provider, settings.stripe_secret_key, settings.stripe_webhook_secret)
    # Tranchage en tâche de fond (service séparé). Sans SLICER_URL : estimation seule, comme avant.
    slicer = HttpSlicer(settings.slicer_url, settings.slicer_timeout) if settings.slicer_url else None
    app.state.slicing = SliceQueue(session_factory, catalog_cache, files, slicer, settings.slicer_concurrency)
    app.state.slicing.resume()
    if isinstance(app.state.payments, SimulatedProvider):
        log.warning("PAIEMENT SIMULÉ ACTIF : réservé aux tests, ne jamais l'utiliser en production.")

    last_purge = [0.0]

    def purge_unpaid(now: float) -> None:
        """Efface les commandes jamais payées au-delà de la durée de conservation, avec leurs fichiers :
        sinon, des commandes passées pour rien finissent par remplir le disque. Seulement si le paiement
        en ligne est actif (sans lui, une commande « en attente » attend un règlement hors ligne), et au
        plus une fois par heure."""
        days = settings.unpaid_retention_days
        if app.state.payments is None or days <= 0 or now - last_purge[0] < 3600:
            return
        last_purge[0] = now
        with session_factory() as session:
            before = datetime.fromtimestamp(now - days * 86400, UTC)
            stale = [order for order in unpaid_to_purge(session, before, now)
                     if still_purgeable(session, order, before, now)]
            keys = [line.file_key for order in stale for line in order.lines if line.file_key]
            gcodes = [line.gcode_key for order in stale for line in order.lines if line.gcode_key]
            for order in stale:
                session.delete(order)
            session.flush()
            keys += orphan_gcode(session, gcodes)
            session.commit()
        for key in keys:                    # après la validation, comme une suppression par le gérant
            files.delete(key)
        if stale:
            log.info("purge : %d commande(s) impayée(s) de plus de %d jours effacée(s)", len(stale), days)

    purge_unpaid(time.time())

    # Plafond global d'e-mails par heure, pour les seules confirmations de commande (déclenchées par un
    # inconnu) : au-delà, la commande reste acceptée et la confirmation attend son tour (jamais perdue).
    mail_budget = RateLimiter(settings.mail_limit_per_hour, window_seconds=3600)
    last_base = [settings.public_url]

    def schedule_mail(background: BackgroundTasks, event_id: int, request: Request, capped: bool = False) -> None:
        """Après la validation en base : l'e-mail part en tâche de fond, la réponse n'attend pas.
        `capped` : confirmation d'une commande, soumise au plafond global."""
        base_url = last_base[0] = settings.public_url or str(request.base_url)
        background.add_task(notify, session_factory, app.state.mailer, event_id, base_url,
                            mail_budget if capped else None)

    def release_mail() -> int:
        """Confirmations en attente : envoyées dès que le plafond le permet, sans intervention du gérant."""
        return release_held(session_factory, app.state.mailer, last_base[0], mail_budget)

    app.state.release_mail = release_mail
    app.state.mail_release_seconds = 60.0
    stop_release = threading.Event()

    def release_loop() -> None:
        while not stop_release.wait(app.state.mail_release_seconds):
            try:
                app.state.release_mail()
            except Exception:                # base indisponible un instant : on réessaie au tour suivant
                log.exception("e-mails en attente : envoi impossible pour l'instant")

    app.router.on_startup.append(lambda: threading.Thread(target=release_loop, name="e-mails-en-attente",
                                                          daemon=True).start())
    app.router.on_shutdown.append(stop_release.set)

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
    order_hour_limit = RateLimiter(settings.order_limit_per_hour, window_seconds=3600, trust_proxy=settings.trust_proxy)
    upload_limit = RateLimiter(settings.upload_limit_per_minute, trust_proxy=settings.trust_proxy)
    track_limit = RateLimiter(settings.track_limit_per_minute, trust_proxy=settings.trust_proxy)
    # Confirmations vers une même boîte, quelle que soit l'adresse IP du client : pas d'inondation.
    email_limit = RateLimiter(settings.order_email_limit_per_hour, window_seconds=3600)
    write_guards = [Depends(same_origin), Depends(json_only)]

    api = APIRouter(prefix="/api")

    @api.get("/config", response_model=ConfigOut, dependencies=[Depends(read_limit)])
    def get_config(catalog: Catalog = Depends(get_catalog)):
        shop, texts = catalog.shop, catalog.content
        return ConfigOut(
            site=SiteOut(about=texts["about"], contact_email=texts["contact_email"], contact_phone=texts["contact_phone"],
                         contact_address=texts["contact_address"], seller_name=shop.seller_name,
                         pages={slug: bool(texts[key].strip()) for slug, (key, _, _) in PAGES.items()}),
            gallery=[PhotoOut(id=p.id, url=f"medias/{p.file_key}", alt=p.alt, caption=p.caption, material=p.material)
                     for p in catalog.gallery],
            sale=SaleOut(lead_days=shop.lead_days, pickup=shop.pickup_enabled, shipping=shop.shipping_enabled,
                         free_shipping_over_cents=shop.free_shipping_over_cents, vat_mode=shop.vat_mode,
                         vat_rate=shop.vat_rate, payment_enabled=app.state.payments is not None),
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
        estimate = estimate_print(catalog, body.geometry, body.options, body.qty)
        shop = catalog.shop
        return {**asdict(estimate), "lead_days": lead_days(shop.lead_days, shop.lead_hours_per_day, estimate.seconds * body.qty)}

    @api.get("/pages/{slug}", response_model=PageOut, dependencies=[Depends(read_limit)])
    def legal_page(slug: str, catalog: Catalog = Depends(get_catalog)):
        """Page légale rédigée par le gérant ; sinon le gabarit, marqué « à compléter » (jamais de texte inventé)."""
        if slug not in PAGES:
            raise HTTPException(404, "Introuvable")
        key, title, sections = PAGES[slug]
        content = catalog.content[key].strip()
        return PageOut(slug=slug, title=title, content=content, complete=bool(content),
                       sections=[] if content else list(sections))

    @api.post("/orders/quote", response_model=OrderQuote, dependencies=[Depends(read_limit), *write_guards])
    def quote(body: OrderRequest, catalog: Catalog = Depends(get_catalog)):
        return quote_order(catalog, body)

    @api.post("/orders", response_model=OrderCreated, status_code=201, dependencies=[Depends(order_limit), Depends(order_hour_limit), *write_guards])
    def place_order(body: OrderCreateRequest, request: Request, background: BackgroundTasks,
                    session: Session = Depends(get_session), catalog: Catalog = Depends(get_catalog)):
        purge_unpaid(time.time())
        order, quoted = create_order(session, catalog, body)
        # Limite par boîte : seulement si des e-mails partent (sinon, rien à inonder).
        if app.state.mailer.enabled and not email_limit.allow(mailbox(order.customer_email)):
            raise HTTPException(429, "Trop de commandes pour cette adresse e-mail en une heure : réessayez plus tard "
                                     "ou écrivez à l'atelier.", headers={"Retry-After": "3600"})
        # « À envoyer » en base dans la même transaction que la commande : un arrêt juste après la réponse
        # ne perd pas la confirmation (le relevé régulier la reprend).
        if app.state.mailer.enabled:
            order.events[0].email_status = "pending"
        token = open_uploads(order, time.time())
        created = OrderCreated(id=order.id, status=order.status, upload_token=token, tracking_token=order.tracking_token,
                               **quoted.model_dump())
        # Validation AVANT de répondre : si l'enregistrement échoue, le client reçoit une
        # erreur et rien n'est conservé. Une commande et ses lignes sont écrites ensemble ou pas du tout.
        session.commit()
        schedule_mail(background, order.events[0].id, request, capped=True)     # confirmation au client
        return created

    @api.get("/track/{token}", response_model=TrackingOut, dependencies=[Depends(track_limit)])
    def track(token: TrackingToken, session: Session = Depends(get_session)):
        """Page de suivi : on y accède par le jeton aléatoire de la commande, jamais par son numéro."""
        order = session.scalars(select(Order).where(Order.tracking_token == token)
                                .options(selectinload(Order.lines), selectinload(Order.events))).first()
        if order is None:
            raise HTTPException(404, "Introuvable")
        hold = payment_hold(order, app.state.slicing.enabled)
        return TrackingOut(
            number=order.id[:8].upper(), status=order.status, label=STATUSES[order.status], created_at=order.created_at,
            lines=[OrderLineOut.model_validate(line) for line in sorted(order.lines, key=lambda line: line.id)],
            total_cents=order.total_cents, currency=order.currency, tracking_number=order.tracking_number,
            history=[TrackingEvent(status=e.status, label=STATUSES[e.status], at=e.at) for e in order.events],
            delivery_mode=order.delivery_mode, shipping_cents=order.shipping_cents, vat_cents=order.vat_cents,
            invoice=order.invoice_number is not None,
            can_pay=app.state.payments is not None and order.status == "pending_payment" and not hold,
            pay_note=hold if app.state.payments is not None and order.status == "pending_payment" else "",
        )

    def by_token(session: Session, token: str) -> Order:
        order = session.scalars(select(Order).where(Order.tracking_token == token)).first()
        if order is None:
            raise HTTPException(404, "Introuvable")
        return order

    @api.get("/invoice/{token}", response_model=InvoiceOut, dependencies=[Depends(track_limit)])
    def invoice(token: TrackingToken, session: Session = Depends(get_session)):
        """Facture d'une commande payée, par le jeton de suivi (client) ou depuis l'administration."""
        order = by_token(session, token)
        if order.invoice_number is None:
            raise HTTPException(404, "Facture pas encore émise : elle l'est au paiement.")
        seller = order.invoice_seller or {}
        address = "\n".join(part for part in (order.ship_address, f"{order.ship_postcode} {order.ship_city}".strip(),
                                               order.ship_country) if part)
        ttc = order.total_cents
        return InvoiceOut(
            number=invoice_label(order.invoice_number, order.invoice_date.year), date=order.invoice_date,
            order=order.id[:8].upper(), seller=Party(**seller),
            customer=Party(name=order.ship_name or order.customer_name or "Client", address=address),
            lines=[OrderLineOut.model_validate(line) for line in sorted(order.lines, key=lambda line: line.id)],
            delivery_mode=order.delivery_mode, shipping_cents=order.shipping_cents,
            vat=VatOut(mode=order.vat_mode, rate=order.vat_rate, ht_cents=ttc - order.vat_cents, vat_cents=order.vat_cents,
                       ttc_cents=ttc, mention="" if order.vat_mode == "rate" else "TVA non applicable, art. 293 B du CGI"),
            total_cents=ttc, currency=order.currency,
        )

    # ── Paiement en ligne ──
    def base_url(request: Request) -> str:
        return (settings.public_url or str(request.base_url)).rstrip("/")

    @api.post("/orders/{order_id}/pay", response_model=PayOut, dependencies=[Depends(order_limit), *write_guards])
    def pay(order_id: OrderId, body: PayIn, request: Request, session: Session = Depends(get_session)):
        """Crée la page de paiement chez le prestataire, au montant enregistré par le serveur."""
        order = session.get(Order, order_id)
        if order is None or not hmac.compare_digest(order.tracking_token, body.token):
            raise HTTPException(404, "Introuvable")
        return start_payment(session, order, request)

    @api.post("/track/{token}/pay", response_model=PayOut, dependencies=[Depends(order_limit), *write_guards])
    def pay_from_tracking(token: TrackingToken, request: Request, session: Session = Depends(get_session)):
        """Même chose depuis la page de suivi, qui ne connaît que le jeton."""
        return start_payment(session, by_token(session, token), request)

    def start_payment(session: Session, order: Order, request: Request) -> PayOut:
        provider = app.state.payments
        if provider is None:
            raise HTTPException(409, "Paiement en ligne non disponible : l'atelier vous contactera pour le règlement.")
        if order.status != "pending_payment":
            raise HTTPException(409, "Cette commande n'attend plus de paiement.")
        hold = payment_hold(order, app.state.slicing.enabled)
        if hold:
            raise HTTPException(409, hold)
        follow = f"{base_url(request)}/suivi/{order.tracking_token}"
        try:
            checkout = provider.create_checkout(
                order_id=order.id, amount_cents=order.total_cents, currency=order.currency,
                description=f"Commande {order.id[:8].upper()}", email=order.customer_email,
                success_url=f"{follow}?paiement=ok", cancel_url=f"{follow}?paiement=annule")
        except PaymentError as error:
            log.exception("paiement : création de la session impossible")
            raise HTTPException(502, "Paiement momentanément indisponible. Réessayez dans un instant.") from error
        order.payment_ref, order.payment_open_since = checkout.reference, int(time.time())
        try:
            session.commit()
        except StaleDataError:          # effacée par la purge pendant la création de la session
            session.rollback()
            raise HTTPException(409, "Cette commande n'existe plus : passez une nouvelle commande.") from None
        return PayOut(url=checkout.url)

    def settle(event: PaymentEvent, background: BackgroundTasks, request: Request) -> None:
        """Applique une notification de paiement vérifiée. Rejouée, elle ne change rien."""
        with session_factory() as session:
            order = session.get(Order, event.order_id)
            if not event.paid:
                log.warning("paiement : notification sans paiement (%s)", event.reference)
                return
            if order is None:
                log.error("paiement : %s c reçus (référence %s) pour la commande %s, introuvable : à rembourser",
                          event.amount_cents, event.reference, event.order_id[:8])
                return
            if event.amount_cents != order.total_cents:
                log.error("paiement : montant reçu %s ≠ montant dû %s pour %s : commande laissée en attente",
                          event.amount_cents, order.total_cents, order.id[:8])
                return
            try:
                notice = advance(session, order, "paid")
            except TransitionError:
                # Notification rejouée d'un paiement en ligne déjà appliqué (sa référence est gardée dans
                # payment_online_ref) : rien à faire. Commande payée avant la mise à niveau : « à vérifier »
                # (ci-dessous). Sinon (commande annulée, payée par une autre session, ou marquée « payée » à la
                # main par le gérant), c'est un deuxième encaissement : argent rattaché à rien, le gérant doit le voir.
                if (not order.payment_online_ref and order.payment_ref == event.reference
                        and order.payment_open_since == 0):
                    # Commande payée avant la mise à niveau (payment_online_ref n'existait pas, et la date
                    # d'ouverture n'est posée qu'aux commandes en attente) : payée à la main, ou rejeu d'un
                    # paiement en ligne déjà appliqué. Impossible de trancher : le gérant vérifie.
                    log.error("paiement : %s c reçus (référence %s) pour la commande %s, « %s » : à vérifier "
                              "(rejeu ou deuxième encaissement)", event.amount_cents, event.reference,
                              order.id[:8], STATUSES[order.status])
                elif order.payment_online_ref != event.reference:
                    log.error("paiement : %s c reçus (référence %s) pour la commande %s, « %s » : à rembourser",
                              event.amount_cents, event.reference, order.id[:8], STATUSES[order.status])
                return
            order.payment_ref, order.payment_open_since, order.payment_online_ref = event.reference, 0, event.reference
            session.commit()
            schedule_mail(background, notice.id, request)
            log.info("paiement : commande %s payée", order.id[:8])

    @api.post("/payments/webhook", dependencies=[Depends(read_limit)])
    async def payment_webhook(request: Request, background: BackgroundTasks):
        provider = app.state.payments
        if provider is None:
            raise HTTPException(404, "Introuvable")
        payload = await request.body()
        try:
            event = provider.parse_webhook(payload, request.headers)
        except PaymentError as error:
            log.warning("paiement : notification refusée (%s)", error)
            raise HTTPException(400, "Notification refusée.") from error
        if event is not None:
            settle(event, background, request)
        return {"received": True}

    @api.get("/payments/simulation/{reference}", include_in_schema=False)
    def simulated_payment(reference: Annotated[str, Path(pattern=r"^sim_[0-9a-f]{24}$")], request: Request,
                          background: BackgroundTasks):
        """Page de paiement factice (PAYMENT_PROVIDER=simulation uniquement) : paie et revient au site,
        en passant par le même contrôle de signature qu'une vraie notification."""
        provider = app.state.payments
        if not isinstance(provider, SimulatedProvider) or reference not in provider.sessions:
            raise HTTPException(404, "Introuvable")
        payload, headers = provider.signed_completion(reference)
        settle(provider.parse_webhook(payload, headers), background, request)
        return RedirectResponse(provider.sessions[reference][2], status_code=303)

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
        # Aucune connexion à la base n'est tenue pendant la réception du fichier, et la base n'est jamais
        # interrogée sur la boucle : avant, chaque envoi gardait sa session ouverte pendant toute la
        # réception ; au-delà de la taille du réservoir de connexions, l'envoi suivant attendait une
        # connexion en bloquant la boucle, donc tout le site, et finissait en 500.
        now = time.time()
        # Un envoi à la fois par commande : le reste du quota est lu après l'enregistrement du précédent.
        async with app.state.upload_locks.hold(order_id):
            try:
                left = await run_in_threadpool(upload_room, order_id, index, x_upload_token, now)
                try:
                    key, size = await files.save(request.stream(), ext, limit=max(left, 0))
                except TooLarge:
                    raise HTTPException(413, "Fichier trop volumineux.") from None
                except BadContent as error:      # rien n'est gardé : le client peut renvoyer le bon fichier
                    raise HTTPException(422, error.reason) from None
                except DiskFull:
                    log.error("envoi refusé : moins de %s Mo libres sur le disque des fichiers", settings.min_free_disk_mb)
                    raise HTTPException(507, "Envoi momentanément impossible : l'atelier vous demandera le fichier.") from None
                try:
                    line_id = await run_in_threadpool(record_upload, order_id, index, x_upload_token, now,
                                                      key, clean_name(name), size)
                except BaseException:
                    files.delete(key)      # pas de fichier orphelin si l'enregistrement échoue
                    raise
            except (PoolTimeout, OperationalError):
                # Base saturée ou verrouillée un instant : refus propre, le client renvoie le fichier.
                log.warning("envoi refusé : base momentanément indisponible (commande %s)", order_id[:8])
                raise HTTPException(503, "Atelier très sollicité : réessayez l'envoi dans un instant.",
                                    headers={"Retry-After": "5"}) from None
        log.info("fichier reçu pour la commande %s (%d octets)", order_id[:8], size)
        app.state.slicing.submit(line_id)          # tranché en tâche de fond : la réponse n'attend pas

    def waiting_line(session: Session, order_id: str, index: int, token: str, now: float):
        """La ligne qui attend ce fichier, et le reste du quota de la commande ; sinon l'erreur à renvoyer."""
        order = session.get(Order, order_id)
        # Commande inconnue, jeton faux ou périmé : même réponse, rien à apprendre.
        if not upload_allowed(order, token, now):
            raise HTTPException(403, "Envoi non autorisé.")
        lines = sorted(order.lines, key=lambda line: line.id)
        if index >= len(lines):
            raise HTTPException(404, "Introuvable")
        line = lines[index]
        if line.type != "print" or line.file_key:
            raise HTTPException(409, "Cette ligne n'attend pas de fichier.")
        # Quota par commande : une seule commande ne peut pas remplir le disque à coups de lignes.
        return order, line, order_upload_max - sum(other.file_size for other in lines)

    def upload_room(order_id: str, index: int, token: str, now: float) -> int:
        """Avant la réception (session courte, hors boucle) : envoi permis ? Reste du quota."""
        with session_factory() as session:
            return waiting_line(session, order_id, index, token, now)[2]

    def record_upload(order_id: str, index: int, token: str, now: float, key: str, name: str, size: int) -> int:
        """Après la réception (session courte, hors boucle) : la ligne est relue, puis le fichier enregistré.
        Toute erreur annule la transaction (fermeture de la session sans validation)."""
        with session_factory() as session:
            order, line, _ = waiting_line(session, order_id, index, token, now)
            line.file_key, line.file_name, line.file_size = key, name, size
            if app.state.slicing.enabled:
                line.slice_status = "pending"
            close_uploads_if_complete(order)
            line_id = line.id
            session.commit()
            return line_id

    # Avant la route « attrape-tout » ci-dessous, sinon /api/admin/* répondrait toujours 404.
    api.include_router(build_admin_router(
        settings, get_session, catalog_cache, write_guards, files, schedule_mail, lambda: app.state.mailer.enabled,
        lambda: app.state.payments.name if app.state.payments else "", lambda: app.state.slicing.enabled))

    @api.api_route("/{rest:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    def api_not_found(rest: str):
        raise StarletteHTTPException(404, "Introuvable")

    app.include_router(api)

    # ── Référencement et médias (hors /api : mis en cache) ──
    def public_base(request: Request) -> str:
        return (settings.public_url or str(request.base_url)).rstrip("/")

    @app.get("/robots.txt", include_in_schema=False)
    def robots_txt(request: Request):
        return PlainTextResponse(robots(public_base(request)))

    @app.get("/sitemap.xml", include_in_schema=False)
    def sitemap_xml(request: Request):
        return Response(sitemap(public_base(request)), media_type="application/xml")

    @app.get("/medias/{key}", include_in_schema=False)
    def media(key: Annotated[str, Path(pattern=r"^[0-9a-f]{32}\.(jpg|png|webp)$")]):
        """Photos des réalisations. Seules les images, jamais les fichiers des clients (autres extensions)."""
        path = files.path(key)
        if path is None:
            raise StarletteHTTPException(404, "Introuvable")
        return FileResponse(path, media_type={"jpg": "image/jpeg", "png": "image/png", "webp": "image/webp"}[key.rsplit(".", 1)[1]])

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
    app.add_middleware(BodyLimitMiddleware, max_bytes=64 * 1024,
                       large=((UPLOAD_PATH, upload_max + 64 * 1024), (GALLERY_PATH, MAX_IMAGE_BYTES + 64 * 1024)))
    # Compression gzip des réponses de plus de 1 Ko : scripts, lecteur STEP (7 Mo) et catalogue
    # voyagent 3 à 4 fois plus légers. Les réponses ne mêlent jamais secret et saisie du visiteur.
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
    app.add_middleware(SecurityHeadersMiddleware, trust_proxy=settings.trust_proxy, catalog_max_age=int(settings.catalog_ttl_seconds))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))
    return app


def __getattr__(name: str):
    # `app.main:app` (cible donnée à uvicorn) construit l'application à la demande ; les tests appellent create_app().
    if name == "app":
        return create_app()
    raise AttributeError(name)
