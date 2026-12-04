"""Chiffrage et enregistrement des commandes : le serveur fait seul autorité sur les montants."""
import hashlib
import hmac
import secrets
from dataclasses import asdict
from datetime import datetime

from sqlalchemy import and_, or_, select, update
from sqlalchemy.orm import Session

from .catalog import Catalog
from .models import Order, OrderLine
from .pricing import Estimate, estimate_fdm
from .tracking import new_tracking_token, record
from .shop import shipping_fee, vat_breakdown
from .vitrine import lead_days
from .schemas import VatOut, Geometry, OrderCreateRequest, OrderLineOut, OrderQuote, OrderRequest, PrintItem, PrintOptions, ProductItem


class OrderError(Exception):
    """Demande bien formée mais impossible à honorer (référence inconnue…)."""

    def __init__(self, message: str, field: str):
        super().__init__(message)
        self.message = message
        self.field = field


def _pick(catalog: Catalog, kind: str, item_id: str, field: str):
    # Recherche dans le catalogue en mémoire : la valeur du client ne sert que de clé de dictionnaire.
    found = catalog.find(kind, item_id)
    if found is None:
        raise OrderError("Référence inconnue.", field)
    return found


def _fits(catalog: Catalog, geometry: Geometry, at: str) -> None:
    # Le plateau se règle dans l'administration : la pièce est comparée à la machine du moment.
    printer = catalog.printer
    for name, field, limit in (("height", "height", printer.bed[2]), ("volume", "volume", printer.volume),
                               ("support_volume", "supportVolume", printer.volume)):
        if getattr(geometry, name) > limit:
            raise OrderError("La pièce ne tient pas sur le plateau de la machine.", f"{at}geometry.{field}")


def estimate_print(catalog: Catalog, geometry: Geometry, options: PrintOptions, qty: int, at: str = "") -> Estimate:
    _fits(catalog, geometry, at)
    material = _pick(catalog, "materials", options.material, f"{at}options.material")
    quality = _pick(catalog, "qualities", options.quality, f"{at}options.quality")
    _pick(catalog, "colors", options.color, f"{at}options.color")
    return estimate_fdm(
        volume=geometry.volume, area=geometry.area, height=geometry.height,
        support_volume=geometry.support_volume, material=material, layer=quality.layer,
        infill=options.infill, qty=qty, with_supports=options.with_supports,
        printer=catalog.printer, pricing=catalog.pricing,
    )


def _product_line(catalog: Catalog, item: ProductItem, at: str) -> tuple[OrderLineOut, float, float]:
    product = _pick(catalog, "products", item.id, f"{at}id")  # le catalogue ne contient que les produits actifs
    color = _pick(catalog, "colors", item.color, f"{at}color")
    return OrderLineOut(type="product", name=product.name, details=color.name, qty=item.qty,
                        unit_cents=product.price_cents, fee_cents=0,
                        total_cents=product.price_cents * item.qty, verified=True), product.weight_grams * item.qty, 0.0


def _print_line(catalog: Catalog, item: PrintItem, at: str) -> tuple[OrderLineOut, float, float]:
    est = estimate_print(catalog, item.geometry, item.options, item.qty, at)
    material = catalog.find("materials", item.options.material)
    quality = catalog.find("qualities", item.options.quality)
    color = catalog.find("colors", item.options.color)
    details = f"{material.name} · {color.name} · {quality.layer:.2f} mm · remplissage {round(item.options.infill * 100)} %"
    return OrderLineOut(
        type="print", name=item.name, details=details, qty=item.qty,
        unit_cents=est.unit_cents, fee_cents=est.setup_cents, total_cents=est.total_cents,
        # Les mesures viennent du navigateur : avant tout encaissement réel elles doivent
        # être recalculées côté serveur à partir du fichier envoyé (voir docs/ARCHITECTURE.md).
        verified=False,
    ), est.grams * item.qty, est.seconds * item.qty


def quote_order(catalog: Catalog, order: OrderRequest) -> OrderQuote:
    priced = [
        _product_line(catalog, item, f"items[{i}].") if isinstance(item, ProductItem)
        else _print_line(catalog, item, f"items[{i}].")
        for i, item in enumerate(order.items)
    ]
    lines = [line for line, _, _ in priced]
    weight = sum(grams for _, grams, _ in priced)
    print_seconds = sum(seconds for _, _, seconds in priced)
    items_cents = sum(line.total_cents for line in lines)
    shop = catalog.shop
    mode = order.delivery.mode if order.delivery else ("pickup" if shop.pickup_enabled else "shipping")
    if not (shop.pickup_enabled if mode == "pickup" else shop.shipping_enabled):
        raise OrderError("Ce mode de livraison n'est pas proposé.", "delivery.mode")
    shipping = shipping_fee(mode, weight, items_cents, flat_cents=shop.shipping_flat_cents, tiers=shop.shipping_tiers,
                            free_over_cents=shop.free_shipping_over_cents)
    total = items_cents + shipping
    return OrderQuote(
        lines=lines, items_cents=items_cents, delivery_mode=mode, shipping_cents=shipping,
        weight_grams=round(weight), total_cents=total,
        vat=VatOut(**asdict(vat_breakdown(total, shop.vat_mode, shop.vat_rate))),
        lead_days=lead_days(shop.lead_days, shop.lead_hours_per_day, print_seconds),
        needs_review=any(not line.verified for line in lines),
    )


