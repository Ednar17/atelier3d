"""Catalogue en mémoire : matières, qualités, couleurs, produits, tarifs et machine changent rarement, alors
qu'ils sont lus à chaque visite et à chaque devis. On les relit en base au plus une fois par
période (CATALOG_TTL_SECONDS) au lieu d'une fois par requête.

Conséquence assumée : une modification faite en base met au plus cette durée à apparaître.
Le prix affiché et le prix enregistré viennent de la même copie, ils ne peuvent pas diverger.
"""
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .models import Color, GalleryPhoto, Material, PricingRules, PrinterSettings, Product, Quality, ShopSettings, SiteContent
from .vitrine import CONTENT_KEYS
from .workshop import Pricing, Printer


def _rows(session: Session, model, *where) -> tuple[SimpleNamespace, ...]:
    # Copies détachées de la session : utilisables après sa fermeture et par plusieurs requêtes.
    columns = [c.key for c in model.__mapper__.column_attrs]
    found = session.scalars(select(model).where(*where).order_by(model.position)).all()
    return tuple(SimpleNamespace(**{c: getattr(row, c) for c in columns}) for row in found)


@dataclass(frozen=True)
class Catalog:
    """Photographie du catalogue à un instant donné. Ne jamais la modifier."""
    materials: tuple[SimpleNamespace, ...]
    qualities: tuple[SimpleNamespace, ...]
    colors: tuple[SimpleNamespace, ...]
    products: tuple[SimpleNamespace, ...]  # produits actifs uniquement
    pricing: Pricing
    printer: Printer
    shop: SimpleNamespace          # livraison, TVA, vendeur (le compteur de factures n'est jamais lu ici)
    content: dict                  # textes de l'atelier (clé → texte), vides par défaut
    gallery: tuple[SimpleNamespace, ...]

    def __post_init__(self):
        index = {kind: {row.id: row for row in getattr(self, kind)} for kind in ("materials", "qualities", "colors", "products")}
        object.__setattr__(self, "_index", index)

    def find(self, kind: str, item_id: str) -> SimpleNamespace | None:
        return self._index[kind].get(item_id)

    @classmethod
    def load(cls, session: Session) -> "Catalog":
        rules = session.get(PricingRules, 1)
        machine = session.get(PrinterSettings, 1)
        shop = session.get(ShopSettings, 1)
        texts = {row.key: row.value for row in session.scalars(select(SiteContent))}
        return cls(
            content={key: texts.get(key, "") for key in CONTENT_KEYS},
            gallery=_rows(session, GalleryPhoto),
            shop=SimpleNamespace(**{c.key: getattr(shop, c.key) for c in ShopSettings.__mapper__.column_attrs}),
            printer=Printer(
                bed=(machine.bed_x, machine.bed_y, machine.bed_z), line_width=machine.line_width,
                walls=machine.walls, avg_speed=machine.avg_speed, layer_overhead=machine.layer_overhead,
                warmup=machine.warmup, support_density=machine.support_density, time_factor=machine.time_factor,
                price_tolerance=machine.price_tolerance,
            ),
            pricing=Pricing(
                machine_hourly=rules.machine_hourly_cents / 100,
                setup_fee=rules.setup_fee_cents / 100,
                support_removal_fee=rules.support_removal_fee_cents / 100,
                waste_factor=rules.waste_factor,
                min_unit_price=rules.min_unit_cents / 100,
                discounts=tuple((int(q), float(r)) for q, r in rules.discounts),
            ),
            materials=_rows(session, Material),
            qualities=_rows(session, Quality),
            colors=_rows(session, Color),
            products=_rows(session, Product, Product.active.is_(True)),
        )


class CatalogCache:
    """Garde un catalogue pendant `ttl` secondes. ttl = 0 : lecture en base à chaque appel."""

    def __init__(self, session_factory: sessionmaker[Session], ttl: float, clock: Callable[[], float] = time.monotonic):
        self._session_factory, self._ttl, self._clock = session_factory, ttl, clock
        self._lock = threading.Lock()
        self._catalog: Catalog | None = None
        self._expires = 0.0

    def get(self) -> Catalog:
        catalog = self._catalog
        if catalog is not None and self._clock() < self._expires:
            return catalog
        # Un seul fil relit la base ; les autres attendent et réutilisent son résultat.
        with self._lock:
            if self._catalog is None or self._clock() >= self._expires:
                with self._session_factory() as session:
                    self._catalog = Catalog.load(session)
                self._expires = self._clock() + self._ttl
            return self._catalog

    def invalidate(self) -> None:
        """À appeler après toute modification du catalogue (futur écran d'administration)."""
        with self._lock:
            self._catalog = None
