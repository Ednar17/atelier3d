"""Vitrine : réalisations, délais, textes de l'atelier, pages légales, référencement.

Rien n'est inventé sur l'atelier : sans photo, la galerie est masquée ; sans texte, une page légale
affiche un gabarit clairement marqué « à compléter » ; le délai est présenté comme une estimation.
"""
import math

# Textes modifiables par le gérant (table site_content). Vides au départ.
CONTENT_KEYS = ("about", "contact_email", "contact_phone", "contact_address", "legal_mentions", "cgv", "privacy")
CONTENT_LIMITS = {"about": 2000, "contact_email": 254, "contact_phone": 40, "contact_address": 300,
                  "legal_mentions": 20000, "cgv": 20000, "privacy": 20000}

# Pages légales : adresse publique → (clé du texte, titre, rubriques du gabarit à compléter).
PAGES = {
    "mentions-legales": ("legal_mentions", "Mentions légales", (
        "Éditeur du site : raison sociale, forme juridique, capital, adresse du siège, SIRET, RCS",
        "Directeur de la publication", "Contact : e-mail et téléphone", "Hébergeur : nom, adresse, téléphone")),
    "cgv": ("cgv", "Conditions générales de vente", (
        "Objet et champ d'application", "Commande et devis", "Prix, TVA et paiement", "Fabrication et délais",
        "Livraison et retrait", "Droit de rétractation (et ses exceptions pour les pièces sur mesure)",
        "Garanties légales", "Fichiers fournis par le client et propriété intellectuelle", "Litiges et médiation")),
    "confidentialite": ("privacy", "Politique de confidentialité", (
        "Responsable du traitement", "Données collectées : e-mail, nom, adresse de livraison, fichier 3D",
        "Finalités et base légale", "Durée de conservation", "Destinataires (prestataire de paiement, transporteur)",
        "Vos droits et comment les exercer", "Cookies (le site n'en dépose que pour l'administration)")),
}

# Photos des réalisations : formats d'image courants, reconnus à leur contenu (pas à leur nom).
IMAGE_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
MAX_IMAGE_BYTES = 2 * 1024 * 1024


def image_type(data: bytes) -> str | None:
    """Type réel d'une image d'après ses premiers octets ; None si ce n'est ni JPEG, ni PNG, ni WebP."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def lead_days(base_days: int, hours_per_day: int, print_seconds: float) -> int:
    """Délai estimé en jours ouvrés : délai de base, plus un jour par tranche d'heures d'impression."""
    if hours_per_day <= 0 or print_seconds <= 0:
        return base_days
    return base_days + math.ceil(print_seconds / 3600 / hours_per_day)


def robots(base_url: str) -> str:
    return ("User-agent: *\nAllow: /\nDisallow: /admin\nDisallow: /suivi/\nDisallow: /facture/\nDisallow: /api/\n"
            f"Sitemap: {base_url}/sitemap.xml\n")


def sitemap(base_url: str) -> str:
    urls = ["/", "/boutique", *(f"/{slug}" for slug in PAGES)]
    body = "".join(f"  <url><loc>{base_url}{path}</loc></url>\n" for path in urls)
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{body}</urlset>\n'
