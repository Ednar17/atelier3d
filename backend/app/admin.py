"""API d'administration : tarifs, catalogue et consultation des commandes.

Toutes les routes exigent une session administrateur, sauf la connexion. Les écritures sont
validées par des schémas stricts, exécutées dans une transaction, puis le catalogue en
mémoire est vidé pour que le site reflète la modification immédiatement.
"""
import logging
import re
from collections.abc import Callable, Sequence
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, StrictBool, StrictInt, StrictStr, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from .admin_auth import COOKIE, issue_token, token_is_valid, verify_password
from .catalog import CatalogCache
from .models import Color, Material, Order, PricingRules, Product, Quality
from .schemas import MAX_QTY, OrderLineOut, Ref, _In, _Out
from .security import RateLimiter, same_origin
from .settings import Settings

log = logging.getLogger("atelier3d.admin")

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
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
class LoginIn(_In):
    password: Annotated[StrictStr, Field(min_length=1, max_length=1024)]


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


class MaterialIn(_Clean):
    name: _text(80)
    density: float = Field(ge=0.1, le=25, allow_inf_nan=False)        # g/cm³
    price_per_kg_cents: Cents
    speed_factor: float = Field(ge=0.1, le=3, allow_inf_nan=False)
    note: _text(200, 0) = ""
    position: Position | None = None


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


class AdminMaterial(_Out):
    id: str
    name: str
    density: float
    price_per_kg_cents: int
    speed_factor: float
    note: str
    position: int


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


class AdminState(_Out):
    pricing: PricingOut
    materials: list[AdminMaterial]
    qualities: list[AdminQuality]
    colors: list[AdminColor]
    products: list[AdminProduct]
    icons: list[str]


class AdminOrder(_Out):
    id: str
    status: str
    total_cents: int
    currency: str
    needs_review: bool
    customer_email: str
    customer_name: str
    created_at: datetime
    lines: list[OrderLineOut]


class AdminOrders(_Out):
    total: int
    orders: list[AdminOrder]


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
                       write_guards: Sequence) -> APIRouter:
    stored_hash = settings.admin_password_hash
    login_limit = RateLimiter(settings.admin_login_limit_per_minute, trust_proxy=settings.trust_proxy)

    def enabled() -> None:
        # Sans mot de passe configuré, l'administration n'existe pas : même réponse qu'une URL inconnue.
        if not stored_hash:
            raise HTTPException(404, "Introuvable")

    def require_admin(request: Request) -> None:
        if not token_is_valid(request.cookies.get(COOKIE), stored_hash):
            raise HTTPException(401, "Connexion requise.")

    def is_https(request: Request) -> bool:
        forwarded = settings.trust_proxy and request.headers.get("x-forwarded-proto") == "https"
        return forwarded or request.url.scheme == "https"

    def saved(session: Session, action: str, target: str) -> None:
        session.commit()
        catalog_cache.invalidate()
        log.info("administration : %s %s", action, target)

    router = APIRouter(prefix="/admin", dependencies=[Depends(enabled)])
    guarded = [Depends(require_admin)]
    writes = [Depends(require_admin), *write_guards]
    # Une suppression n'a pas de corps JSON : session + contrôle de l'origine suffisent.
    deletes = [Depends(require_admin), Depends(same_origin)]

    # ── Session ──
    @router.post("/login", status_code=204, dependencies=[Depends(login_limit), *write_guards])
    def login(body: LoginIn, request: Request, response: Response):
        if not verify_password(body.password, stored_hash):
            log.warning("administration : échec de connexion depuis %s", request.client.host if request.client else "inconnu")
            raise HTTPException(401, "Mot de passe incorrect.")
        lifetime = int(settings.admin_session_hours * 3600)
        response.set_cookie(COOKIE, issue_token(stored_hash, lifetime), max_age=lifetime, path="/api/admin",
                            httponly=True, samesite="strict", secure=is_https(request))
        log.info("administration : connexion")

    @router.post("/logout", status_code=204, dependencies=[Depends(same_origin)])
    def logout(response: Response):
        response.delete_cookie(COOKIE, path="/api/admin", httponly=True, samesite="strict")

    @router.get("/session", dependencies=guarded)
    def session_status():
        return {"authenticated": True}

    # ── Lecture ──
    @router.get("/state", response_model=AdminState, dependencies=guarded)
    def state(session: Session = Depends(get_session)):
        def ordered(model):
            return session.scalars(select(model).order_by(model.position, model.id)).all()

        return AdminState(pricing=_pricing_out(session.get(PricingRules, 1)), materials=ordered(Material),
                          qualities=ordered(Quality), colors=ordered(Color), products=ordered(Product),
                          icons=[i for i in ICONS if i])

    @router.get("/orders", response_model=AdminOrders, dependencies=guarded)
    def orders(session: Session = Depends(get_session)):
        # Jointure : une seule requête ramène les 100 dernières commandes ET leurs lignes.
        recent = session.scalars(
            select(Order).options(joinedload(Order.lines)).order_by(Order.created_at.desc()).limit(100)).unique().all()
        return AdminOrders(total=session.scalar(select(func.count()).select_from(Order)), orders=recent)

    @router.delete("/orders/{order_id}", status_code=204, dependencies=deletes)
    def delete_order(order_id: Annotated[str, Field(pattern=r"^[0-9a-f-]{36}$")], session: Session = Depends(get_session)):
        # Efface la commande, ses lignes et les coordonnées du client (droit à l'effacement).
        order = session.get(Order, order_id)
        if order is None:
            raise HTTPException(404, "Introuvable")
        session.delete(order)
        session.commit()
        log.info("administration : suppression de la commande %s", order_id[:8])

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
