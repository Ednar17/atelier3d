"""Paiement en ligne par une page hébergée chez le prestataire. Le site ne voit jamais de carte.

Principes :
- le montant est celui que le serveur a enregistré pour la commande, jamais une valeur du navigateur ;
- la commande ne passe à « payée » que sur notification (webhook) signée et vérifiée, jamais sur la
  foi d'un retour du navigateur ; une notification rejouée ne change rien (idempotence) ;
- le prestataire est isolé derrière `PaymentProvider` : en changer = écrire une autre classe.

Stripe Checkout est appelé par simple HTTP (aucune bibliothèque ajoutée). Sans clés, le paiement en
ligne est désactivé et la commande se règle hors ligne, le gérant la marquant « payée ».

`SimulatedProvider` n'existe que pour les tests de bout en bout (PAYMENT_PROVIDER=simulation) :
il signe lui-même ses notifications avec une clé tirée au démarrage. Jamais à activer en production.
"""
import hashlib
import hmac
import json
import secrets
import time
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol


class PaymentError(Exception):
    """Notification illisible, mal signée ou périmée, ou prestataire injoignable."""


@dataclass(frozen=True)
class Checkout:
    url: str            # page de paiement hébergée, où envoyer le client
    reference: str      # identifiant de la session chez le prestataire


@dataclass(frozen=True)
class PaymentEvent:
    order_id: str
    paid: bool
    amount_cents: int
    reference: str


class PaymentProvider(Protocol):
    """create_checkout : page de paiement hébergée au montant donné ; parse_webhook : vérifie la
    signature et renvoie l'événement utile, ou None s'il ne concerne pas un paiement."""
    name: str

    def create_checkout(self, *, order_id: str, amount_cents: int, currency: str, description: str,
                        email: str, success_url: str, cancel_url: str) -> Checkout: ...

    def parse_webhook(self, payload: bytes, headers: Mapping[str, str]) -> PaymentEvent | None: ...


def _sign(secret: str, timestamp: str, payload: bytes) -> str:
    return hmac.new(secret.encode(), timestamp.encode() + b"." + payload, hashlib.sha256).hexdigest()


def verify_stripe_signature(payload: bytes, header: str, secret: str, now: float, tolerance: int = 300) -> None:
    """Vérifie l'en-tête Stripe-Signature (t=…,v1=…) : HMAC-SHA256 de « t.corps », âge borné."""
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    timestamp, signature = parts.get("t", ""), parts.get("v1", "")
    if not timestamp.isdigit() or not signature:
        raise PaymentError("signature absente")
    if abs(now - int(timestamp)) > tolerance:
        raise PaymentError("notification périmée")
    if not hmac.compare_digest(_sign(secret, timestamp, payload), signature):
        raise PaymentError("signature invalide")


def _event_from(payload: bytes) -> PaymentEvent | None:
    try:
        event = json.loads(payload)
        if event.get("type") not in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            return None
        session = event["data"]["object"]
        return PaymentEvent(order_id=str(session["client_reference_id"]), paid=session.get("payment_status") == "paid",
                            amount_cents=int(session["amount_total"]), reference=str(session["id"]))
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise PaymentError("notification illisible") from error


class StripeProvider:
    name = "stripe"
    API = "https://api.stripe.com/v1/checkout/sessions"

    def __init__(self, secret_key: str, webhook_secret: str, opener: Callable = urllib.request.urlopen,
                 clock: Callable[[], float] = time.time):
        self._key, self._webhook_secret, self._open, self._clock = secret_key, webhook_secret, opener, clock

    def create_checkout(self, *, order_id, amount_cents, currency, description, email, success_url, cancel_url) -> Checkout:
        form = urllib.parse.urlencode({
            "mode": "payment",
            "client_reference_id": order_id,
            "customer_email": email,
            "success_url": success_url,
            "cancel_url": cancel_url,
            "line_items[0][quantity]": "1",
            "line_items[0][price_data][currency]": currency.lower(),
            "line_items[0][price_data][unit_amount]": str(amount_cents),
            "line_items[0][price_data][product_data][name]": description,
            "metadata[order_id]": order_id,
        }).encode()
        # Adresse fixe en https (constante API) : aucun schéma ni hôte venant de l'extérieur.
        request = urllib.request.Request(self.API, data=form, method="POST", headers={  # noqa: S310
            "Authorization": f"Bearer {self._key}", "Content-Type": "application/x-www-form-urlencoded",
            # Une commande = une session : un double clic ne crée pas deux paiements.
            "Idempotency-Key": f"checkout-{order_id}-{amount_cents}",
        })
        try:
            with self._open(request, timeout=15) as response:
                data = json.loads(response.read())
            return Checkout(url=str(data["url"]), reference=str(data["id"]))
        except Exception as error:
            raise PaymentError("prestataire de paiement injoignable") from error

    def parse_webhook(self, payload: bytes, headers: Mapping[str, str]) -> PaymentEvent | None:
        verify_stripe_signature(payload, headers.get("stripe-signature", ""), self._webhook_secret, self._clock())
        return _event_from(payload)


class SimulatedProvider:
    """Prestataire factice pour les tests de bout en bout : même format et même signature que Stripe."""
    name = "simulation"

    def __init__(self, clock: Callable[[], float] = time.time):
        self.secret, self._clock = secrets.token_hex(32), clock
        self.sessions: dict[str, tuple[str, int, str]] = {}   # référence → (commande, montant, retour)

    def create_checkout(self, *, order_id, amount_cents, currency, description, email, success_url, cancel_url) -> Checkout:
        reference = "sim_" + secrets.token_hex(12)
        self.sessions[reference] = (order_id, amount_cents, success_url)
        return Checkout(url=f"/api/payments/simulation/{reference}", reference=reference)

    def signed_completion(self, reference: str) -> tuple[bytes, dict[str, str]]:
        order_id, amount, _ = self.sessions[reference]
        payload = json.dumps({"type": "checkout.session.completed", "data": {"object": {
            "id": reference, "client_reference_id": order_id, "payment_status": "paid", "amount_total": amount}}}).encode()
        timestamp = str(int(self._clock()))
        return payload, {"stripe-signature": f"t={timestamp},v1={_sign(self.secret, timestamp, payload)}"}

    def parse_webhook(self, payload: bytes, headers: Mapping[str, str]) -> PaymentEvent | None:
        verify_stripe_signature(payload, headers.get("stripe-signature", ""), self.secret, self._clock())
        return _event_from(payload)


def make_provider(name: str, secret_key: str, webhook_secret: str) -> PaymentProvider | None:
    """Prestataire configuré, ou None : paiement en ligne désactivé."""
    if name == "simulation":
        return SimulatedProvider()
    if name == "stripe" and secret_key and webhook_secret:
        return StripeProvider(secret_key, webhook_secret)
    return None
