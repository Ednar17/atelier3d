"""Livraison, TVA et facturation : règles de vente réglées par le gérant. Fonctions pures, centimes entiers.

Ces réglages appartiennent au client (tarifs d'envoi, régime de TVA, coordonnées du vendeur) : les
valeurs de départ ci-dessous sont des EXEMPLES, à remplacer depuis l'administration (onglet « Vente »).
"""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

FRANCHISE_MENTION = "TVA non applicable, art. 293 B du CGI"

# Valeurs de départ, copiées en base au premier démarrage (table shop_settings).
DEFAULTS = dict(
    pickup_enabled=True,
    shipping_enabled=True,
    shipping_flat_cents=1490,                       # au-delà de la dernière tranche, ou sans tranche
    shipping_tiers=[[1000, 690], [3000, 990]],      # [poids maximal en grammes, prix en centimes]
    free_shipping_over_cents=0,                     # 0 : jamais gratuit
    vat_mode="franchise",                           # franchise (pas de TVA) ou rate
    vat_rate=20.0,                                  # en pourcentage, si vat_mode = rate
    seller_name="",
    seller_address="",
    seller_siret="",
    seller_vat_number="",
    invoice_next=1,
    lead_days=3,                                    # délai de fabrication de base, en jours ouvrés
    lead_hours_per_day=8,                           # + 1 jour par tranche de 8 h d'impression
)


def shipping_fee(mode: str, weight_grams: float, items_cents: int, *, flat_cents: int,
                 tiers: list[list[int]], free_over_cents: int) -> int:
    """Frais d'envoi d'une commande. Retrait à l'atelier : gratuit.

    La première tranche dont le poids maximal couvre la commande s'applique ; plus lourd que toutes
    les tranches (ou aucune tranche) : le forfait. Gratuit dès que les articles atteignent le seuil.
    """
    if mode == "pickup" or (free_over_cents and items_cents >= free_over_cents):
        return 0
    for max_grams, price_cents in sorted(tiers):
        if weight_grams <= max_grams:
            return int(price_cents)
    return flat_cents


@dataclass(frozen=True)
class Vat:
    mode: str           # franchise ou rate
    rate: float         # en pourcentage (0 en franchise)
    ht_cents: int
    vat_cents: int
    ttc_cents: int
    mention: str


def vat_breakdown(ttc_cents: int, mode: str, rate: float) -> Vat:
    """Détail HT / TVA / TTC d'un montant saisi TTC.

    Arrondi : HT = TTC ÷ (1 + taux), arrondi au centime le plus proche (moitié vers le haut) ;
    TVA = TTC − HT. Ainsi HT + TVA = TTC exactement, au centime près, sans écart d'arrondi.
    Calculé une fois sur le total de la commande (frais d'envoi compris), taux unique.
    """
    if mode != "rate" or rate <= 0:
        return Vat("franchise", 0.0, ttc_cents, 0, ttc_cents, FRANCHISE_MENTION)
    divisor = 1 + Decimal(repr(rate)) / 100
    ht = int((Decimal(ttc_cents) / divisor).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    return Vat("rate", rate, ht, ttc_cents - ht, ttc_cents, "")


def invoice_label(number: int, year: int) -> str:
    """Numéro affiché : F2026-000042. Le compteur est unique et continu, toutes années confondues."""
    return f"F{year}-{number:06d}"
