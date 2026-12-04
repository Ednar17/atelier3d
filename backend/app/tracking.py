"""Suivi des commandes : états, transitions permises, historique et e-mails au client.

Le serveur seul décide des transitions. Tant que le paiement en ligne n'est pas branché, c'est
le gérant qui passe une commande à « payée ». Chaque changement est horodaté dans `order_events`.

Les e-mails partent APRÈS la validation en base, en tâche de fond : ils ne peuvent ni faire échouer
ni ralentir l'enregistrement. Le résultat (envoyé, échec, envoi désactivé) est noté sur l'événement,
donc visible du gérant ; un échec est aussi journalisé.
"""
import logging
import secrets
import smtplib
import threading
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from .mailer import Mailer
from .models import Order, OrderEvent, ShopSettings
from .security import RateLimiter

log = logging.getLogger("atelier3d.tracking")

STATUSES = {
    "pending_payment": "En attente de paiement",
    "paid": "Payée",
    "printing": "En impression",
    "shipped": "Expédiée",
    "ready": "Prête à retirer",
    "done": "Terminée",
    "cancelled": "Annulée",
}
TRANSITIONS = {
    "pending_payment": ("paid", "cancelled"),
    "paid": ("printing", "cancelled"),
    "printing": ("shipped", "ready", "cancelled"),
    "shipped": ("done",),
    "ready": ("done",),
    "done": (),
    "cancelled": (),
}
# Phrase de l'e-mail pour chaque état atteint.
MESSAGES = {
    "pending_payment": "Nous avons bien reçu votre commande. Elle est en attente de paiement : "
                       "nous revenons vers vous pour le règlement.",
    "paid": "Votre paiement est enregistré. Votre commande va passer en fabrication.",
    "printing": "Votre commande est en cours d'impression.",
    "shipped": "Votre commande a été expédiée.",
    "ready": "Votre commande est prête : vous pouvez venir la retirer à l'atelier.",
    "done": "Votre commande est terminée. Merci pour votre confiance !",
    "cancelled": "Votre commande a été annulée. Contactez-nous si c'est une erreur.",
}


class TransitionError(Exception):
    pass


def new_tracking_token() -> str:
    """Jeton de la page de suivi : 32 caractères aléatoires, impossible à deviner ou à énumérer."""
    return secrets.token_urlsafe(24)


def record(order: Order, status: str, now: datetime | None = None) -> OrderEvent:
    """Ajoute un événement à l'historique (l'appelant valide la transaction)."""
    event = OrderEvent(status=status, at=now or datetime.now(UTC))
    order.events.append(event)
    return event


def assign_invoice(session: Session, order: Order, now: datetime) -> None:
    """Attribue le prochain numéro de facture. La ligne des réglages est verrouillée le temps de la
    transaction : deux paiements simultanés ne prennent jamais le même numéro, et une transaction
    annulée rend le sien (le compteur n'avance qu'avec la commande) : pas de trou dans la suite."""
    shop = session.get(ShopSettings, 1, with_for_update=True)
    order.invoice_number = shop.invoice_next
    shop.invoice_next += 1
    order.invoice_date = now
    order.invoice_seller = {"name": shop.seller_name, "address": shop.seller_address,
                            "siret": shop.seller_siret, "vat_number": shop.seller_vat_number}


def advance(session: Session, order: Order, status: str, tracking_number: str = "") -> OrderEvent:
    """Fait passer la commande à l'état demandé, si la transition est permise (facture à « payée »)."""
    if status not in TRANSITIONS.get(order.status, ()):
        raise TransitionError(f"Passage de « {STATUSES.get(order.status, order.status)} » à "
                              f"« {STATUSES.get(status, status)} » impossible.")
    order.status = status
    now = datetime.now(UTC)
    if status == "paid":
        assign_invoice(session, order, now)
    if status == "shipped" and tracking_number:
        order.tracking_number = tracking_number
    return record(order, status, now)


def tracking_url(base_url: str, order: Order) -> str:
    return f"{base_url.rstrip('/')}/suivi/{order.tracking_token}"


def compose(order: Order, status: str, base_url: str) -> tuple[str, str]:
    """(objet, corps) de l'e-mail. L'objet ne contient que du texte fixe et le numéro court
    (hexadécimal) : rien de ce que le client a saisi ne peut atteindre un en-tête."""
    short = order.id[:8].upper()
    subject = f"Atelier 3D - commande {short} : {STATUSES[status].lower()}"
    # Le nom d'une pièce à imprimer est saisi par le client : jamais recopié (un inconnu ferait partir son
    # texte ou son lien depuis le domaine de l'atelier). Les produits portent le nom du catalogue.
    lines = [f"  - {line.qty} x {line.name if line.type == 'product' else 'Pièce sur mesure'} ({line.details}) : "
             f"{_euros(line.total_cents)}"
             for line in sorted(order.lines, key=lambda line: line.id)]
    body = [
        "Bonjour,",
        "",
        MESSAGES[status],
    ]
    if status == "pending_payment" and order.lead_days:
        body.append(f"Délai de fabrication estimé : {order.lead_days} jours ouvrés après le paiement (estimation).")
    if status == "shipped" and order.tracking_number:
        body.append(f"Numéro de suivi du transporteur : {order.tracking_number}")
    if order.shipping_cents:
        lines.append(f"  - Envoi : {_euros(order.shipping_cents)}")
    body += [
        "",
        f"Commande {short}",
        *lines,
        f"Total : {_euros(order.total_cents)}",
        "",
        "Suivez votre commande à tout moment à cette adresse (ne la partagez pas) :",
        tracking_url(base_url, order),
        "",
        "L'équipe de l'atelier",
    ]
    return subject, "\n".join(body) + "\n"


