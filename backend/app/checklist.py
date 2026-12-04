"""Liste de contrôle avant l'ouverture au public, calculée à partir de l'état réel du site.

Aucun point ne se coche à la main : chacun est vérifié à chaque affichage.
"""
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import SEED
from .models import BackupStatus, PricingRules, Product, ShopSettings, SiteContent
from .pricing import cents
from .workshop import PRICING

BACKUP_MAX_AGE = timedelta(hours=36)     # une sauvegarde par nuit : au-delà, quelque chose ne va pas


@dataclass(frozen=True)
class Check:
    id: str
    label: str
    ok: bool
    detail: str


def _aware(moment: datetime) -> datetime:
    # SQLite rend des dates sans fuseau ; elles sont écrites en UTC.
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def examples_left(session: Session) -> list[str]:
    """Ce qui reste des données d'exemple : produits de départ inchangés, tarifs de départ."""
    left = []
    seed = {row["id"]: row for row in SEED[Product]}
    for product in session.scalars(select(Product).where(Product.id.in_(seed), Product.active.is_(True))):
        if (product.name, product.price_cents) == (seed[product.id]["name"], seed[product.id]["price_cents"]):
            left.append(f"produit « {product.name} »")
    rules = session.get(PricingRules, 1)
    if (rules.machine_hourly_cents, rules.setup_fee_cents, rules.min_unit_cents) == (
            cents(PRICING.machine_hourly), cents(PRICING.setup_fee), cents(PRICING.min_unit_price)):
        left.append("tarifs de départ")
    return left


def _slicing_check(payment: str, slicing: bool) -> Check:
    # Sans trancheur, une pièce sur mesure n'est jamais payable en ligne (son prix n'est pas vérifié).
    if slicing:
        detail = "Trancheur configuré : pièces sur mesure payables en ligne après vérification de leur prix."
    elif payment:
        detail = ("Paiement en ligne actif sans trancheur : les pièces sur mesure ne sont pas payables en ligne, "
                  "l'atelier confirme leur prix (SLICER_URL du fichier .env).")
    else:
        detail = ("Sans objet : paiement hors ligne, aucun prix n'est vérifié par le serveur ; l'atelier confirme "
                  "le prix des pièces sur mesure avec le client.")
    # Le libellé dit la règle tenue (rien n'est encaissé en ligne sur un prix non vérifié), pas « prix vérifié ».
    return Check("tranchage", "Pièces sur mesure : rien d'encaissé en ligne sans prix vérifié par le trancheur",
                 slicing or not payment, detail)


def checklist(session: Session, *, provisional: bool, https: bool, mail: bool, payment: str,
              slicing: bool = False, now: datetime | None = None, proxy_missing: bool = False) -> list[Check]:
    now = now or datetime.now(UTC)
    texts = {row.key: row.value.strip() for row in session.scalars(select(SiteContent))}
    missing_pages = [label for key, label in (("legal_mentions", "mentions légales"), ("cgv", "CGV"),
                                              ("privacy", "confidentialité")) if not texts.get(key)]
    shop = session.get(ShopSettings, 1)
    examples = examples_left(session)
    backup = session.get(BackupStatus, 1)
    if backup is None or backup.last_success is None:
        backup_ok, backup_detail = False, "Aucune sauvegarde réussie enregistrée."
    else:
        last = _aware(backup.last_success)
        backup_ok = now - last <= BACKUP_MAX_AGE
        backup_detail = f"Dernière sauvegarde réussie : {last:%d/%m/%Y %H:%M} (UTC)."
    if backup is not None and backup.last_error:
        backup_ok, backup_detail = False, f"{backup_detail} Dernier échec : {backup.last_error}"
    return [
        Check("identifiants", "Identifiants de départ remplacés", not provisional,
              "Onglet Compte." if provisional else "Identifiants personnels en place."),
        Check("https", "Site servi en HTTPS", https and not proxy_missing,
              "Adresse publique en https mais proxy non déclaré : ajoutez TRUST_PROXY=1 au fichier .env." if proxy_missing
              else "Connexion chiffrée." if https else "Indiquez votre nom de domaine au script d'installation (proxy HTTPS)."),
        Check("pages-legales", "Pages légales rédigées", not missing_pages,
              "À rédiger (onglet Vitrine) : " + ", ".join(missing_pages) + "." if missing_pages else "Les trois pages sont rédigées."),
        Check("vendeur", "Coordonnées du vendeur pour les factures", bool(shop.seller_name and shop.seller_siret),
              "Raison sociale et SIRET renseignés." if shop.seller_name and shop.seller_siret else "Onglet Vente : raison sociale et SIRET."),
        Check("exemples", "Tarifs et produits d'exemple remplacés", not examples,
              "Encore en place : " + ", ".join(examples) + "." if examples else "Aucune donnée d'exemple restante."),
        Check("sauvegarde", "Sauvegarde récente", backup_ok, backup_detail),
        Check("e-mail", "Envoi d'e-mails configuré", mail, "Serveur SMTP en place." if mail else "Variables SMTP_* du fichier .env."),
        Check("paiement", "Paiement en ligne configuré", payment == "stripe",
              "Stripe configuré." if payment == "stripe" else "Clés STRIPE_* du fichier .env (sinon paiement hors ligne)."),
        _slicing_check(payment, slicing),
    ]
