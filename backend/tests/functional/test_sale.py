"""Livraison, TVA, facture et paiement en ligne (prestataire simulé : aucun appel réel)."""
import io
import json
import time

import pytest
from sqlalchemy.orm import Session

from app.models import Order, ShopSettings
from app.payments import (Checkout, PaymentError, SimulatedProvider, StripeProvider, _sign, make_provider,
                          verify_stripe_signature)
from app.shop import FRANCHISE_MENTION, invoice_label, shipping_fee, vat_breakdown
from tests.conftest import CONTACT, make_client
from tests.functional.test_admin import PASSWORD, admin_client

ADDRESS = {"name": "Camille Martin", "line1": "12 rue des Lilas", "line2": "Bât. B", "postcode": "75011",
           "city": "Paris", "country": "FR"}
SHOP = {"pickupEnabled": True, "shippingEnabled": True, "shippingFlatCents": 1490,
        "shippingTiers": [{"maxGrams": 1000, "priceCents": 690}, {"maxGrams": 3000, "priceCents": 990}],
        "freeShippingOverCents": 0, "vatMode": "franchise", "vatRate": 20, "sellerName": "Atelier Exemple",
        "sellerAddress": "1 place du Marché\n69000 Lyon", "sellerSiret": "12345678900011", "sellerVatNumber": "",
        "leadDays": 3, "leadHoursPerDay": 8}


@pytest.fixture
def admin():
    client = admin_client(payment_provider="simulation")
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    return client


def shop(client, **change):
    r = client.put("/api/admin/shop", json={**SHOP, **change})
    assert r.status_code == 200, r.text
    return r.json()


