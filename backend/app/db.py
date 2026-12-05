"""Connexion à la base, création du schéma et données de départ."""
import time

from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .models import Base, Color, Material, Order, PricingRules, PrinterSettings, Product, Quality, ShopSettings
from .pricing import cents
from .shop import DEFAULTS as SHOP_DEFAULTS
from .tracking import new_tracking_token
from .workshop import PRICING, PRINTER

# Données de départ (exemples à ajuster). Insérées uniquement si la base est vide.
SEED = {
    Material: [
        dict(id="pla", name="PLA", density=1.24, price_per_kg_cents=2500, note="Standard, rigide, idéal pour la plupart des pièces",
             uses="Prototypes, objets décoratifs, maquettes", strength="Rigide, cassant en cas de choc",
             heat="Se déforme vers 55 °C : à éviter en plein soleil ou en voiture", look="Mat à satiné, couleurs vives"),
        dict(id="petg", name="PETG", density=1.27, price_per_kg_cents=2800, note="Plus résistant, tient l’humidité et la chaleur modérée",
             uses="Pièces fonctionnelles, contenants, supports", strength="Solide et un peu souple, résiste aux chocs",
             heat="Tient jusque vers 75 °C", look="Brillant"),
        dict(id="abs", name="ABS", density=1.04, price_per_kg_cents=3000, note="Résiste à la chaleur, pièces techniques",
             uses="Pièces techniques, boîtiers", strength="Robuste, se ponce et se colle", heat="Tient jusque vers 95 °C",
             look="Mat"),
        dict(id="asa", name="ASA", density=1.07, price_per_kg_cents=3500, note="Usage extérieur, résiste aux UV",
             uses="Pièces d’extérieur", strength="Robuste", heat="Tient jusque vers 95 °C, ne jaunit pas au soleil", look="Mat"),
        dict(id="tpu", name="TPU", density=1.21, price_per_kg_cents=4200, speed_factor=0.5, note="Souple, type caoutchouc",
             uses="Joints, coques, pièces qui plient", strength="Souple, très résistant à l’usure", heat="Tient jusque vers 60 °C",
             look="Mat, toucher caoutchouc"),
    ],
    Quality: [
        dict(id="standard", label="Standard — 0,20 mm", layer=0.20),
        dict(id="draft", label="Rapide — 0,28 mm", layer=0.28),
        dict(id="fine", label="Fin — 0,12 mm", layer=0.12),
    ],
    Color: [
        dict(id="orange", name="Orange", hex="#f26b21"),
        dict(id="gris", name="Gris", hex="#9aa3ad"),
        dict(id="noir", name="Noir", hex="#2b2e33"),
        dict(id="blanc", name="Blanc", hex="#eceff1"),
        dict(id="bleu", name="Bleu", hex="#2f6fde"),
        dict(id="vert", name="Vert", hex="#3aa66a"),
        dict(id="rouge", name="Rouge", hex="#d63a3a"),
    ],
    Product: [
        dict(id="support-tel", name="Support de téléphone", category="Bureau", price_cents=990, icon="phone", description="Incliné à 60°, compatible avec coque. PLA."),
        dict(id="pot-geo", name="Cache-pot géométrique", category="Maison", price_cents=1450, icon="pot", description="Ø 12 cm, facettes low-poly. PETG, étanche."),
        dict(id="range-cables", name="Range-câbles (lot de 6)", category="Bureau", price_cents=650, icon="cable", description="Clips adhésifs pour câbles jusqu’à 6 mm."),
        dict(id="crochet", name="Crochet mural", category="Maison", price_cents=490, icon="hook", description="Charge jusqu’à 5 kg, vis fournies. PETG."),
        dict(id="boite-vis", name="Boîte à compartiments", category="Atelier", price_cents=1200, icon="box", description="8 cases, couvercle clipsable, empilable."),
        dict(id="porte-embouts", name="Porte-embouts magnétique", category="Atelier", price_cents=850, icon="bits", description="12 emplacements pour embouts 1/4\"."),
        dict(id="lampe", name="Abat-jour spirale", category="Déco", price_cents=2400, icon="lamp", description="Imprimé en mode vase, lumière diffuse. Douille E27."),
        dict(id="porte-cles", name="Porte-clés personnalisé", category="Déco", price_cents=550, icon="key", description="Texte au choix, jusqu’à 10 caractères."),
    ],
}


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        memory = url in ("sqlite://", "sqlite:///:memory:")
        return create_engine(url, connect_args={"check_same_thread": False},
                             **({"poolclass": StaticPool} if memory else {}))
    # pool_pre_ping : une connexion coupée par le réseau est détectée et remplacée.
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


