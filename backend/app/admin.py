"""API d'administration : tarifs, machine, catalogue et consultation des commandes.

Toutes les routes exigent une session administrateur, sauf la connexion. Les écritures sont
validées par des schémas stricts, exécutées dans une transaction, puis le catalogue en
mémoire est vidé pour que le site reflète la modification immédiatement.
"""
import logging
import re
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic.alias_generators import to_camel
from pydantic import Field, StrictBool, StrictInt, StrictStr, field_validator, model_validator
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload

from .account import AccountError, Credentials, change_credentials, check_login, current_credentials
from .admin_auth import COOKIE, MIN_PASSWORD_LENGTH, AdminSessions
from .catalog import CatalogCache
from .checklist import checklist
from .files import FileStore
from .slicing import orphan_gcode
from .models import (Color, GalleryPhoto, Material, Order, OrderLine, PricingRules, PrinterSettings, Product, Quality,
                     ShopSettings, SiteContent)
from .schemas import MAX_BED, MAX_QTY, OrderLineOut, Ref, _In, _Out
from .security import RateLimiter, client_address, same_origin
from .settings import Settings
from .tracking import STATUSES, TRANSITIONS, TransitionError, advance
from .vitrine import CONTENT_KEYS, IMAGE_TYPES, MAX_IMAGE_BYTES, image_type

log = logging.getLogger("atelier3d.admin")

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_MULTILINE_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")   # tout sauf le retour à la ligne
MAX_CENTS = 10_000_00      # 10 000 € : garde-fou contre une faute de frappe
ICONS = ("phone", "pot", "cable", "hook", "box", "bits", "lamp", "key", "")


def _text(max_length: int, min_length: int = 1):
    return Annotated[StrictStr, Field(min_length=min_length, max_length=max_length)]


class _Clean(_In):
    @field_validator("*", mode="after")
    @classmethod
    def strip_control_characters(cls, value):
        return _CONTROL.sub("", value).strip() if isinstance(value, str) else value


Cents = Annotated[StrictInt, Field(ge=0, le=MAX_CENTS)]
Position = Annotated[StrictInt, Field(ge=0, le=10_000)]


# ── Entrées ────────────────────────────────────────────────────────────────
Username = Annotated[StrictStr, Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._@-]+$")]


class LoginIn(_In):
    username: Annotated[StrictStr, Field(min_length=1, max_length=64)]
    password: Annotated[StrictStr, Field(min_length=1, max_length=1024)]


class AccountIn(_In):
    current_password: Annotated[StrictStr, Field(min_length=1, max_length=1024)]
    username: Username
    new_password: Annotated[StrictStr, Field(min_length=MIN_PASSWORD_LENGTH, max_length=1024)] | None = None


class AccountOut(_Out):
    authenticated: bool = True
    username: str
    provisional: bool      # identifiants de départ encore en place : à remplacer


class DiscountTier(_In):
    min_qty: Annotated[StrictInt, Field(ge=2, le=MAX_QTY)]
    rate: float = Field(gt=0, le=0.9, allow_inf_nan=False)


class PricingIn(_In):
    machine_hourly_cents: Cents
    setup_fee_cents: Cents
    support_removal_fee_cents: Cents
    min_unit_cents: Cents
    waste_factor: float = Field(ge=1, le=2, allow_inf_nan=False)
    discounts: list[DiscountTier] = Field(max_length=10)

    @model_validator(mode="after")
    def tiers_are_distinct(self):
        quantities = [tier.min_qty for tier in self.discounts]
        if len(set(quantities)) != len(quantities):
            raise ValueError("deux remises portent sur la même quantité")
        return self


def _bounded(low: float, high: float):
    return Field(ge=low, le=high, allow_inf_nan=False)


class PrinterIn(_In):
    """Réglages de la machine. Bornes larges, mais qui écartent une faute de frappe évidente."""
    bed_x: float = _bounded(50, MAX_BED)            # mm
    bed_y: float = _bounded(50, MAX_BED)
    bed_z: float = _bounded(50, MAX_BED)
    line_width: float = _bounded(0.1, 2)            # mm
    walls: Annotated[StrictInt, Field(ge=1, le=20)]
    avg_speed: float = _bounded(5, 1000)            # mm/s
    layer_overhead: float = _bounded(0, 120)        # s par couche
    warmup: float = _bounded(0, 7200)               # s
    support_density: float = _bounded(0.01, 1)
    time_factor: float = _bounded(0.5, 3)           # calage sur les impressions réelles
    price_tolerance: float = _bounded(0, 100)       # % d'écart estimé / ferme avant « prix à confirmer »


