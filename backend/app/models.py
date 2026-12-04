"""Schéma de la base (PostgreSQL en production). Les montants sont des centimes entiers."""
import uuid
from datetime import datetime, UTC

from sqlalchemy import JSON, Boolean, CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text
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
    # Fiche conseil affichée près du choix de la matière (textes du gérant).
    uses: Mapped[str] = mapped_column(String(200), default="", server_default="")
    strength: Mapped[str] = mapped_column(String(200), default="", server_default="")
    heat: Mapped[str] = mapped_column(String(200), default="", server_default="")
    look: Mapped[str] = mapped_column(String(200), default="", server_default="")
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
    weight_grams: Mapped[int] = mapped_column(Integer, default=100, server_default="100")   # pour les frais d'envoi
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


class PrinterSettings(Base):
    """Réglages de la machine : une seule ligne (id = 1), modifiable depuis l'administration."""
    __tablename__ = "printer_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    bed_x: Mapped[float] = mapped_column(Float)              # volume utile du plateau, en mm
    bed_y: Mapped[float] = mapped_column(Float)
    bed_z: Mapped[float] = mapped_column(Float)
    line_width: Mapped[float] = mapped_column(Float)         # largeur d'extrusion en mm
    walls: Mapped[int] = mapped_column(Integer)              # nombre de périmètres
    avg_speed: Mapped[float] = mapped_column(Float)          # vitesse moyenne réelle en mm/s
    layer_overhead: Mapped[float] = mapped_column(Float)     # secondes perdues par couche
    warmup: Mapped[float] = mapped_column(Float)             # chauffe + calibration en secondes
    support_density: Mapped[float] = mapped_column(Float)    # part pleine de l'enveloppe des supports
    time_factor: Mapped[float] = mapped_column(Float)        # calage de la durée sur la machine réelle
    price_tolerance: Mapped[float] = mapped_column(Float, default=15.0, server_default="15")  # % avant « prix à confirmer »
    __table_args__ = (CheckConstraint(
        "id = 1 AND bed_x > 0 AND bed_y > 0 AND bed_z > 0 AND line_width > 0 AND walls >= 1 AND "
        "avg_speed > 0 AND layer_overhead >= 0 AND warmup >= 0 AND support_density > 0 AND time_factor > 0"),)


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
    # Envoi des fichiers 3D : empreinte du jeton remis au client à la commande (vide une fois tout
    # reçu) et date limite d'envoi (secondes depuis 1970). Le jeton lui-même n'est jamais stocké.
    upload_token: Mapped[str] = mapped_column(String(64), default="", server_default="")
    upload_expires: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Suivi : jeton de la page publique (aléatoire, propre à la commande), note interne du gérant,
    # numéro de suivi du transporteur. La note n'est jamais montrée au client.
    tracking_token: Mapped[str] = mapped_column(String(64), default="", server_default="", index=True)
    note: Mapped[str] = mapped_column(String(1000), default="", server_default="")
    tracking_number: Mapped[str] = mapped_column(String(100), default="", server_default="")
    # Livraison : retrait (pickup) ou envoi (shipping). L'adresse est une donnée personnelle, visible
    # du seul administrateur (et sur la facture du client), effacée avec la commande.
    delivery_mode: Mapped[str] = mapped_column(String(10), default="pickup", server_default="pickup")
    shipping_cents: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    ship_name: Mapped[str] = mapped_column(String(120), default="", server_default="")
    ship_address: Mapped[str] = mapped_column(String(420), default="", server_default="")
    ship_postcode: Mapped[str] = mapped_column(String(16), default="", server_default="")
    ship_city: Mapped[str] = mapped_column(String(80), default="", server_default="")
    ship_country: Mapped[str] = mapped_column(String(2), default="", server_default="")
    # TVA figée à la commande (régime et taux du moment).
    vat_mode: Mapped[str] = mapped_column(String(10), default="franchise", server_default="franchise")
    vat_rate: Mapped[float] = mapped_column(Float, default=0.0, server_default="0")
    vat_cents: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Facture : numéro continu attribué au passage à « payée », avec les coordonnées du vendeur du moment.
    invoice_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    invoice_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    invoice_seller: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Référence de la session de paiement chez le prestataire.
    payment_ref: Mapped[str] = mapped_column(String(255), default="", server_default="")
    # Heure (secondes depuis 1970) d'ouverture de la dernière page de paiement, remise à 0 quand le paiement
    # en ligne est appliqué : non nulle, de l'argent peut encore arriver par cette page (purge, rejeu).
    payment_open_since: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Référence du paiement EN LIGNE appliqué à la commande ("" : aucun, même si le gérant l'a marquée
    # « payée » à la main). Seule preuve qu'une notification identique est un rejeu.
    payment_online_ref: Mapped[str] = mapped_column(String(255), default="", server_default="")
    # Le prix ferme du tranchage s'écarte trop de l'estimation : le gérant doit confirmer avec le client.
    price_to_confirm: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    lead_days: Mapped[int] = mapped_column(Integer, default=0, server_default="0")   # délai estimé à la commande
    # Indexé : l'administration liste les commandes de la plus récente à la plus ancienne.
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC), index=True)
    lines: Mapped[list["OrderLine"]] = relationship(back_populates="order", cascade="all, delete-orphan")
    events: Mapped[list["OrderEvent"]] = relationship(back_populates="order", cascade="all, delete-orphan",
                                                      order_by="OrderEvent.id")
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
    # Fichier 3D reçu pour une ligne « impression » : nom de stockage tiré par le serveur, nom
    # d'origine (proposé au téléchargement seulement) et taille. Vides tant que rien n'est reçu.
    file_key: Mapped[str] = mapped_column(String(64), default="", server_default="")
    file_name: Mapped[str] = mapped_column(String(120), default="", server_default="")
    file_size: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    # Tranchage : "" (rien), pending, done, failed (refusé par le moteur), unavailable (service absent).
    slice_status: Mapped[str] = mapped_column(String(12), default="", server_default="")
    slice_message: Mapped[str] = mapped_column(String(300), default="", server_default="")
    firm_unit_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    firm_total_cents: Mapped[int | None] = mapped_column(Integer, nullable=True)
    slice_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)
    slice_grams: Mapped[float | None] = mapped_column(Float, nullable=True)
    engine_version: Mapped[str] = mapped_column(String(120), default="", server_default="")
    gcode_key: Mapped[str] = mapped_column(String(64), default="", server_default="")
    order: Mapped[Order] = relationship(back_populates="lines")

    @property
    def has_file(self) -> bool:
        return bool(self.file_key)

    @property
    def has_gcode(self) -> bool:
        return bool(self.gcode_key)
    __table_args__ = (CheckConstraint("qty > 0 AND unit_cents >= 0 AND fee_cents >= 0 AND total_cents >= 0"),)


