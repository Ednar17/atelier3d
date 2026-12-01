"""Calcul des prix. Fonctions pures : mêmes entrées, mêmes sorties, aucun accès à la base."""
import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from .workshop import PRICING, PRINTER, Pricing, Printer


class MaterialLike(Protocol):
    density: float
    price_per_kg_cents: int
    speed_factor: float


def cents(euros: float) -> int:
    """Arrondi commercial au centime (Decimal : pas de surprise binaire du type 2.675 → 2.67)."""
    return int((Decimal(repr(euros)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def discount_for(qty: int, pricing: Pricing = PRICING) -> float:
    return max((rate for min_qty, rate in pricing.discounts if qty >= min_qty), default=0.0)


@dataclass(frozen=True)
class Estimate:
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


def estimate_fdm(
    *,
    volume: float,          # mm³
    area: float,            # mm²
    height: float,          # mm
    support_volume: float,  # mm³ (enveloppe des supports)
    material: MaterialLike,
    layer: float,           # mm
    infill: float,          # 0..1
    qty: int,
    with_supports: bool,
    printer: Printer = PRINTER,
    pricing: Pricing = PRICING,
) -> Estimate:
    # Matière : coque pleine (périmètres, dessus, dessous) puis remplissage partiel.
    shell = min(volume, area * printer.walls * printer.line_width)
    part = shell + (volume - shell) * infill
    supports = support_volume * printer.support_density if with_supports else 0.0
    printed = part + supports  # mm³ réellement extrudés
    grams = printed / 1000 * material.density * pricing.waste_factor

    # Temps : débit volumique moyen + pertes par couche + chauffe, puis calage sur la machine réelle.
    flow = printer.line_width * layer * printer.avg_speed * material.speed_factor  # mm³/s
    layers = math.ceil(height / layer)
    seconds = (printed / flow + layers * printer.layer_overhead + printer.warmup) * printer.time_factor

    return _priced(grams, supports / 1000 * material.density, seconds, layers, material, qty, pricing)


def firm_fdm(*, part_grams: float, support_grams: float, seconds: float, material: MaterialLike, qty: int,
             printer: Printer = PRINTER, pricing: Pricing = PRICING) -> Estimate:
    """Prix ferme à partir d'un vrai tranchage : mêmes règles que l'estimation, mais avec le poids et la
    durée mesurés par le trancheur (la correction de durée de la machine s'applique aussi)."""
    grams = (part_grams + support_grams) * pricing.waste_factor
    return _priced(grams, support_grams, seconds * printer.time_factor, 0, material, qty, pricing)


def _priced(grams: float, support_grams: float, seconds: float, layers: int, material: MaterialLike, qty: int,
            pricing: Pricing) -> Estimate:
    material_cost = grams / 1000 * material.price_per_kg_cents / 100
    machine_cost = seconds / 3600 * pricing.machine_hourly
    support_cost = pricing.support_removal_fee if support_grams > 0 else 0.0
    base = max(pricing.min_unit_price, material_cost + machine_cost + support_cost)

    discount = discount_for(qty, pricing)
    unit_cents = cents(base * (1 - discount))
    setup_cents = cents(pricing.setup_fee)
    return Estimate(
        grams=grams,
        support_grams=support_grams,
        seconds=seconds,
        layers=layers,
        material_cents=cents(material_cost),
        machine_cents=cents(machine_cost),
        support_cents=cents(support_cost),
        setup_cents=setup_cents,
        discount=discount,
        unit_cents=unit_cents,
        # Le total se calcule en centimes entiers : aucune dérive d'arrondi.
        total_cents=unit_cents * qty + setup_cents,
    )