class MaterialIn(_Clean):
    name: _text(80)
    density: float = Field(ge=0.1, le=25, allow_inf_nan=False)        # g/cm³
    price_per_kg_cents: Cents
    speed_factor: float = Field(ge=0.1, le=3, allow_inf_nan=False)
    note: _text(200, 0) = ""
    position: Position | None = None
    uses: _text(200, 0) = ""          # fiche conseil, affichée au client près du choix de la matière
    strength: _text(200, 0) = ""
    heat: _text(200, 0) = ""
    look: _text(200, 0) = ""


class QualityIn(_Clean):
    label: _text(80)
    layer: float = Field(ge=0.04, le=1, allow_inf_nan=False)          # mm
    position: Position | None = None


class ColorIn(_Clean):
    name: _text(80)
    hex: Annotated[StrictStr, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
    position: Position | None = None


class ProductIn(_Clean):
    name: _text(120)
    category: _text(60)
    price_cents: Cents
    icon: Literal[ICONS] = ""
    description: _text(300, 0) = ""
    active: StrictBool = True
    position: Position | None = None
    weight_grams: Annotated[StrictInt, Field(ge=0, le=100_000)] = 100    # pour les frais d'envoi


# ── Sorties ────────────────────────────────────────────────────────────────
class DiscountOut(_Out):
    min_qty: int
    rate: float


class PricingOut(_Out):
    machine_hourly_cents: int
    setup_fee_cents: int
    support_removal_fee_cents: int
    min_unit_cents: int
    waste_factor: float
    discounts: list[DiscountOut]


class PrinterOut(_Out):
    bed_x: float
    bed_y: float
    bed_z: float
    line_width: float
    walls: int
    avg_speed: float
    layer_overhead: float
    warmup: float
    support_density: float
    time_factor: float
    price_tolerance: float


class AdminMaterial(_Out):
    id: str
    name: str
    density: float
    price_per_kg_cents: int
    speed_factor: float
    note: str
    position: int
    uses: str
    strength: str
    heat: str
    look: str


class AdminQuality(_Out):
    id: str
    label: str
    layer: float
    position: int


class AdminColor(_Out):
    id: str
    name: str
    hex: str
    position: int


class AdminProduct(_Out):
    id: str
    name: str
    category: str
    price_cents: int
    icon: str
    description: str
    active: bool
    position: int
    weight_grams: int


class ShippingTier(_In):
    max_grams: Annotated[StrictInt, Field(ge=1, le=1_000_000)]
    price_cents: Cents


class ShopIn(_In):
    """Règles de vente. Le compteur de factures n'est pas modifiable : la suite doit rester continue."""

    @field_validator("seller_name", "seller_address", "seller_siret", "seller_vat_number", mode="before")
    @classmethod
    def strip_controls_keep_lines(cls, value):
        # Comme _Clean, mais l'adresse garde ses retours à la ligne (elle s'imprime sur la facture).
        return _MULTILINE_CONTROL.sub("", value).strip() if isinstance(value, str) else value

    pickup_enabled: StrictBool
    shipping_enabled: StrictBool
    shipping_flat_cents: Cents
    shipping_tiers: list[ShippingTier] = Field(max_length=10)
    free_shipping_over_cents: Cents
    vat_mode: Literal["franchise", "rate"]
    vat_rate: float = Field(ge=0, le=30, allow_inf_nan=False)
    seller_name: _text(120, 0)
    seller_address: _text(300, 0)
    seller_siret: Annotated[StrictStr, Field(pattern=r"^(\d{14})?$")]
    seller_vat_number: Annotated[StrictStr, Field(pattern=r"^([A-Z]{2}[A-Z0-9]{2,13})?$")]
    lead_days: Annotated[StrictInt, Field(ge=0, le=60)]
    lead_hours_per_day: Annotated[StrictInt, Field(ge=0, le=24)]

    @model_validator(mode="after")
    def coherent(self):
        if not (self.pickup_enabled or self.shipping_enabled):
            raise ValueError("au moins un mode de livraison doit rester proposé")
        if self.vat_mode == "rate" and self.vat_rate <= 0:
            raise ValueError("taux de TVA requis")
        weights = [tier.max_grams for tier in self.shipping_tiers]
        if len(set(weights)) != len(weights):
            raise ValueError("deux tranches portent sur le même poids")
        return self


class ShopOut(_Out):
    pickup_enabled: bool
    shipping_enabled: bool
    shipping_flat_cents: int
    shipping_tiers: list[list[int]]
    free_shipping_over_cents: int
    vat_mode: str
    vat_rate: float
    seller_name: str
    seller_address: str
    seller_siret: str
    seller_vat_number: str
    lead_days: int
    lead_hours_per_day: int
    invoice_next: int
    payment_enabled: bool = False
    payment_provider: str = ""


class ContentIn(_In):
    """Textes de l'atelier. Retours à la ligne gardés (paragraphes) ; aucun HTML interprété à l'affichage."""
    about: _text(2000, 0)
    contact_email: Annotated[StrictStr, Field(max_length=254, pattern=r"^([^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;.]{2,})?$")]
    contact_phone: Annotated[StrictStr, Field(max_length=40, pattern=r"^[0-9 +().-]*$")]
    contact_address: _text(300, 0)
    legal_mentions: _text(20000, 0)
    cgv: _text(20000, 0)
    privacy: _text(20000, 0)

    @field_validator("*", mode="before")
    @classmethod
    def strip_controls_keep_lines(cls, value):
        return _MULTILINE_CONTROL.sub("", value).strip() if isinstance(value, str) else value


class PhotoIn(_Clean):
    alt: _text(200, 3)                # texte alternatif obligatoire (accessibilité)
    caption: _text(200, 0) = ""
    material: _text(80, 0) = ""
    position: Position | None = None


class AdminPhoto(_Out):
    id: int
    url: str
    alt: str
    caption: str
    material: str
    position: int


class CheckOut(_Out):
    id: str
    label: str
    ok: bool
    detail: str


class AdminState(_Out):
    pricing: PricingOut
    printer: PrinterOut
    shop: ShopOut
    content: dict[str, str]
    gallery: list[AdminPhoto]
    materials: list[AdminMaterial]
    qualities: list[AdminQuality]
    colors: list[AdminColor]
    products: list[AdminProduct]
    icons: list[str]


class AdminOrderLine(OrderLineOut):
    id: int
    file_name: str
    file_size: int
    has_file: bool      # faux pour une ligne « impression » : fichier à demander au client
    slice_status: str
    slice_message: str
    firm_unit_cents: int | None
    firm_total_cents: int | None
    slice_seconds: float | None
    slice_grams: float | None
    engine_version: str
    has_gcode: bool


class AdminEvent(_Out):
    status: str
    at: datetime
    email_status: str


class StatusIn(_Clean):
    status: Literal[tuple(STATUSES)]
    tracking_number: _text(100, 0) = ""      # facultatif, à l'expédition


class NoteIn(_Clean):
    note: _text(1000, 0)


class AdminOrder(_Out):
    id: str
    status: str
    note: str
    tracking_number: str
    tracking_token: str
    events: list[AdminEvent]
    next: list[str] = []             # états où le gérant peut faire passer la commande
    delivery_mode: str
    shipping_cents: int
    ship_name: str
    ship_address: str
    ship_postcode: str
    ship_city: str
    ship_country: str
    vat_cents: int
    invoice_number: int | None
    payment_ref: str
    price_to_confirm: bool
    total_cents: int
    currency: str
    needs_review: bool
    customer_email: str
    customer_name: str
    created_at: datetime
    lines: list[AdminOrderLine]


class StatusLabel(_Out):
    code: str
    label: str


class AdminOrders(_Out):
    total: int
    orders: list[AdminOrder]
    mail_enabled: bool
    slicer_enabled: bool
    statuses: list[StatusLabel]


def _pricing_out(rules: PricingRules) -> PricingOut:
    return PricingOut(
        machine_hourly_cents=rules.machine_hourly_cents, setup_fee_cents=rules.setup_fee_cents,
        support_removal_fee_cents=rules.support_removal_fee_cents, min_unit_cents=rules.min_unit_cents,
        waste_factor=rules.waste_factor,
        discounts=[DiscountOut(min_qty=q, rate=r) for q, r in rules.discounts],
    )


# (segment d'URL, modèle, schéma d'entrée, schéma de sortie, indispensable au site ?)
RESOURCES = (
    ("materials", Material, MaterialIn, AdminMaterial, True),
    ("qualities", Quality, QualityIn, AdminQuality, True),
    ("colors", Color, ColorIn, AdminColor, True),
    ("products", Product, ProductIn, AdminProduct, False),
)


def build_admin_router(settings: Settings, get_session: Callable, catalog_cache: CatalogCache,
                       write_guards: Sequence, files: FileStore, schedule_mail: Callable,
                       mail_enabled: Callable[[], bool], payment_provider: Callable[[], str],
                       slicer_enabled: Callable[[], bool]) -> APIRouter:
    login_limit = RateLimiter(settings.admin_login_limit_per_minute, trust_proxy=settings.trust_proxy)
    sessions = AdminSessions()           # clé tirée au hasard : un redémarrage ferme les sessions

    def credentials(session: Session = Depends(get_session)) -> Credentials:
        # Lus à chaque requête d'administration : un changement de compte vaut immédiatement.
        found = current_credentials(session, settings)
        # Sans mot de passe configuré, l'administration n'existe pas : même réponse qu'une URL inconnue.
        if not found.enabled:
            raise HTTPException(404, "Introuvable")
        return found

    def require_admin(request: Request, account: Credentials = Depends(credentials)) -> Credentials:
        if not sessions.is_valid(request.cookies.get(COOKIE), account.password_hash):
            raise HTTPException(401, "Connexion requise.")
        return account

    def is_https(request: Request) -> bool:
        forwarded = settings.trust_proxy and request.headers.get("x-forwarded-proto") == "https"
        return forwarded or request.url.scheme == "https"

    def saved(session: Session, action: str, target: str) -> None:
        session.commit()
        catalog_cache.invalidate()
        log.info("administration : %s %s", action, target)

    router = APIRouter(prefix="/admin", dependencies=[Depends(credentials)])
    guarded = [Depends(require_admin)]
    writes = [Depends(require_admin), *write_guards]
    # Une suppression n'a pas de corps JSON : session + contrôle de l'origine suffisent.
    deletes = [Depends(require_admin), Depends(same_origin)]

    def secure_cookie(request: Request) -> bool:
        return is_https(request) or settings.public_https

    def open_session(request: Request, response: Response, password_hash: str) -> None:
        lifetime = int(settings.admin_session_hours * 3600)
        response.set_cookie(COOKIE, sessions.issue(password_hash, lifetime), max_age=lifetime, path="/api/admin",
                            httponly=True, samesite="strict",
                            secure=secure_cookie(request))

    # ── Session ──
    @router.post("/login", status_code=204, dependencies=[Depends(login_limit), *write_guards])
    def login(body: LoginIn, request: Request, response: Response, account: Credentials = Depends(credentials)):
        if not check_login(account, body.username, body.password):
            peer = request.client.host if request.client else "inconnu"
            client = client_address(request, settings.trust_proxy)      # celle que retient le limiteur
            log.warning("administration : échec de connexion depuis %s", client if client == peer
                        else f"{client} (par le proxy {peer})")
            raise HTTPException(401, "Identifiant ou mot de passe incorrect.")    # sans dire lequel
        open_session(request, response, account.password_hash)
        log.info("administration : connexion")

    @router.post("/logout", status_code=204, dependencies=[Depends(same_origin)])
    def logout(request: Request, response: Response, account: Credentials = Depends(credentials)):
        sessions.revoke(request.cookies.get(COOKIE), account.password_hash)     # un jeton volé ne sert plus
        response.delete_cookie(COOKIE, path="/api/admin", httponly=True, samesite="strict", secure=secure_cookie(request))

    @router.get("/session", response_model=AccountOut)
    def session_status(account: Credentials = Depends(require_admin)):
        return AccountOut(username=account.username, provisional=account.provisional)

    # ── Compte ──
    @router.put("/account", response_model=AccountOut, dependencies=[Depends(login_limit), *writes])
    def update_account(body: AccountIn, request: Request, response: Response, session: Session = Depends(get_session)):
        try:
            updated = change_credentials(session, settings, current_password=body.current_password,
                                         username=body.username, new_password=body.new_password)
        except AccountError as error:
            raise HTTPException(error.status, error.message) from error
        session.commit()
        # Le changement de mot de passe invalide toutes les sessions : on rouvre celle de l'auteur.
        open_session(request, response, updated.password_hash)
        log.info("administration : changement des identifiants")
        return AccountOut(username=updated.username, provisional=False)

    # ── Lecture ──
    @router.get("/state", response_model=AdminState, dependencies=guarded)
    def state(session: Session = Depends(get_session)):
        def ordered(model):
            return session.scalars(select(model).order_by(model.position, model.id)).all()

        return AdminState(pricing=_pricing_out(session.get(PricingRules, 1)), shop=shop_out(session.get(ShopSettings, 1)),
                          printer=PrinterOut.model_validate(session.get(PrinterSettings, 1)), materials=ordered(Material),
                          qualities=ordered(Quality), colors=ordered(Color), products=ordered(Product),
                          icons=[i for i in ICONS if i], content=content_of(session),
                          gallery=[photo_out(p) for p in session.scalars(select(GalleryPhoto).order_by(GalleryPhoto.position, GalleryPhoto.id))])

    def admin_order(order: Order) -> AdminOrder:
        return AdminOrder.model_validate(order).model_copy(update={"next": list(TRANSITIONS[order.status])})

    def find_order(session: Session, order_id: str) -> Order:
        order = session.get(Order, order_id)
        if order is None:
            raise HTTPException(404, "Introuvable")
        return order

    @router.get("/orders", response_model=AdminOrders, dependencies=guarded)
    def orders(status: Annotated[Literal[tuple(STATUSES)] | None, Query()] = None, session: Session = Depends(get_session)):
        # Jointure : une seule requête ramène les 100 dernières commandes, leurs lignes et leur historique.
        query = select(Order).options(joinedload(Order.lines), joinedload(Order.events))
        if status is not None:
            query = query.where(Order.status == status)
        recent = session.scalars(query.order_by(Order.created_at.desc()).limit(100)).unique().all()
        return AdminOrders(total=session.scalar(select(func.count()).select_from(Order)),
                           orders=[admin_order(order) for order in recent], mail_enabled=mail_enabled(),
                           slicer_enabled=slicer_enabled(),
                           statuses=[StatusLabel(code=c, label=label) for c, label in STATUSES.items()])

    @router.put("/orders/{order_id}/status", response_model=AdminOrder, dependencies=writes)
    def change_status(order_id: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")], body: StatusIn, request: Request,
                      background: BackgroundTasks, session: Session = Depends(get_session)):
        order = find_order(session, order_id)
        try:
            event = advance(session, order, body.status, body.tracking_number)
        except TransitionError as error:
            raise HTTPException(409, str(error)) from error
        session.flush()
        out = admin_order(order)
        session.commit()
        schedule_mail(background, event.id, request)        # après la validation : jamais l'inverse
        log.info("administration : commande %s passée à %s", order_id[:8], body.status)
        return out

    @router.put("/orders/{order_id}/note", response_model=AdminOrder, dependencies=writes)
    def change_note(order_id: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")], body: NoteIn,
                    session: Session = Depends(get_session)):
        order = find_order(session, order_id)
        order.note = body.note
        session.flush()
        out = admin_order(order)
        session.commit()
        return out

    @router.delete("/orders/{order_id}", status_code=204, dependencies=deletes)
    def delete_order(order_id: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")], session: Session = Depends(get_session)):
        # Efface la commande, ses lignes, les coordonnées et les fichiers du client (droit à l'effacement).
        order = session.get(Order, order_id)
        if order is None:
            raise HTTPException(404, "Introuvable")
        # Verrou d'écriture pris par un UPDATE conditionnel, évalué au moment même (quel que soit le niveau
        # d'isolation) : une facture validée depuis la lecture fait échouer la suppression, et une facture
        # en cours d'émission attend la fin de celle-ci. Refus : rien n'est effacé (commande, facture, fichiers).
        claimed = session.execute(update(Order).where(Order.id == order_id, Order.invoice_number.is_(None))
                                  .values(note=Order.note).execution_options(synchronize_session=False))
        if claimed.rowcount != 1:
            raise HTTPException(409, "Commande facturée : elle ne peut pas être supprimée, la suite des numéros "
                                     "de facture doit rester sans trou. Vous pouvez l'annuler.")
        keys = [line.file_key for line in order.lines if line.file_key]
        gcodes = [line.gcode_key for line in order.lines if line.gcode_key]
        session.delete(order)
        session.flush()
        keys += orphan_gcode(session, gcodes)
        session.commit()
        for key in keys:           # après la validation : une suppression annulée garde ses fichiers
            files.delete(key)
        log.info("administration : suppression de la commande %s", order_id[:8])

    @router.get("/orders/{order_id}/files/{line_id}", dependencies=guarded)
    def download_file(order_id: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")],
                      line_id: Annotated[int, Field(ge=1)], session: Session = Depends(get_session)):
        # Téléchargement seulement (jamais affiché par le navigateur), et uniquement par l'administrateur.
        line = session.get(OrderLine, line_id)
        path = files.path(line.file_key) if line is not None and line.order_id == order_id else None
        if path is None:
            raise HTTPException(404, "Introuvable")
        return FileResponse(path, media_type="application/octet-stream", filename=line.file_name,
                            content_disposition_type="attachment")

    @router.get("/orders/{order_id}/gcode/{line_id}", dependencies=guarded)
    def download_gcode(order_id: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")],
                       line_id: Annotated[int, Field(ge=1)], session: Session = Depends(get_session)):
        """G-code produit par le tranchage : c'est celui que le gérant imprime."""
        line = session.get(OrderLine, line_id)
        path = files.path(line.gcode_key) if line is not None and line.order_id == order_id else None
        if path is None:
            raise HTTPException(404, "Introuvable")
        stem = line.file_name.rsplit(".", 1)[0] or "piece"
        return FileResponse(path, media_type="application/octet-stream", filename=f"{stem}.gcode",
                            content_disposition_type="attachment")

    # ── Tarifs ──
    @router.put("/pricing", response_model=PricingOut, dependencies=writes)
    def update_pricing(body: PricingIn, session: Session = Depends(get_session)):
        rules = session.get(PricingRules, 1)
        for name in ("machine_hourly_cents", "setup_fee_cents", "support_removal_fee_cents", "min_unit_cents", "waste_factor"):
            setattr(rules, name, getattr(body, name))
        rules.discounts = sorted([tier.min_qty, tier.rate] for tier in body.discounts)
        out = _pricing_out(rules)
        saved(session, "modification", "des tarifs")
        return out

    def shop_out(shop: ShopSettings) -> ShopOut:
        provider = payment_provider()
        return ShopOut.model_validate(shop).model_copy(update={"payment_enabled": bool(provider), "payment_provider": provider})

    # ── Mise en ligne : liste de contrôle calculée ──
    @router.get("/checklist", response_model=list[CheckOut])
    def get_checklist(request: Request, account: Credentials = Depends(require_admin), session: Session = Depends(get_session)):
        https = secure_cookie(request)
        proxy_missing = settings.public_https and not settings.trust_proxy
        return [CheckOut(**vars(c)) for c in checklist(session, provisional=account.provisional, https=https,
                                                        proxy_missing=proxy_missing,
                                                        mail=mail_enabled(), payment=payment_provider(),
                                                        slicing=slicer_enabled())]

    # ── Vitrine : textes de l'atelier, réalisations ──
    def content_of(session: Session) -> dict[str, str]:
        texts = {row.key: row.value for row in session.scalars(select(SiteContent))}
        return {to_camel(key): texts.get(key, "") for key in CONTENT_KEYS}      # mêmes noms que le reste de l'API

    def photo_out(photo: GalleryPhoto) -> AdminPhoto:
        return AdminPhoto(id=photo.id, url=f"medias/{photo.file_key}", alt=photo.alt, caption=photo.caption,
                          material=photo.material, position=photo.position)

    @router.put("/content", dependencies=writes)
    def update_content(body: ContentIn, session: Session = Depends(get_session)) -> dict[str, str]:
        for key, value in body.model_dump().items():
            row = session.get(SiteContent, key)
            if row is None:
                session.add(SiteContent(key=key, value=value))
            else:
                row.value = value
        session.flush()
        out = content_of(session)
        saved(session, "modification", "des textes de l'atelier")
        return out

    @router.post("/gallery", response_model=AdminPhoto, status_code=201, dependencies=[Depends(require_admin), Depends(same_origin)])
    async def add_photo(request: Request, alt: Annotated[str, Query(min_length=3, max_length=200)],
                        caption: Annotated[str, Query(max_length=200)] = "", material: Annotated[str, Query(max_length=80)] = "",
                        session: Session = Depends(get_session)):
        """Photo envoyée brute (corps = image). Type contrôlé sur le contenu, poids borné : refusée au-delà."""
        declared = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if declared not in IMAGE_TYPES:
            raise HTTPException(415, "Image JPEG, PNG ou WebP attendue.")
        data = await request.body()
        if len(data) > MAX_IMAGE_BYTES:
            raise HTTPException(413, "Image trop lourde : 2 Mo au plus (réduisez-la avant de l'envoyer).")
        if image_type(data) != declared:
            raise HTTPException(415, "Ce fichier n'est pas une image JPEG, PNG ou WebP valable.")
        meta = PhotoIn(alt=alt, caption=caption, material=material)       # mêmes règles de saisie que l'édition
        key = files.save_bytes(data, IMAGE_TYPES[declared])
        try:
            position = (session.scalar(select(func.max(GalleryPhoto.position))) or 0) + 1
            photo = GalleryPhoto(file_key=key, alt=meta.alt, caption=meta.caption, material=meta.material, position=position)
            session.add(photo)
            session.flush()
            out = photo_out(photo)
            saved(session, "ajout", "d'une réalisation")
        except BaseException:
            files.delete(key)             # pas d'image orpheline si l'enregistrement échoue
            raise
        return out

    @router.put("/gallery/{photo_id}", response_model=AdminPhoto, dependencies=writes)
    def update_photo(photo_id: int, body: PhotoIn, session: Session = Depends(get_session)):
        photo = session.get(GalleryPhoto, photo_id)
        if photo is None:
            raise HTTPException(404, "Introuvable")
        photo.alt, photo.caption, photo.material = body.alt, body.caption, body.material
        if body.position is not None:
            photo.position = body.position
        session.flush()
        out = photo_out(photo)
        saved(session, "modification", "d'une réalisation")
        return out

    @router.delete("/gallery/{photo_id}", status_code=204, dependencies=deletes)
    def delete_photo(photo_id: int, session: Session = Depends(get_session)):
        photo = session.get(GalleryPhoto, photo_id)
        if photo is None:
            raise HTTPException(404, "Introuvable")
        key = photo.file_key
        session.delete(photo)
        saved(session, "retrait", "d'une réalisation")
        files.delete(key)

    # ── Vente : livraison, TVA, vendeur ──
    @router.put("/shop", response_model=ShopOut, dependencies=writes)
    def update_shop(body: ShopIn, session: Session = Depends(get_session)):
        shop = session.get(ShopSettings, 1)
        values = body.model_dump()
        values["shipping_tiers"] = sorted([t["max_grams"], t["price_cents"]] for t in values["shipping_tiers"])
        for name, value in values.items():
            setattr(shop, name, value)
        out = shop_out(shop)
        saved(session, "modification", "des règles de vente")
        return out

    # ── Machine ──
    @router.put("/printer", response_model=PrinterOut, dependencies=writes)
    def update_printer(body: PrinterIn, session: Session = Depends(get_session)):
        machine = session.get(PrinterSettings, 1)
        for name, value in body.model_dump().items():
            setattr(machine, name, value)
        out = PrinterOut.model_validate(machine)
        saved(session, "modification", "des réglages de la machine")
        return out

    # ── Catalogue : une route d'enregistrement et une de suppression par type ──
    def register(segment: str, model, schema_in, schema_out, required: bool) -> None:
        @router.put(f"/{segment}/{{item_id}}", response_model=schema_out, dependencies=writes, name=f"save_{segment}")
        def save(item_id: Ref, body: schema_in, session: Session = Depends(get_session)):  # type: ignore[valid-type]
            values = body.model_dump()
            position = values.pop("position")
            item = session.get(model, item_id)
            if item is None:
                if position is None:
                    position = (session.scalar(select(func.max(model.position))) or 0) + 1
                item = model(id=item_id, position=position, **values)
                session.add(item)
            else:
                for name, value in values.items():
                    setattr(item, name, value)
                if position is not None:
                    item.position = position
            session.flush()
            out = schema_out.model_validate(item)
            saved(session, "enregistrement", f"{segment}/{item_id}")
            return out

        @router.delete(f"/{segment}/{{item_id}}", status_code=204, dependencies=deletes, name=f"delete_{segment}")
        def delete(item_id: Ref, session: Session = Depends(get_session)):
            item = session.get(model, item_id)
            if item is None:
                raise HTTPException(404, "Introuvable")
            if required and session.scalar(select(func.count()).select_from(model)) <= 1:
                raise HTTPException(409, "Impossible de supprimer le dernier élément : le site en a besoin.")
            session.delete(item)
            saved(session, "suppression", f"{segment}/{item_id}")

    for resource in RESOURCES:
        register(*resource)

    return router
