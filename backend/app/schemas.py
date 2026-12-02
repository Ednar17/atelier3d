"""Contrats d'entrée/sortie de l'API.

Entrées : validation stricte (types exacts, bornes, champs inconnus refusés).
Aucun schéma d'entrée ne contient de prix : le client ne peut pas en proposer.
"""
import re
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator
from pydantic.alias_generators import to_camel

MAX_LINES = 50
MAX_QTY = 500
MAX_AREA = 5e6  # mm²
MAX_BED = 1000  # mm : plus grand plateau réglable dans l'administration

_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
_EMAIL = re.compile(r"[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;.]{2,}")


class _In(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid", strict=True)


class _Out(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, from_attributes=True)


Qty = Annotated[StrictInt, Field(ge=1, le=MAX_QTY)]
Ref = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-z0-9-]+$")]


class Geometry(_In):
    """Mesures de la pièce calculées par le navigateur (donc à revérifier avant encaissement).
    Bornes larges ici ; le plateau réellement réglé est vérifié au chiffrage (orders.py)."""
    volume: float = Field(gt=0, le=MAX_BED ** 3, allow_inf_nan=False)
    area: float = Field(gt=0, le=MAX_AREA, allow_inf_nan=False)
    height: float = Field(gt=0, le=MAX_BED, allow_inf_nan=False)
    support_volume: float = Field(ge=0, le=MAX_BED ** 3, allow_inf_nan=False)


class PrintOptions(_In):
    material: Ref
    quality: Ref
    color: Ref
    infill: float = Field(ge=0.05, le=1, allow_inf_nan=False)
    with_supports: StrictBool


class PrintQuoteRequest(_In):
    geometry: Geometry
    options: PrintOptions
    qty: Qty = 1


class ProductItem(_In):
    type: Literal["product"]
    id: Ref
    color: Ref
    qty: Qty


class Transform(_In):
    """Orientation (angles d'Euler en degrés, ordre X, Y puis Z) et échelle (unité comprise) choisies par
    le client : le trancheur les applique au fichier d'origine pour imprimer ce qui a été chiffré."""
    rotation: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], min_length=3, max_length=3)
    scale: float = Field(default=1.0, gt=0, le=100, allow_inf_nan=False)

    @field_validator("rotation")
    @classmethod
    def bounded(cls, v):
        if not all(-360 <= a <= 360 for a in v):
            raise ValueError("angle hors bornes")
        return v


class PrintItem(_In):
    type: Literal["print"]
    name: str = Field(min_length=1, max_length=255)
    geometry: Geometry
    options: PrintOptions
    qty: Qty
    transform: Transform = Field(default_factory=Transform)

    @field_validator("name")
    @classmethod
    def clean_name(cls, v: str) -> str:
        # Ce nom finira dans des e-mails et un back-office : pas de caractères de contrôle, longueur bornée.
        v = _CONTROL.sub("", v).strip()[:120]
        if not v:
            raise ValueError("nom de fichier vide")
        return v


OrderItem = Annotated[ProductItem | PrintItem, Field(discriminator="type")]


DeliveryMode = Literal["pickup", "shipping"]


class DeliveryChoice(_In):
    mode: DeliveryMode


class Address(_In):
    """Adresse de livraison : demandée pour un envoi seulement. Donnée personnelle."""
    name: str = Field(min_length=1, max_length=120)
    line1: str = Field(min_length=1, max_length=200)
    line2: str = Field(default="", max_length=200)
    postcode: str = Field(pattern=r"^[A-Za-z0-9 -]{2,16}$")
    city: str = Field(min_length=1, max_length=80)
    country: str = Field(default="FR", pattern=r"^[A-Z]{2}$")

    @field_validator("name", "line1", "line2", "city", "postcode")
    @classmethod
    def clean(cls, v: str) -> str:
        return _CONTROL.sub("", v).strip()


class Delivery(DeliveryChoice):
    address: Address | None = None

    @model_validator(mode="after")
    def address_when_shipping(self):
        if self.mode == "shipping" and (self.address is None or not self.address.name or not self.address.line1
                                        or not self.address.city):
            raise ValueError("adresse de livraison requise pour un envoi")
        if self.mode == "pickup":
            self.address = None          # un retrait ne garde aucune adresse
        return self


class OrderRequest(_In):
    items: list[OrderItem] = Field(min_length=1, max_length=MAX_LINES)
    # Pour le chiffrage : mode de livraison seulement (pas d'adresse). Absent : retrait à l'atelier.
    delivery: DeliveryChoice | None = None