# Ajouts de schéma pour les bases créées par une version antérieure. `create_all` crée les tables
# manquantes (ainsi `printer_settings`, remplie dans init_db) mais ne touche jamais une table existante : chaque ajout est donc rejoué ici, et
# seulement s'il manque. Pour une évolution plus lourde (renommage, changement de type), passer
# à un outil de migration dédié (Alembic).
# Chaque ajout est une requête écrite en toutes lettres : aucun texte n'y est assemblé à l'exécution.
ADDED_COLUMNS = (
    ("orders", "customer_email", text("ALTER TABLE orders ADD COLUMN customer_email VARCHAR(254) NOT NULL DEFAULT ''")),
    ("orders", "customer_name", text("ALTER TABLE orders ADD COLUMN customer_name VARCHAR(120) NOT NULL DEFAULT ''")),
    ("orders", "upload_token", text("ALTER TABLE orders ADD COLUMN upload_token VARCHAR(64) NOT NULL DEFAULT ''")),
    ("orders", "upload_expires", text("ALTER TABLE orders ADD COLUMN upload_expires INTEGER NOT NULL DEFAULT 0")),
    ("order_lines", "file_key", text("ALTER TABLE order_lines ADD COLUMN file_key VARCHAR(64) NOT NULL DEFAULT ''")),
    ("order_lines", "file_name", text("ALTER TABLE order_lines ADD COLUMN file_name VARCHAR(120) NOT NULL DEFAULT ''")),
    ("orders", "tracking_token", text("ALTER TABLE orders ADD COLUMN tracking_token VARCHAR(64) NOT NULL DEFAULT ''")),
    ("orders", "note", text("ALTER TABLE orders ADD COLUMN note VARCHAR(1000) NOT NULL DEFAULT ''")),
    ("orders", "tracking_number", text("ALTER TABLE orders ADD COLUMN tracking_number VARCHAR(100) NOT NULL DEFAULT ''")),
    ("products", "weight_grams", text("ALTER TABLE products ADD COLUMN weight_grams INTEGER NOT NULL DEFAULT 100")),
    ("orders", "delivery_mode", text("ALTER TABLE orders ADD COLUMN delivery_mode VARCHAR(10) NOT NULL DEFAULT 'pickup'")),
    ("orders", "shipping_cents", text("ALTER TABLE orders ADD COLUMN shipping_cents INTEGER NOT NULL DEFAULT 0")),
    ("orders", "ship_name", text("ALTER TABLE orders ADD COLUMN ship_name VARCHAR(120) NOT NULL DEFAULT ''")),
    ("orders", "ship_address", text("ALTER TABLE orders ADD COLUMN ship_address VARCHAR(420) NOT NULL DEFAULT ''")),
    ("orders", "ship_postcode", text("ALTER TABLE orders ADD COLUMN ship_postcode VARCHAR(16) NOT NULL DEFAULT ''")),
    ("orders", "ship_city", text("ALTER TABLE orders ADD COLUMN ship_city VARCHAR(80) NOT NULL DEFAULT ''")),
    ("orders", "ship_country", text("ALTER TABLE orders ADD COLUMN ship_country VARCHAR(2) NOT NULL DEFAULT ''")),
    ("orders", "vat_mode", text("ALTER TABLE orders ADD COLUMN vat_mode VARCHAR(10) NOT NULL DEFAULT 'franchise'")),
    ("orders", "vat_rate", text("ALTER TABLE orders ADD COLUMN vat_rate FLOAT NOT NULL DEFAULT 0")),
    ("orders", "vat_cents", text("ALTER TABLE orders ADD COLUMN vat_cents INTEGER NOT NULL DEFAULT 0")),
    ("orders", "invoice_number", text("ALTER TABLE orders ADD COLUMN invoice_number INTEGER")),
    ("orders", "invoice_date", text("ALTER TABLE orders ADD COLUMN invoice_date TIMESTAMP WITH TIME ZONE")),
    ("orders", "invoice_seller", text("ALTER TABLE orders ADD COLUMN invoice_seller JSON")),
    ("orders", "payment_ref", text("ALTER TABLE orders ADD COLUMN payment_ref VARCHAR(255) NOT NULL DEFAULT ''")),
    ("materials", "uses", text("ALTER TABLE materials ADD COLUMN uses VARCHAR(200) NOT NULL DEFAULT ''")),
    ("materials", "strength", text("ALTER TABLE materials ADD COLUMN strength VARCHAR(200) NOT NULL DEFAULT ''")),
    ("materials", "heat", text("ALTER TABLE materials ADD COLUMN heat VARCHAR(200) NOT NULL DEFAULT ''")),
    ("materials", "look", text("ALTER TABLE materials ADD COLUMN look VARCHAR(200) NOT NULL DEFAULT ''")),
    ("shop_settings", "lead_days", text("ALTER TABLE shop_settings ADD COLUMN lead_days INTEGER NOT NULL DEFAULT 3")),
    ("shop_settings", "lead_hours_per_day", text("ALTER TABLE shop_settings ADD COLUMN lead_hours_per_day INTEGER NOT NULL DEFAULT 8")),
    ("orders", "lead_days", text("ALTER TABLE orders ADD COLUMN lead_days INTEGER NOT NULL DEFAULT 0")),
    ("printer_settings", "price_tolerance", text("ALTER TABLE printer_settings ADD COLUMN price_tolerance FLOAT NOT NULL DEFAULT 15")),
    ("orders", "price_to_confirm", text("ALTER TABLE orders ADD COLUMN price_to_confirm BOOLEAN NOT NULL DEFAULT FALSE")),
    ("order_lines", "slice_status", text("ALTER TABLE order_lines ADD COLUMN slice_status VARCHAR(12) NOT NULL DEFAULT ''")),
    ("order_lines", "slice_message", text("ALTER TABLE order_lines ADD COLUMN slice_message VARCHAR(300) NOT NULL DEFAULT ''")),
    ("order_lines", "firm_unit_cents", text("ALTER TABLE order_lines ADD COLUMN firm_unit_cents INTEGER")),
    ("order_lines", "firm_total_cents", text("ALTER TABLE order_lines ADD COLUMN firm_total_cents INTEGER")),
    ("order_lines", "slice_seconds", text("ALTER TABLE order_lines ADD COLUMN slice_seconds FLOAT")),
    ("order_lines", "slice_grams", text("ALTER TABLE order_lines ADD COLUMN slice_grams FLOAT")),
    ("order_lines", "engine_version", text("ALTER TABLE order_lines ADD COLUMN engine_version VARCHAR(120) NOT NULL DEFAULT ''")),
    ("order_lines", "gcode_key", text("ALTER TABLE order_lines ADD COLUMN gcode_key VARCHAR(64) NOT NULL DEFAULT ''")),
    ("order_lines", "file_size", text("ALTER TABLE order_lines ADD COLUMN file_size INTEGER NOT NULL DEFAULT 0")),
    ("orders", "payment_open_since", text("ALTER TABLE orders ADD COLUMN payment_open_since INTEGER NOT NULL DEFAULT 0")),
    # Vide pour les commandes d'avant : payées en ligne ou à la main, on ne sait pas. Un rejeu d'un ancien
    # paiement en ligne laissera au pire une erreur de trop, jamais un double encaissement muet.
    ("orders", "payment_online_ref", text("ALTER TABLE orders ADD COLUMN payment_online_ref VARCHAR(255) NOT NULL DEFAULT ''")),
)
# Valeur à donner aux lignes existantes quand la colonne vient d'être ajoutée (:now = heure de la mise à niveau).
# Une commande en attente dont la page de paiement était déjà ouverte est protégée à partir de la mise à
# niveau : la date d'ouverture n'était pas gardée, on ne la devine pas.
ADDED_COLUMN_FILLS = {
    "orders.payment_open_since": text("UPDATE orders SET payment_open_since = :now "
                                      "WHERE status = 'pending_payment' AND payment_ref <> ''"),
}
ADDED_INDEXES = (
    text("CREATE INDEX IF NOT EXISTS ix_orders_created_at ON orders (created_at)"),
    text("CREATE INDEX IF NOT EXISTS ix_orders_tracking_token ON orders (tracking_token)"),
    # Un numéro de facture ne sert qu'une fois.
    text("CREATE UNIQUE INDEX IF NOT EXISTS ux_orders_invoice_number ON orders (invoice_number)"),
)