def _euros(amount_cents: int) -> str:
    return f"{amount_cents // 100},{amount_cents % 100:02d} EUR"


def notify(session_factory: sessionmaker[Session], mailer: Mailer, event_id: int, base_url: str,
           budget: RateLimiter | None = None) -> None:
    """Tâche de fond : envoie l'e-mail d'un événement et note le résultat. Ne lève jamais.
    `budget` : plafond global d'e-mails, seulement pour la confirmation d'une commande (déclenchée par un
    inconnu). Elle est mise « en attente », puis part dans l'ordre dès que le plafond le permet. Les e-mails
    déclenchés par le gérant ou par un paiement reçu ne sont jamais retenus."""
    try:
        with session_factory() as session:
            event = session.get(OrderEvent, event_id)
            order = event.order
            if not mailer.enabled or not order.customer_email:
                event.email_status = "disabled"
            elif budget is not None:
                event.email_status = "pending"
            else:
                _send(mailer, order, event, base_url)
            session.commit()
        if budget is not None:
            release_held(session_factory, mailer, base_url, budget)
    except Exception:
        log.exception("suivi : impossible de noter le résultat de l'envoi (événement %s)", event_id)


def _send(mailer: Mailer, order: Order, event: OrderEvent, base_url: str) -> None:
    subject, body = compose(order, event.status, base_url)
    try:
        mailer.send(order.customer_email, subject, body)
        event.email_status = "sent"
    except Exception:
        log.exception("e-mail non envoyé pour la commande %s", order.id[:8])
        event.email_status = "failed"


# Un seul relevé à la fois (jamais deux fois le même e-mail) : pris sans attendre. Un fil qui le trouve pris
# rend la main aussitôt (le relevé en cours, ou le suivant dans 60 s, enverra) : aucun fil n'attend un SMTP.
_releasing = threading.Lock()
# Erreur passagère (connexion, code 4xx) : nouvel essai à chaque relevé (60 s, et après chaque commande),
# au plus MAIL_RETRIES fois et MAIL_RETRY_AGE après l'événement ; au-delà, « failed ». Essais comptés en
# mémoire (remis à zéro au redémarrage) ; la durée, elle, part de l'événement en base.
MAIL_RETRIES = 20
MAIL_RETRY_AGE = timedelta(hours=24)
_attempts: dict[int, int] = {}


def _definitive(error: Exception) -> bool:
    """Refus définitif du serveur d'e-mails : code 5xx, y compris un destinataire refusé."""
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        codes = [code for code, _ in error.recipients.values()]
    else:
        codes = [getattr(error, "smtp_code", 0)]
    return any(isinstance(code, int) and code >= 500 for code in codes)


def release_held(session_factory: sessionmaker[Session], mailer: Mailer, base_url: str, budget: RateLimiter) -> int:
    """Envoie les confirmations « pending » (en base dès la commande), de la plus ancienne à la plus récente,
    tant que le plafond global le permet. Renvoie le nombre d'e-mails partis. Appelée après chaque
    confirmation et toutes les 60 s (y compris après un redémarrage). Une confirmation dont la commande a
    changé d'état passe « skipped » : l'e-mail du nouvel état fait foi. Un échec ne consomme pas le plafond et
    ne retient jamais les suivantes : refus définitif (5xx) → « failed » ; erreur passagère → « pending »,
    nouvel essai au relevé suivant, dans les bornes MAIL_RETRIES et MAIL_RETRY_AGE, puis « failed »."""
    if not mailer.enabled or not _releasing.acquire(blocking=False):
        return 0
    sent, after = 0, 0
    try:
        while True:
            with session_factory() as session:
                event = session.scalars(select(OrderEvent).where(OrderEvent.email_status == "pending",
                                                                 OrderEvent.id > after)
                                        .order_by(OrderEvent.id).limit(1)).first()
                if event is None:
                    return sent
                order = event.order
                if order.status != event.status:
                    event.email_status = "skipped"
                    session.commit()
                    continue
                if budget.full("tous"):
                    log.warning("plafond global de %d e-mails par heure atteint (MAIL_LIMIT_PER_HOUR) : confirmation(s) "
                                "en attente, envoyée(s) dès que possible", budget.max_requests)
                    return sent
                subject, body = compose(order, event.status, base_url)
                after = event.id
                try:
                    mailer.send(order.customer_email, subject, body)
                except Exception as error:
                    tries = _attempts[event.id] = _attempts.get(event.id, 0) + 1
                    age = datetime.now(UTC) - event.at.replace(tzinfo=event.at.tzinfo or UTC)
                    if _definitive(error) or tries >= MAIL_RETRIES or age >= MAIL_RETRY_AGE:
                        log.exception("confirmation de la commande %s non envoyée (essai %d) : abandon, "
                                      "« failed »", order.id[:8], tries)
                        _attempts.pop(event.id)
                        event.email_status = "failed"
                        session.commit()
                    else:
                        log.exception("confirmation de la commande %s non envoyée (essai %d) : nouvel essai "
                                      "au relevé suivant", order.id[:8], tries)
                    continue
                _attempts.pop(event.id, None)
                budget.allow("tous")
                event.email_status = "sent"
                session.commit()
                sent += 1
    finally:
        _releasing.release()