class Contact(_In):
    """Comment joindre le client au sujet de sa commande. Seule donnée personnelle collectée."""
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(default="", max_length=120)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        # Contrôle de forme seulement (une adresse, un domaine, pas de séparateur ni de balise) :
        # seul un message envoyé à l'adresse prouverait qu'elle existe.
        v = v.strip().lower()
        if not _EMAIL.fullmatch(v):
            raise ValueError("adresse e-mail invalide")
        return v

    @field_validator("name")
    @classmethod
    def clean_contact_name(cls, v: str) -> str:
        return _CONTROL.sub("", v).strip()


class OrderCreateRequest(OrderRequest):
    """Passer commande : le panier, plus de quoi recontacter le client (le devis, lui, reste anonyme)."""
    contact: Contact
    delivery: Delivery = Field(default_factory=lambda: Delivery(mode="pickup"))


# ── Sorties ────────────────────────────────────────────────────────────────
class PrintEstimate(_Out):
    grams: float
    support_grams: float
    seconds: float
    layers: int
    material_cents: int
    machine_cents: int
    support_cents: int
    setup_cents: int
    discount: float
    unit_cents: int
    total_cents: int
    lead_days: int = 0         # délai estimé, en jours ouvrés


class OrderLineOut(_Out):
    type: Literal["product", "print"]
    name: str
    details: str
    qty: int
    unit_cents: int
    fee_cents: int
    total_cents: int
    verified: bool


class VatOut(_Out):
    mode: str
    rate: float
    ht_cents: int
    vat_cents: int
    ttc_cents: int
    mention: str


class OrderQuote(_Out):
    lines: list[OrderLineOut]
    items_cents: int           # articles, TTC
    delivery_mode: str
    shipping_cents: int        # frais d'envoi, TTC (0 pour un retrait)
    weight_grams: int          # poids estimé de la commande
    total_cents: int           # articles + envoi, TTC : le montant à payer
    vat: VatOut
    lead_days: int             # délai estimé, en jours ouvrés
    currency: Literal["EUR"] = "EUR"
    needs_review: bool


class OrderCreated(OrderQuote):
    id: str
    status: str
    # Jeton d'envoi des fichiers 3D de la commande, remis une seule fois (None : rien à envoyer).
    upload_token: str | None = None
    # Jeton de la page de suivi (/suivi/<jeton>) : à garder, il permet de voir la commande.
    tracking_token: str


class TrackingEvent(_Out):
    status: str
    label: str
    at: datetime


class TrackingOut(_Out):
    """Page de suivi publique : état, lignes et total. Jamais l'e-mail, le nom ni la note interne."""
    number: str
    status: str
    label: str
    created_at: datetime
    lines: list[OrderLineOut]
    total_cents: int
    currency: str
    tracking_number: str
    history: list[TrackingEvent]
    delivery_mode: str
    shipping_cents: int
    vat_cents: int
    invoice: bool              # facture disponible (commande payée)
    can_pay: bool              # paiement en ligne possible maintenant
    pay_note: str = ""         # pourquoi le paiement n'est pas encore possible (prix en vérification…)


class PayIn(_In):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{20,64}$")      # jeton de suivi : preuve que c'est le client


class PayOut(_Out):
    url: str


class Party(_Out):
    name: str
    address: str
    siret: str = ""
    vat_number: str = ""


class InvoiceOut(_Out):
    number: str
    date: datetime
    order: str
    seller: Party
    customer: Party
    lines: list[OrderLineOut]
    delivery_mode: str
    shipping_cents: int
    vat: VatOut
    total_cents: int
    currency: str


class TechnologyOut(_Out):
    id: str
    label: str
    enabled: bool
    note: str


class MaterialOut(_Out):  # le prix au kilo reste interne
    id: str
    name: str
    density: float
    note: str
    uses: str
    strength: str
    heat: str
    look: str


class QualityOut(_Out):
    id: str
    label: str
    layer: float


class ColorOut(_Out):
    id: str
    name: str
    hex: str


class ProductOut(_Out):
    id: str
    name: str
    category: str
    price_cents: int
    icon: str
    description: str


class SaleOut(_Out):
    lead_days: int
    pickup: bool
    shipping: bool
    free_shipping_over_cents: int
    vat_mode: str
    vat_rate: float
    payment_enabled: bool


class PhotoOut(_Out):
    id: int
    url: str
    alt: str
    caption: str
    material: str


class SiteOut(_Out):
    about: str
    contact_email: str
    contact_phone: str
    contact_address: str
    seller_name: str
    pages: dict[str, bool]     # page légale → complétée par le gérant ?


class PageOut(_Out):
    slug: str
    title: str
    content: str
    complete: bool
    sections: list[str]        # rubriques du gabarit, si la page n'est pas encore rédigée


class ConfigOut(_Out):
    site: SiteOut
    gallery: list[PhotoOut]
    sale: SaleOut
    bed: tuple[float, float, float]
    min_unit_cents: int
    technologies: list[TechnologyOut]
    materials: list[MaterialOut]
    qualities: list[QualityOut]
    colors: list[ColorOut]
    products: list[ProductOut]