def upgrade_schema(engine: Engine) -> list[str]:
    """Met une base existante au niveau du code. Renvoie la liste de ce qui a été ajouté."""
    done = []
    with engine.begin() as connection:
        for table, column, statement in ADDED_COLUMNS:
            existing = {c["name"] for c in inspect(connection).get_columns(table)}
            if column not in existing:
                connection.execute(statement)
                done.append(f"{table}.{column}")
                if f"{table}.{column}" in ADDED_COLUMN_FILLS:
                    connection.execute(ADDED_COLUMN_FILLS[f"{table}.{column}"], {"now": int(time.time())})
        for statement in ADDED_INDEXES:
            connection.execute(statement)
    return done


def init_db(engine: Engine) -> sessionmaker[Session]:
    """Crée les tables manquantes, met à niveau les anciennes et pose le catalogue de départ. Idempotent."""
    Base.metadata.create_all(engine)
    upgrade_schema(engine)
    factory = sessionmaker(engine, expire_on_commit=False)
    with factory.begin() as session:
        for model, rows in SEED.items():
            if session.scalar(select(model).limit(1)) is None:
                session.add_all(model(position=i, **row) for i, row in enumerate(rows))
        if session.get(PricingRules, 1) is None:
            session.add(PricingRules(
                id=1,
                machine_hourly_cents=cents(PRICING.machine_hourly),
                setup_fee_cents=cents(PRICING.setup_fee),
                support_removal_fee_cents=cents(PRICING.support_removal_fee),
                min_unit_cents=cents(PRICING.min_unit_price),
                waste_factor=PRICING.waste_factor,
                discounts=[list(tier) for tier in PRICING.discounts],
            ))
        # Commandes d'avant le suivi : chacune reçoit son jeton de page de suivi.
        for order in session.scalars(select(Order).where(Order.tracking_token == "")):
            order.tracking_token = new_tracking_token()
        if session.get(ShopSettings, 1) is None:
            session.add(ShopSettings(id=1, **SHOP_DEFAULTS))
        if session.get(PrinterSettings, 1) is None:
            x, y, z = PRINTER.bed
            session.add(PrinterSettings(
                id=1, bed_x=x, bed_y=y, bed_z=z, line_width=PRINTER.line_width, walls=PRINTER.walls,
                avg_speed=PRINTER.avg_speed, layer_overhead=PRINTER.layer_overhead, warmup=PRINTER.warmup,
                support_density=PRINTER.support_density, time_factor=PRINTER.time_factor,
                price_tolerance=PRINTER.price_tolerance,
            ))
    return factory