def order(client, *items, delivery=None):
    body = {"contact": CONTACT, "items": list(items), **({"delivery": delivery} if delivery else {})}
    r = client.post("/api/orders", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def quote(client, *items, mode=None):
    return client.post("/api/orders/quote", json={"items": list(items), **({"delivery": {"mode": mode}} if mode else {})})


def db_order(client, order_id):
    with Session(client.app.state.engine) as s:
        return s.get(Order, order_id)


# ── Règles pures ───────────────────────────────────────────────────────────
TIERS = [[3000, 990], [1000, 690]]


@pytest.mark.parametrize("mode, grams, items, expected", [
    ("pickup", 500, 1000, 0), ("shipping", 0, 1000, 690), ("shipping", 1000, 1000, 690), ("shipping", 1001, 1000, 990),
    ("shipping", 3001, 1000, 1490), ("shipping", 500, 5000, 0), ("shipping", 500, 4999, 690),
])
def test_frais_d_envoi(mode, grams, items, expected):
    assert shipping_fee(mode, grams, items, flat_cents=1490, tiers=TIERS, free_over_cents=5000) == expected


def test_forfait_sans_tranche_et_jamais_gratuit_a_zero():
    assert shipping_fee("shipping", 10, 10**6, flat_cents=800, tiers=[], free_over_cents=0) == 800


@pytest.mark.parametrize("ttc, rate, ht, vat", [
    (1200, 20, 1000, 200), (1000, 20, 833, 167), (999, 20, 833, 166), (1, 20, 1, 0), (0, 20, 0, 0),
    (1055, 5.5, 1000, 55), (2390, 10, 2173, 217),
])
def test_tva_sur_un_montant_ttc(ttc, rate, ht, vat):
    v = vat_breakdown(ttc, "rate", rate)
    assert (v.ht_cents, v.vat_cents, v.ttc_cents, v.mention) == (ht, vat, ttc, "")


def test_ht_plus_tva_egale_toujours_ttc():
    for ttc in range(0, 20_000, 7):
        for rate in (2.1, 5.5, 10, 20):
            v = vat_breakdown(ttc, "rate", rate)
            assert v.ht_cents + v.vat_cents == ttc and v.vat_cents >= 0


def test_franchise_en_base():
    v = vat_breakdown(1234, "franchise", 20)
    assert (v.mode, v.rate, v.ht_cents, v.vat_cents, v.mention) == ("franchise", 0, 1234, 0, FRANCHISE_MENTION)
    assert vat_breakdown(1234, "rate", 0).mode == "franchise"


def test_numero_de_facture():
    assert invoice_label(42, 2026) == "F2026-000042"


# ── Livraison ──────────────────────────────────────────────────────────────
def test_retrait_gratuit_et_envoi_selon_le_poids(client, product_item, print_item):
    pickup = quote(client, product_item).json()
    assert (pickup["deliveryMode"], pickup["shippingCents"], pickup["totalCents"]) == ("pickup", 0, pickup["itemsCents"])
    sent = quote(client, product_item, mode="shipping").json()
    assert sent["weightGrams"] == 200 and sent["shippingCents"] == 690        # 2 crochets de 100 g
    assert sent["totalCents"] == sent["itemsCents"] + 690
    heavy = quote(client, {**product_item, "qty": 40}, mode="shipping").json()
    assert heavy["weightGrams"] == 4000 and heavy["shippingCents"] == 1490      # au-delà des tranches : forfait
    printed = quote(client, print_item, mode="shipping").json()
    assert printed["weightGrams"] > 0


def test_le_navigateur_ne_peut_pas_imposer_les_frais(client, product_item):
    r = client.post("/api/orders/quote", json={"items": [product_item], "delivery": {"mode": "shipping", "shippingCents": 0}})
    assert r.status_code == 422


def test_un_envoi_exige_une_adresse(client, product_item):
    r = client.post("/api/orders", json={"contact": CONTACT, "items": [product_item], "delivery": {"mode": "shipping"}})
    assert r.status_code == 422
    for bad in ({**ADDRESS, "postcode": "<b>"}, {**ADDRESS, "country": "France"}, {**ADDRESS, "name": "   "}):
        r = client.post("/api/orders", json={"contact": CONTACT, "items": [product_item],
                                             "delivery": {"mode": "shipping", "address": bad}})
        assert r.status_code == 422


def test_l_adresse_est_gardee_pour_l_envoi_seulement(admin, product_item):
    sent = order(admin, product_item, delivery={"mode": "shipping", "address": {**ADDRESS, "city": " Paris\x07 "}})
    kept = db_order(admin, sent["id"])
    assert (kept.delivery_mode, kept.ship_name, kept.ship_address, kept.ship_postcode, kept.ship_city) == (
        "shipping", "Camille Martin", "12 rue des Lilas\nBât. B", "75011", "Paris")
    assert kept.shipping_cents == 690 and kept.total_cents == sent["totalCents"]
    picked = order(admin, product_item, delivery={"mode": "pickup", "address": ADDRESS})
    assert db_order(admin, picked["id"]).ship_address == ""                     # un retrait ne garde rien
    listed = admin.get("/api/admin/orders").json()["orders"]
    assert {o["id"]: o["shipCity"] for o in listed}[sent["id"]] == "Paris"
    tracking = admin.get(f"/api/track/{sent['trackingToken']}")
    assert "Lilas" not in tracking.text and tracking.json()["shippingCents"] == 690
    assert admin.delete(f"/api/admin/orders/{sent['id']}").status_code == 204
    assert db_order(admin, sent["id"]) is None                                  # effacée avec la commande


def test_mode_de_livraison_desactive(admin, product_item):
    shop(admin, pickupEnabled=False)
    r = quote(admin, product_item, mode="pickup")
    assert r.status_code == 422 and r.json()["field"] == "delivery.mode"
    assert quote(admin, product_item).json()["deliveryMode"] == "shipping"      # par défaut : le seul proposé
    shop(admin, shippingEnabled=False)
    assert quote(admin, product_item, mode="shipping").status_code == 422
    assert quote(admin, product_item).json()["deliveryMode"] == "pickup"


def test_frais_regles_par_le_gerant_et_gratuite(admin, product_item):
    shop(admin, shippingTiers=[], shippingFlatCents=500, freeShippingOverCents=1000)
    assert quote(admin, product_item, mode="shipping").json()["shippingCents"] == 500     # 9,80 € < 10 €
    assert quote(admin, {**product_item, "qty": 3}, mode="shipping").json()["shippingCents"] == 0
    assert admin.get("/api/config").json()["sale"]["freeShippingOverCents"] == 1000


# ── TVA ────────────────────────────────────────────────────────────────────
def test_tva_au_taux_regle_sur_le_total_frais_compris(admin, product_item):
    franchise = quote(admin, product_item).json()["vat"]
    assert franchise == {"mode": "franchise", "rate": 0, "htCents": 980, "vatCents": 0, "ttcCents": 980,
                         "mention": FRANCHISE_MENTION}
    shop(admin, vatMode="rate", vatRate=20)
    assert admin.get("/api/config").json()["sale"]["vatMode"] == "rate"
    vat = quote(admin, product_item, mode="shipping").json()["vat"]
    assert vat == {"mode": "rate", "rate": 20, "htCents": 1392, "vatCents": 278, "ttcCents": 1670, "mention": ""}
    placed = order(admin, product_item, delivery={"mode": "shipping", "address": ADDRESS})
    stored = db_order(admin, placed["id"])
    assert (stored.vat_mode, stored.vat_rate, stored.vat_cents) == ("rate", 20, 278)


# ── Réglages de vente ──────────────────────────────────────────────────────
def test_reglages_de_vente_lus_et_modifies(admin):
    state = admin.get("/api/admin/state").json()["shop"]
    assert state["vatMode"] == "franchise" and state["invoiceNext"] == 1 and state["sellerName"] == ""
    assert state["paymentEnabled"] is True and state["paymentProvider"] == "simulation"
    out = shop(admin, shippingTiers=[{"maxGrams": 5000, "priceCents": 1200}, {"maxGrams": 500, "priceCents": 500}])
    assert out["shippingTiers"] == [[500, 500], [5000, 1200]]                    # triées


@pytest.mark.parametrize("change", [
    {"pickupEnabled": False, "shippingEnabled": False}, {"vatMode": "rate", "vatRate": 0}, {"vatRate": 31},
    {"vatMode": "autre"}, {"sellerSiret": "123"}, {"sellerVatNumber": "fr123"}, {"invoiceNext": 1},
    {"shippingTiers": [{"maxGrams": 500, "priceCents": 1}, {"maxGrams": 500, "priceCents": 2}]},
    {"shippingTiers": [{"maxGrams": 0, "priceCents": 1}]}, {"shippingFlatCents": -1}, {"sellerName": "x" * 121},
])
def test_reglages_de_vente_invalides(admin, change):
    before = admin.get("/api/admin/state").json()["shop"]
    assert admin.put("/api/admin/shop", json={**SHOP, **change}).status_code == 422
    assert admin.get("/api/admin/state").json()["shop"] == before


def test_poids_des_produits_reglable(admin):
    body = {"name": "Lampe", "category": "Déco", "priceCents": 2400, "weightGrams": 650}
    assert admin.put("/api/admin/products/lampe-lourde", json=body).json()["weightGrams"] == 650
    assert admin.put("/api/admin/products/lampe-lourde", json={**body, "weightGrams": -1}).status_code == 422


# ── Facture ────────────────────────────────────────────────────────────────
def pay_by_admin(client, placed):
    r = client.put(f"/api/admin/orders/{placed['id']}/status", json={"status": "paid"})
    assert r.status_code == 200
    return r.json()


def test_facture_numerotee_au_paiement_sans_trou(admin, product_item, monkeypatch):
    shop(admin)
    first, second, third = (order(admin, product_item) for _ in range(3))
    assert admin.get(f"/api/invoice/{first['trackingToken']}").status_code == 404      # pas encore payée
    assert admin.get(f"/api/track/{first['trackingToken']}").json()["invoice"] is False
    assert pay_by_admin(admin, second)["invoiceNumber"] == 1

    def failing_commit(self):
        raise RuntimeError("base injoignable")

    monkeypatch.setattr(Session, "commit", failing_commit)
    assert admin.put(f"/api/admin/orders/{first['id']}/status", json={"status": "paid"}).status_code == 500
    monkeypatch.undo()
    assert pay_by_admin(admin, third)["invoiceNumber"] == 2                     # le numéro raté a été rendu
    assert pay_by_admin(admin, first)["invoiceNumber"] == 3
    assert admin.get("/api/admin/state").json()["shop"]["invoiceNext"] == 4

    invoice = admin.get(f"/api/invoice/{second['trackingToken']}").json()
    year = time.gmtime().tm_year
    assert invoice["number"] == f"F{year}-000001" and invoice["order"] == second["id"][:8].upper()
    assert invoice["seller"] == {"name": "Atelier Exemple", "address": "1 place du Marché\n69000 Lyon",
                                 "siret": "12345678900011", "vatNumber": ""}
    assert invoice["customer"]["name"] == CONTACT["name"] and CONTACT["email"] not in json.dumps(invoice)
    assert invoice["vat"]["mention"] == FRANCHISE_MENTION and invoice["totalCents"] == 980
    assert admin.get(f"/api/track/{second['trackingToken']}").json()["invoice"] is True

    shop(admin, sellerName="Nouveau nom")                                      # la facture émise ne change pas
    assert admin.get(f"/api/invoice/{second['trackingToken']}").json()["seller"]["name"] == "Atelier Exemple"


def test_facture_avec_tva_et_adresse(admin, product_item):
    shop(admin, vatMode="rate", vatRate=20)
    placed = order(admin, product_item, delivery={"mode": "shipping", "address": ADDRESS})
    pay_by_admin(admin, placed)
    invoice = admin.get(f"/api/invoice/{placed['trackingToken']}").json()
    assert invoice["customer"] == {"name": "Camille Martin", "address": "12 rue des Lilas\nBât. B\n75011 Paris\nFR",
                                   "siret": "", "vatNumber": ""}
    assert invoice["vat"] == {"mode": "rate", "rate": 20, "htCents": 1392, "vatCents": 278, "ttcCents": 1670, "mention": ""}
    assert invoice["shippingCents"] == 690


def test_facture_inconnue(client):
    assert client.get("/api/invoice/jeton-inconnu-000000000000").status_code == 404


# ── Paiement en ligne ──────────────────────────────────────────────────────
def test_sans_cles_le_paiement_en_ligne_est_desactive(product_item):
    client = make_client()
    placed = order(client, product_item)
    assert client.get("/api/config").json()["sale"]["paymentEnabled"] is False
    assert client.get(f"/api/track/{placed['trackingToken']}").json()["canPay"] is False
    r = client.post(f"/api/orders/{placed['id']}/pay", json={"token": placed["trackingToken"]})
    assert r.status_code == 409 and "hors ligne" not in r.json()["error"]
    assert client.post("/api/payments/webhook", content=b"{}").status_code == 404
    assert client.get("/api/payments/simulation/sim_" + "0" * 24).status_code == 404


def test_paiement_simule_de_bout_en_bout(admin, product_item):
    placed = order(admin, product_item)
    assert admin.get(f"/api/track/{placed['trackingToken']}").json()["canPay"] is True
    r = admin.post(f"/api/orders/{placed['id']}/pay", json={"token": placed["trackingToken"]})
    assert r.status_code == 200
    url = r.json()["url"]
    provider = admin.app.state.payments
    reference = url.rsplit("/", 1)[-1]
    assert provider.sessions[reference][:2] == (placed["id"], placed["totalCents"])     # montant du serveur
    back = admin.get(url, follow_redirects=False)
    assert back.status_code == 303 and back.headers["location"].endswith(f"/suivi/{placed['trackingToken']}?paiement=ok")
    with Session(admin.app.state.engine) as s:
        stored = s.get(Order, placed["id"])
        assert stored.status == "paid" and stored.invoice_number == 1 and stored.payment_ref == reference
        assert [e.status for e in stored.events] == ["pending_payment", "paid"]
    again = admin.post(f"/api/orders/{placed['id']}/pay", json={"token": placed["trackingToken"]})
    assert again.status_code == 409                                             # déjà payée
    admin.get(url, follow_redirects=False)                                      # rejouée : rien ne change
    assert db_order(admin, placed["id"]).invoice_number == 1
    assert admin.get("/api/admin/state").json()["shop"]["invoiceNext"] == 2


def test_payer_exige_le_jeton_de_la_commande(admin, product_item):
    placed = order(admin, product_item)
    assert admin.post(f"/api/orders/{placed['id']}/pay", json={"token": "x" * 32}).status_code == 404
    unknown = "00000000-0000-4000-8000-000000000000"
    assert admin.post(f"/api/orders/{unknown}/pay", json={"token": placed["trackingToken"]}).status_code == 404
    assert admin.post(f"/api/orders/{placed['id']}/pay", json={"token": placed["trackingToken"], "amount": 1}).status_code == 422


def test_prestataire_injoignable(admin, product_item, monkeypatch):
    placed = order(admin, product_item)

    def down(**_):
        raise PaymentError("injoignable")

    monkeypatch.setattr(admin.app.state.payments, "create_checkout", down)
    r = admin.post(f"/api/orders/{placed['id']}/pay", json={"token": placed["trackingToken"]})
    assert r.status_code == 502 and db_order(admin, placed["id"]).status == "pending_payment"


def signed(provider, body: dict, secret=None, at=None):
    payload = json.dumps(body).encode()
    timestamp = str(int(at if at is not None else time.time()))
    return payload, {"stripe-signature": f"t={timestamp},v1={_sign(secret or provider.secret, timestamp, payload)}",
                     "content-type": "application/json"}


def completed(order_id, amount, status="paid", kind="checkout.session.completed"):
    return {"type": kind, "data": {"object": {"id": "cs_test", "client_reference_id": order_id,
                                              "payment_status": status, "amount_total": amount}}}


def test_webhook_signe_seulement(admin, product_item):
    placed = order(admin, product_item)
    provider = admin.app.state.payments
    body = completed(placed["id"], placed["totalCents"])
    for payload, headers in (signed(provider, body, secret="mauvaise-cle"), signed(provider, body, at=time.time() - 3600),
                             (json.dumps(body).encode(), {})):
        assert admin.post("/api/payments/webhook", content=payload, headers=headers).status_code == 400
    assert db_order(admin, placed["id"]).status == "pending_payment"
    payload, headers = signed(provider, body)
    assert admin.post("/api/payments/webhook", content=payload, headers=headers).json() == {"received": True}
    assert db_order(admin, placed["id"]).status == "paid"


def test_webhook_sans_effet(admin, product_item, caplog):
    placed = order(admin, product_item)
    provider = admin.app.state.payments
    for body in (completed(placed["id"], placed["totalCents"] - 1),              # montant différent
                 completed(placed["id"], placed["totalCents"], status="unpaid"),
                 completed("00000000-0000-4000-8000-000000000000", 980),
                 {"type": "payment_intent.created", "data": {"object": {}}}):
        payload, headers = signed(provider, body)
        assert admin.post("/api/payments/webhook", content=payload, headers=headers).status_code == 200
    assert db_order(admin, placed["id"]).status == "pending_payment"
    assert "montant reçu" in caplog.text
    payload, headers = signed(provider, {"type": "checkout.session.completed", "data": {}})
    assert admin.post("/api/payments/webhook", content=payload, headers=headers).status_code == 400
    admin.put(f"/api/admin/orders/{placed['id']}/status", json={"status": "cancelled"})
    payload, headers = signed(provider, completed(placed["id"], placed["totalCents"]))
    admin.post("/api/payments/webhook", content=payload, headers=headers)
    assert db_order(admin, placed["id"]).status == "cancelled"                  # une commande annulée le reste


def test_session_simulee_inconnue(admin):
    assert admin.get("/api/payments/simulation/sim_" + "0" * 24).status_code == 404


# ── Stripe (HTTP simulé) ───────────────────────────────────────────────────
class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_stripe_cree_une_session_au_montant_du_serveur():
    seen = {}

    def opener(request, timeout):
        seen.update(url=request.full_url, data=request.data.decode(), headers=dict(request.header_items()), timeout=timeout)
        return FakeResponse(json.dumps({"id": "cs_test_1", "url": "https://checkout.stripe.com/c/pay/cs_test_1"}).encode())

    provider = StripeProvider("sk_test_factice", "whsec_factice", opener=opener)
    checkout = provider.create_checkout(order_id="abc", amount_cents=1670, currency="EUR", description="Commande ABC",
                                        email="c@d.fr", success_url="https://site/ok", cancel_url="https://site/ko")
    assert checkout == Checkout(url="https://checkout.stripe.com/c/pay/cs_test_1", reference="cs_test_1")
    assert seen["url"] == "https://api.stripe.com/v1/checkout/sessions"
    assert "unit_amount%5D=1670" in seen["data"] and "currency%5D=eur" in seen["data"]
    assert "client_reference_id=abc" in seen["data"]
    assert seen["headers"]["Authorization"] == "Bearer sk_test_factice"
    assert seen["headers"]["Idempotency-key"] == "checkout-abc-1670"


def test_stripe_injoignable():
    def opener(request, timeout):
        raise OSError("réseau coupé")

    with pytest.raises(PaymentError):
        StripeProvider("sk", "wh", opener=opener).create_checkout(
            order_id="a", amount_cents=1, currency="EUR", description="d", email="e@f.fr", success_url="s", cancel_url="c")


def test_stripe_verifie_ses_notifications():
    provider = StripeProvider("sk", "whsec_test", clock=lambda: 1_000_000)
    payload = json.dumps(completed("abc", 980, kind="checkout.session.async_payment_succeeded")).encode()
    header = f"t=1000000,v1={_sign('whsec_test', '1000000', payload)}"
    event = provider.parse_webhook(payload, {"stripe-signature": header})
    assert (event.order_id, event.paid, event.amount_cents, event.reference) == ("abc", True, 980, "cs_test")
    with pytest.raises(PaymentError):
        provider.parse_webhook(payload + b" ", {"stripe-signature": header})


@pytest.mark.parametrize("header", ["", "t=abc,v1=00", "t=1000000", "v1=00"])
def test_signature_mal_formee(header):
    with pytest.raises(PaymentError):
        verify_stripe_signature(b"{}", header, "secret", now=1_000_000)


def test_choix_du_prestataire():
    assert make_provider("stripe", "", "") is None and make_provider("stripe", "sk", "") is None
    assert isinstance(make_provider("stripe", "sk", "wh"), StripeProvider)
    assert isinstance(make_provider("simulation", "", ""), SimulatedProvider)
    assert make_provider("inconnu", "sk", "wh") is None


def test_un_paiement_simule_est_signale_au_demarrage(caplog):
    make_client(payment_provider="simulation")
    assert "PAIEMENT SIMULÉ" in caplog.text


def test_la_creation_de_session_ne_change_pas_l_ordre_des_factures(admin, product_item):
    with Session(admin.app.state.engine) as s:
        assert s.get(ShopSettings, 1).invoice_next == 1


def test_payer_depuis_la_page_de_suivi(admin, product_item):
    placed = order(admin, product_item)
    r = admin.post(f"/api/track/{placed['trackingToken']}/pay", json={})
    assert r.status_code == 200 and r.json()["url"].startswith("/api/payments/simulation/sim_")
    assert admin.post("/api/track/jeton-inconnu-0000000000000/pay", json={}).status_code == 404