class OrderEvent(Base):
    """Historique d'une commande : chaque état atteint, horodaté, et le sort de l'e-mail au client."""
    __tablename__ = "order_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(30))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))
    # "" : en cours ; sent ; failed (journalisé) ; disabled (SMTP non configuré ou pas d'adresse).
    email_status: Mapped[str] = mapped_column(String(20), default="")
    order: Mapped[Order] = relationship(back_populates="events")


class ShopSettings(Base):
    """Règles de vente : livraison, TVA, vendeur, compteur de factures. Une seule ligne (id = 1)."""
    __tablename__ = "shop_settings"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pickup_enabled: Mapped[bool] = mapped_column(Boolean)
    shipping_enabled: Mapped[bool] = mapped_column(Boolean)
    shipping_flat_cents: Mapped[int] = mapped_column(Integer)
    shipping_tiers: Mapped[list] = mapped_column(JSON)            # [[poids maximal en g, prix en centimes], …]
    free_shipping_over_cents: Mapped[int] = mapped_column(Integer)
    vat_mode: Mapped[str] = mapped_column(String(10))             # franchise ou rate
    vat_rate: Mapped[float] = mapped_column(Float)                # %
    seller_name: Mapped[str] = mapped_column(String(120))
    seller_address: Mapped[str] = mapped_column(String(300))
    seller_siret: Mapped[str] = mapped_column(String(14))
    seller_vat_number: Mapped[str] = mapped_column(String(20))
    invoice_next: Mapped[int] = mapped_column(Integer)            # prochain numéro de facture
    lead_days: Mapped[int] = mapped_column(Integer, default=3, server_default="3")             # jours ouvrés de base
    lead_hours_per_day: Mapped[int] = mapped_column(Integer, default=8, server_default="8")    # + 1 jour par tranche (0 : jamais)
    __table_args__ = (CheckConstraint(
        "id = 1 AND shipping_flat_cents >= 0 AND free_shipping_over_cents >= 0 AND vat_rate >= 0 AND invoice_next >= 1"),)


class SliceCache(Base):
    """Résultats de tranchage déjà calculés, par empreinte (fichier + réglages + version du moteur) :
    une même pièce n'est jamais tranchée deux fois."""
    __tablename__ = "slice_cache"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    seconds: Mapped[float] = mapped_column(Float)
    part_grams: Mapped[float] = mapped_column(Float)
    support_grams: Mapped[float] = mapped_column(Float)
    engine: Mapped[str] = mapped_column(String(120))
    gcode_key: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(UTC))


class SiteContent(Base):
    """Textes de l'atelier modifiables par le gérant (présentation, coordonnées, pages légales)."""
    __tablename__ = "site_content"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class GalleryPhoto(Base):
    """Réalisation de l'atelier : photo envoyée par le gérant, légende, matière, texte alternatif."""
    __tablename__ = "gallery_photos"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    file_key: Mapped[str] = mapped_column(String(64))
    alt: Mapped[str] = mapped_column(String(200))
    caption: Mapped[str] = mapped_column(String(200), default="")
    material: Mapped[str] = mapped_column(String(80), default="")
    position: Mapped[int] = mapped_column(Integer, default=0)


class BackupStatus(Base):
    """État des sauvegardes, écrit par le conteneur « sauvegarde » après chaque tentative (id = 1)."""
    __tablename__ = "backup_status"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    last_attempt: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_success: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(String(500), default="", server_default="")
