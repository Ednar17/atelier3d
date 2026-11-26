"""Schéma de la base (PostgreSQL en production). Les montants sont des centimes entiers."""
import uuid
from datetime import datetime, UTC

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Material(Base):
    __tablename__ = "materials"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    density: Mapped[float] = mapped_column(Float)            # g/cm³
    price_per_kg_cents: Mapped[int] = mapped_column(Integer)
    speed_factor: Mapped[float] = mapped_column(Float, default=1.0)
    note: Mapped[str] = mapped_column(String(200), default="")
    position: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (CheckConstraint("density > 0 AND price_per_kg_cents >= 0 AND speed_factor > 0"),)


class Quality(Base):
    __tablename__ = "qualities"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    label: Mapped[str] = mapped_column(String(80))
    layer: Mapped[float] = mapped_column(Float)  # mm
    position: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (CheckConstraint("layer > 0"),)


class Color(Base):
    __tablename__ = "colors"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    hex: Mapped[str] = mapped_column(String(7))
    position: Mapped[int] = mapped_column(Integer, default=0)


class Product(Base):
    __tablename__ = "products"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(60), index=True)
    price_cents: Mapped[int] = mapped_column(Integer)
    icon: Mapped[str] = mapped_column(String(40), default="")
    description: Mapped[str] = mapped_column(String(300), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (CheckConstraint("price_cents >= 0"),)


class PricingRules(Base):
    """Règles de prix de l'atelier : une seule ligne (id = 1), modifiable depuis l'administration."""
    __tablename__ = "pricing_rules"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    machine_hourly_cents: Mapped[int] = mapped_column(Integer)        # par heure d'impression
    setup_fee_cents: Mapped[int] = mapped_column(Integer)             # par référence
    support_removal_fee_cents: Mapped[int] = mapped_column(Integer)   # par pièce avec supports
    min_unit_cents: Mapped[int] = mapped_column(Integer)              # prix minimum par pièce
    waste_factor: Mapped[float] = mapped_column(Float)                # purge, jupe, rebuts
    discounts: Mapped[list] = mapped_column(JSON)                     # [[quantité minimale, remise], …]
    __table_args__ = (CheckConstraint(
        "id = 1 AND machine_hourly_cents >= 0 AND setup_fee_cents >= 0 AND "
        "support_removal_fee_cents >= 0 AND min_unit_cents >= 0 AND waste_factor >= 1"),)


class AdminAccount(Base):
    """Identifiants choisis par l'administrateur depuis l'écran « Compte » : une seule ligne (id = 1).
    Tant qu'elle n'existe pas, ce sont les identifiants de la configuration qui valent."""
    __tablename__ = "admin_account"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(200))   # empreinte scrypt, jamais le mot de passe
    __table_args__ = (CheckConstraint("id = 1"),)


class Order(Base):
    __tablename__ = "orders"
    # Identifiant aléatoire (UUID v4) : impossible à deviner ou à énumérer.
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    status: Mapped[str] = mapped_column(String(30), default="pending_payment", index=True)
    total_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    # Coordonnées laissées par le client pour être recontacté (données personnelles : voir ARCHITECTURE.md).
    customer_email: Mapped[str] = mapped_column(String(254), default="", server_default="")
    customer_name: Mapped[str] = mapped_column(String(120), default="", server_default="")
    # Indexé : l'administration liste les commandes de la plus récente à la plus ancienne.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True)
    lines: Mapped[list["OrderLine"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    __table_args__ = (CheckConstraint("total_cents >= 0"),)


class OrderLine(Base):
    __tablename__ = "order_lines"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    type: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(120))
    details: Mapped[str] = mapped_column(String(300), default="")
    qty: Mapped[int] = mapped_column(Integer)
    unit_cents: Mapped[int] = mapped_column(Integer)
    fee_cents: Mapped[int] = mapped_column(Integer, default=0)
    total_cents: Mapped[int] = mapped_column(Integer)
    verified: Mapped[bool] = mapped_column(Boolean, default=True)
    # Demande validée telle que reçue (référence produit, ou mesures + réglages d'impression).
    spec: Mapped[dict] = mapped_column(JSON)
    order: Mapped[Order] = relationship(back_populates="lines")
    __table_args__ = (CheckConstraint("qty > 0 AND unit_cents >= 0 AND fee_cents >= 0 AND total_cents >= 0"),)
