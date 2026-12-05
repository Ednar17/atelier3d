"""Configuration par variables d'environnement (aucun secret dans le code)."""
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    # PostgreSQL en production : postgresql+psycopg://utilisateur:motdepasse@hote:5432/atelier3d
    # Sans variable, une base SQLite locale permet de démarrer sans rien installer.
    database_url: str = "sqlite:///./atelier3d.db"
    # À activer uniquement derrière un répartiteur de charge qui pose X-Forwarded-*.
    trust_proxy: bool = False
    allowed_hosts: tuple[str, ...] = ("localhost", "127.0.0.1", "testserver")

    @property
    def public_https(self) -> bool:
        """Adresse publique déclarée en https (casse et espaces autour ignorés)."""
        return self.public_url.strip().lower().startswith("https://")
    static_dir: Path | None = field(default=ROOT / "frontend" / "dist" / "frontend" / "browser")
    rate_limit_per_minute: int = 300
    order_limit_per_minute: int = 10
    # Commandes par heure et par adresse IP : une seule adresse ne consomme pas à elle seule le plafond
    # global d'e-mails (20 sur 100 par défaut). Voir .env.example.
    order_limit_per_hour: int = 20
    # Durée de vie du catalogue en mémoire (et en cache HTTP). 0 : relu en base à chaque requête.
    catalog_ttl_seconds: float = 60
    # Empreinte du mot de passe administrateur (python -m app.admin_password). Vide : /admin désactivé.
    admin_password_hash: str = ""
    # Identifiant de départ de l'administrateur (il le change ensuite depuis l'écran « Compte »).
    admin_username: str = "admin"
    admin_session_hours: float = 8
    admin_login_limit_per_minute: int = 5
    # Fichiers 3D envoyés à la commande : dossier privé (jamais servi publiquement), taille maximale.
    upload_dir: Path = field(default=ROOT / "data" / "fichiers")
    upload_max_mb: float = 100
    upload_limit_per_minute: int = 30
    # Contre le remplissage du disque par des commandes jamais payées : total des fichiers d'une commande,
    # place à garder libre sur le disque (envois refusés en dessous), et durée de conservation d'une
    # commande impayée quand le paiement en ligne est actif (0 : jamais effacée).
    order_upload_max_mb: float = 300
    min_free_disk_mb: float = 2048
    unpaid_retention_days: int = 30
    # Contre l'usage du site pour inonder une boîte : confirmations par heure vers une même adresse
    # (au-delà, commande refusée en 429), et plafond global d'e-mails par heure (au-delà, la commande
    # est acceptée mais l'e-mail ne part pas, erreur journalisée). Voir .env.example.
    order_email_limit_per_hour: int = 5
    mail_limit_per_hour: int = 100
    # E-mails au client (confirmation, changements d'état). Sans hôte ni expéditeur : désactivés.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_security: str = "starttls"      # starttls, ssl ou none
    # Adresse publique du site, pour les liens des e-mails (https://mon-atelier.fr). Vide : celle de la requête.
    public_url: str = ""
    track_limit_per_minute: int = 60
    # Paiement en ligne par page hébergée. Sans les deux clés : désactivé (paiement hors ligne).
    payment_provider: str = "stripe"
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    # Service de tranchage (conteneur séparé, réseau interne). Vide : pas de prix ferme, estimation seule.
    slicer_url: str = ""
    slicer_concurrency: int = 1
    slicer_timeout: float = 600


def load_settings() -> Settings:
    env = os.environ
    defaults = Settings()
    return Settings(
        database_url=env.get("DATABASE_URL", defaults.database_url),
        trust_proxy=env.get("TRUST_PROXY") == "1",
        allowed_hosts=tuple(h.strip() for h in env["ALLOWED_HOSTS"].split(",") if h.strip())
        if env.get("ALLOWED_HOSTS") else defaults.allowed_hosts,
        static_dir=Path(env["STATIC_DIR"]) if env.get("STATIC_DIR") else defaults.static_dir,
        rate_limit_per_minute=int(env.get("RATE_LIMIT_PER_MINUTE", defaults.rate_limit_per_minute)),
        order_limit_per_minute=int(env.get("ORDER_LIMIT_PER_MINUTE", defaults.order_limit_per_minute)),
        order_limit_per_hour=int(env.get("ORDER_LIMIT_PER_HOUR", defaults.order_limit_per_hour)),
        catalog_ttl_seconds=max(0.0, float(env.get("CATALOG_TTL_SECONDS", defaults.catalog_ttl_seconds))),
        admin_password_hash=env.get("ADMIN_PASSWORD_HASH", "").strip(),
        admin_username=env.get("ADMIN_USERNAME", "").strip() or defaults.admin_username,
        admin_session_hours=float(env.get("ADMIN_SESSION_HOURS", defaults.admin_session_hours)),
        admin_login_limit_per_minute=int(env.get("ADMIN_LOGIN_LIMIT_PER_MINUTE", defaults.admin_login_limit_per_minute)),
        upload_dir=Path(env["UPLOAD_DIR"]) if env.get("UPLOAD_DIR") else defaults.upload_dir,
        upload_max_mb=float(env.get("UPLOAD_MAX_MB", defaults.upload_max_mb)),
        upload_limit_per_minute=int(env.get("UPLOAD_LIMIT_PER_MINUTE", defaults.upload_limit_per_minute)),
        order_upload_max_mb=float(env.get("ORDER_UPLOAD_MAX_MB", defaults.order_upload_max_mb)),
        min_free_disk_mb=float(env.get("MIN_FREE_DISK_MB", defaults.min_free_disk_mb)),
        unpaid_retention_days=int(env.get("UNPAID_RETENTION_DAYS", defaults.unpaid_retention_days)),
        order_email_limit_per_hour=int(env.get("ORDER_EMAIL_LIMIT_PER_HOUR", defaults.order_email_limit_per_hour)),
        mail_limit_per_hour=int(env.get("MAIL_LIMIT_PER_HOUR", defaults.mail_limit_per_hour)),
        smtp_host=env.get("SMTP_HOST", "").strip(),
        smtp_port=int(env.get("SMTP_PORT", defaults.smtp_port)),
        smtp_user=env.get("SMTP_USER", "").strip(),
        smtp_password=env.get("SMTP_PASSWORD", ""),
        smtp_from=env.get("SMTP_FROM", "").strip(),
        smtp_security=security if (security := env.get("SMTP_SECURITY", "").strip().lower()) in ("ssl", "none")
        else defaults.smtp_security,
        public_url=env.get("PUBLIC_URL", "").strip(),
        track_limit_per_minute=int(env.get("TRACK_LIMIT_PER_MINUTE", defaults.track_limit_per_minute)),
        payment_provider=env.get("PAYMENT_PROVIDER", "").strip().lower() or defaults.payment_provider,
        stripe_secret_key=env.get("STRIPE_SECRET_KEY", "").strip(),
        stripe_webhook_secret=env.get("STRIPE_WEBHOOK_SECRET", "").strip(),
        slicer_url=env.get("SLICER_URL", "").strip(),
        slicer_concurrency=max(1, int(env.get("SLICER_CONCURRENCY", defaults.slicer_concurrency))),
        slicer_timeout=float(env.get("SLICER_TIMEOUT", defaults.slicer_timeout)),
    )