def create_order(session: Session, catalog: Catalog, request: OrderCreateRequest) -> tuple[Order, OrderQuote]:
    """Prépare la commande au prix recalculé. L'appelant valide la transaction (commit)."""
    quote = quote_order(catalog, request)
    address = request.delivery.address
    order = Order(total_cents=quote.total_cents, currency=quote.currency, needs_review=quote.needs_review,
                  customer_email=request.contact.email, customer_name=request.contact.name,
                  tracking_token=new_tracking_token(), delivery_mode=quote.delivery_mode,
                  shipping_cents=quote.shipping_cents, vat_mode=quote.vat.mode, vat_rate=quote.vat.rate,
                  vat_cents=quote.vat.vat_cents, lead_days=quote.lead_days)
    if address is not None:
        order.ship_name, order.ship_postcode, order.ship_city, order.ship_country = (
            address.name, address.postcode, address.city, address.country)
        order.ship_address = "\n".join(part for part in (address.line1, address.line2) if part)
    order.lines = [
        OrderLine(**line.model_dump(), spec=item.model_dump(mode="json", by_alias=True))
        for line, item in zip(quote.lines, request.items, strict=True)
    ]
    record(order, order.status or "pending_payment")
    session.add(order)
    session.flush()
    return order, quote


# ── Envoi des fichiers 3D après la commande ────────────────────────────────
UPLOAD_WINDOW_SECONDS = 3600   # le navigateur envoie les fichiers juste après la commande


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def open_uploads(order: Order, now: float) -> str | None:
    """Ouvre l'envoi des fichiers d'une commande qui a des lignes « impression ». Renvoie le jeton
    à remettre au client (seule son empreinte est gardée), ou None s'il n'y a rien à envoyer."""
    if not any(line.type == "print" for line in order.lines):
        return None
    token = secrets.token_urlsafe(32)
    order.upload_token = _digest(token)
    order.upload_expires = int(now) + UPLOAD_WINDOW_SECONDS
    return token


def upload_allowed(order: Order | None, token: str, now: float) -> bool:
    return (order is not None and bool(order.upload_token) and now < order.upload_expires
            and hmac.compare_digest(order.upload_token, _digest(token)))


# Une page de paiement ouverte protège la commande de la purge pendant 35 jours. Source Stripe
# (docs.stripe.com/payments/sepa-debit, « Payment confirmation ») : la réussite ou l'échec d'un
# prélèvement SEPA est notifié jusqu'à 14 jours ouvrés après la confirmation, soit ~20 jours
# calendaires, plus 24 h de vie de la session Checkout ; 35 jours laissent une marge (jours fériés).
# Au-delà, plus rien ne peut arriver par cette page ; un paiement qui arriverait quand même est
# journalisé « à rembourser ».
PAYMENT_HOLD_SECONDS = 35 * 86400


def _purgeable(before: datetime, now: float):
    return and_(Order.status == "pending_payment", Order.created_at < before, Order.note == "",
                Order.invoice_number.is_(None),          # une commande facturée n'est jamais effacée
                or_(Order.payment_ref == "", Order.payment_open_since < int(now) - PAYMENT_HOLD_SECONDS))


def unpaid_to_purge(session: Session, before: datetime, now: float) -> list[Order]:
    """Commandes jamais payées, plus anciennes que `before`, auxquelles le gérant n'a pas touché (aucune
    note) : elles ne servent qu'à occuper le disque. Celles qu'il a annotées restent, il les traite.
    Celles dont le client a ouvert une page de paiement depuis moins de PAYMENT_HOLD_SECONDS restent
    aussi : l'argent peut encore arriver (paiement différé), il ne doit pas tomber sur une commande effacée."""
    return list(session.scalars(select(Order).where(_purgeable(before, now))))


def still_purgeable(session: Session, order: Order, before: datetime, now: float) -> bool:
    """Recontrôle, au moment d'effacer, que la commande est toujours purgeable, en prenant le verrou
    d'écriture sur sa ligne (UPDATE conditionnel) : une page de paiement ouverte depuis la sélection la
    sauve, et une ouverture concurrente attend la fin de la purge (puis ne trouve plus la commande)."""
    claimed = session.execute(update(Order).where(Order.id == order.id, _purgeable(before, now))
                              .values(note=Order.note).execution_options(synchronize_session=False))
    return claimed.rowcount == 1


def payment_hold(order: Order, slicing: bool) -> str:
    """Raison de refuser le paiement en ligne pour l'instant ("" : rien ne s'y oppose).

    Le prix d'une pièce sur mesure est calculé d'après les mesures que le navigateur déclare : un
    tricheur peut les fausser. On n'encaisse donc en ligne qu'une fois CHAQUE pièce tranchée par le
    serveur, et jamais une commande dont le prix ferme s'écarte de l'estimation : le gérant la confirme
    d'abord avec le client. Sans trancheur, aucune pièce ne peut être vérifiée : l'atelier confirme le
    prix et le règlement se fait hors ligne. Les produits du catalogue ont un prix connu du serveur."""
    unverified = not all(line.verified for line in order.lines if line.type == "print")
    if order.price_to_confirm or (unverified and not slicing):
        return "L'atelier doit confirmer le prix de votre pièce : il vous contacte avant tout paiement."
    if unverified:
        return "Le prix de votre pièce est en cours de vérification : vous pourrez payer dans un instant, depuis votre page de suivi."
    return ""


def close_uploads_if_complete(order: Order) -> None:
    """Une fois chaque ligne « impression » pourvue de son fichier, le jeton ne sert plus à rien."""
    if all(line.file_key for line in order.lines if line.type == "print"):
        order.upload_token = ""
