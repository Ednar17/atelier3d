"""Administration : authentification, droits, modification des tarifs et du catalogue."""

import pytest
from sqlalchemy import event

from app.admin_auth import COOKIE, AdminSessions, hash_password, verify_password
from tests.conftest import CONTACT, make_client

PASSWORD = "mot-de-passe-de-test-1234"       # valeur de test, jamais utilisée hors des tests
HASH = hash_password(PASSWORD)

PRICING = {"machineHourlyCents": 250, "setupFeeCents": 300, "supportRemovalFeeCents": 150,
           "minUnitCents": 500, "wasteFactor": 1.08, "discounts": [{"minQty": 5, "rate": 0.05}]}
PRINTER = {"bedX": 256, "bedY": 256, "bedZ": 256, "lineWidth": 0.42, "walls": 3, "avgSpeed": 55,
           "layerOverhead": 4, "warmup": 300, "supportDensity": 0.15, "timeFactor": 1.0, "priceTolerance": 15.0}
MATERIAL = {"name": "Nylon", "density": 1.14, "pricePerKgCents": 6000, "speedFactor": 0.8, "note": "Technique"}
PRODUCT = {"name": "Dessous de verre", "category": "Maison", "priceCents": 700, "icon": "box",
           "description": "Lot de 4.", "active": True}


def admin_client(**overrides):
    return make_client(admin_password_hash=HASH, **overrides)


@pytest.fixture
def anonymous():
    return admin_client()


@pytest.fixture
def admin():
    client = admin_client()
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    return client


# ── Empreinte et jetons ────────────────────────────────────────────────────
def test_empreinte_du_mot_de_passe():
    assert HASH.startswith("scrypt:") and PASSWORD not in HASH
    assert hash_password(PASSWORD) != HASH                     # sel aléatoire : jamais deux fois la même
    assert verify_password(PASSWORD, HASH)
    assert not verify_password(PASSWORD + "x", HASH)
    for broken in ("", "scrypt:zz:zz", "md5:00:00", "scrypt:00", "scrypt:00:"):
        assert not verify_password(PASSWORD, broken)
    assert not verify_password("x" * 2000, HASH)
    with pytest.raises(ValueError):
        hash_password("trop court")


def test_jeton_de_session_signe_et_a_duree_limitee():
    sessions = AdminSessions()
    issue_token, token_is_valid = sessions.issue, sessions.is_valid
    token = issue_token(HASH, 3600, now=1000)
    assert token_is_valid(token, HASH, now=1000 + 3599)
    assert not token_is_valid(token, HASH, now=1000 + 3601)            # expiré
    assert not token_is_valid(token, hash_password(PASSWORD), now=1001)  # mot de passe changé
    expires, nonce, signature = token.split(".")
    assert not token_is_valid(f"{int(expires) + 99999}.{nonce}.{signature}", HASH, now=1001)  # durée falsifiée
    for forged in (None, "", "a.b", "a.b.c", "1.2.3.4", "x" * 500):
        assert not token_is_valid(forged, HASH, now=1001)
    assert not token_is_valid(token, "", now=1001)
    assert not AdminSessions().is_valid(token, HASH, now=1001)       # autre processus, autre clé
    other = issue_token(HASH, 3600, now=1000)
    sessions.revoke(token, HASH, now=1001)                           # déconnexion
    sessions.revoke("x.y.z", HASH, now=1001)                         # jeton invalide : rien de retenu
    assert not token_is_valid(token, HASH, now=1001) and token_is_valid(other, HASH, now=1001)
    sessions.revoke(other, HASH, now=1000 + 3601)                    # expiré : l'aléa révoqué est oublié
    assert sessions._revoked == {}


# ── Accès ──────────────────────────────────────────────────────────────────
def test_sans_mot_de_passe_configure_l_administration_n_existe_pas(client):
    for method, path in (("get", "/api/admin/state"), ("get", "/api/admin/session"), ("get", "/api/admin/orders")):
        assert getattr(client, method)(path).status_code == 404
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 404


def test_toutes_les_routes_exigent_une_session(anonymous):
    assert anonymous.get("/api/admin/state").status_code == 401
    assert anonymous.get("/api/admin/orders").status_code == 401
    assert anonymous.get("/api/admin/session").status_code == 401
    assert anonymous.put("/api/admin/pricing", json=PRICING).status_code == 401
    assert anonymous.put("/api/admin/printer", json=PRINTER).status_code == 401
    for segment in ("materials", "qualities", "colors", "products"):
        assert anonymous.put(f"/api/admin/{segment}/x", json={}).status_code == 401
        assert anonymous.delete(f"/api/admin/{segment}/x").status_code == 401
    # Et rien n'a fuité : la réponse ne contient aucune donnée du catalogue.
    assert anonymous.get("/api/admin/state").json() == {"error": "Connexion requise."}


def test_connexion_refusee_avec_un_mauvais_mot_de_passe(anonymous):
    r = anonymous.post("/api/admin/login", json={"username": "admin", "password": "pas-le-bon-mot-de-passe"})
    assert r.status_code == 401 and "set-cookie" not in r.headers
    assert anonymous.get("/api/admin/state").status_code == 401
    assert anonymous.post("/api/admin/login", json={"username": "admin", "password": ""}).status_code == 422
    assert anonymous.post("/api/admin/login", json={"username": "admin", "password": PASSWORD, "admin": True}).status_code == 422


def test_cookie_de_session_protege(anonymous):
    r = anonymous.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    cookie = r.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api/admin" in cookie
    assert "Secure" not in cookie                                    # HTTP local
    assert PASSWORD not in cookie and HASH not in cookie
    assert anonymous.get("/api/admin/session").json() == {"authenticated": True, "username": "admin", "provisional": True}


def test_cookie_secure_derriere_un_proxy_https():
    client = admin_client(trust_proxy=True)
    r = client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}, headers={"x-forwarded-proto": "https"})
    assert "Secure" in r.headers["set-cookie"]


def test_cookie_secure_des_que_l_adresse_publique_est_en_https():
    """Décision du 4/12 : PUBLIC_URL en https suffit, même si TRUST_PROXY est oublié et la requête en http.
    Contrepartie : une connexion en http simple ne garde pas sa session (le navigateur ignore le cookie)."""
    for public_url in ("https://atelier.example.fr", "https://atelier.example.fr/"):
        client = admin_client(public_url=public_url)
        r = client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
        assert r.status_code == 204 and "Secure" in r.headers["set-cookie"]
        assert client.get("/api/admin/session").status_code == 401         # contrepartie : en http, pas de session
        client.base_url = "https://testserver"
        assert client.get("/api/admin/session").json()["authenticated"] is True
    for public_url in ("http://atelier.example.fr", ""):                       # sinon : comportement inchangé
        r = admin_client(public_url=public_url).post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
        assert r.status_code == 204 and "Secure" not in r.headers["set-cookie"]


def test_les_tentatives_de_connexion_sont_limitees():
    client = admin_client(admin_login_limit_per_minute=3)
    codes = [client.post("/api/admin/login", json={"username": "admin", "password": f"essai-numero-{i}"}).status_code for i in range(5)]
    assert codes == [401, 401, 401, 429, 429]
    # Même le bon mot de passe attend la fin de la fenêtre : la force brute est plafonnée.
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 429


def test_deconnexion(admin):
    assert admin.post("/api/admin/logout", json={}).status_code == 204
    assert admin.get("/api/admin/state").status_code == 401


def forged_from_hash(stored_hash: str) -> str:
    """Jeton signé avec une clé déduite de la seule empreinte (ce que peut faire qui lit .env ou la base)."""
    import hashlib
    import hmac
    key = hashlib.sha256(b"atelier3d-admin-session:" + stored_hash.encode()).digest()
    payload = "9999999999." + "ab" * 16
    return f"{payload}.{hmac.new(key, payload.encode(), hashlib.sha256).hexdigest()}"


def test_l_empreinte_seule_ne_fabrique_pas_de_session(anonymous):
    """Qui lit l'empreinte (.env, base, sauvegarde) ne peut pas fabriquer un jeton accepté."""
    anonymous.cookies.set(COOKIE, forged_from_hash(HASH), path="/api/admin")
    assert anonymous.get("/api/admin/session").status_code == 401


def test_apres_deconnexion_l_ancien_jeton_est_refuse(admin):
    """Un jeton volé avant la déconnexion ne rouvre pas la session."""
    token = admin.cookies.get(COOKIE)
    assert token and admin.get("/api/admin/session").status_code == 200
    assert admin.post("/api/admin/logout", json={}).status_code == 204
    admin.cookies.set(COOKIE, token, path="/api/admin")
    assert admin.get("/api/admin/session").status_code == 401


def test_un_redemarrage_ferme_les_sessions(admin):
    """Coût du mécanisme : la clé des sessions ne vit qu'en mémoire, un redémarrage déconnecte le gérant."""
    token = admin.cookies.get(COOKIE)
    restarted = admin_client()
    restarted.cookies.set(COOKIE, token, path="/api/admin")
    assert restarted.get("/api/admin/session").status_code == 401


def test_jeton_falsifie_ou_expire_refuse(anonymous):
    anonymous.cookies.set(COOKIE, "9999999999.abcd.0000", path="/api/admin")
    assert anonymous.get("/api/admin/state").status_code == 401
    anonymous.cookies.set(COOKIE, AdminSessions().issue(HASH, -10), path="/api/admin")
    assert anonymous.get("/api/admin/state").status_code == 401


def test_ecritures_refusees_depuis_un_autre_site_ou_sans_json(admin):
    pirate = {"origin": "https://pirate.example"}
    assert admin.put("/api/admin/pricing", json=PRICING, headers=pirate).status_code == 403
    assert admin.delete("/api/admin/products/crochet", headers=pirate).status_code == 403
    assert admin.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}, headers=pirate).status_code == 403
    assert admin.put("/api/admin/pricing", content="x", headers={"content-type": "text/plain"}).status_code == 415
    assert "crochet" in {p["id"] for p in admin.get("/api/admin/state").json()["products"]}


def test_reponses_d_administration_jamais_mises_en_cache(admin):
    for path in ("/api/admin/state", "/api/admin/orders", "/api/admin/session"):
        assert admin.get(path).headers["cache-control"] == "no-store"


# ── Lecture ────────────────────────────────────────────────────────────────
def test_etat_complet_avec_les_tarifs_internes(admin):
    state = admin.get("/api/admin/state").json()
    assert state["pricing"]["machineHourlyCents"] == 250 and state["pricing"]["minUnitCents"] == 500
    assert state["pricing"]["discounts"] == [{"minQty": 5, "rate": 0.05}, {"minQty": 10, "rate": 0.1}, {"minQty": 25, "rate": 0.15}]
    assert {m["id"]: m["pricePerKgCents"] for m in state["materials"]}["pla"] == 2500
    assert len(state["products"]) == 8 and all("active" in p for p in state["products"])
    assert "phone" in state["icons"]
    assert state["printer"] == PRINTER                                # réglages d'usine copiés en base


def test_les_commandes_sont_lues_avec_leurs_lignes_en_une_requete(admin, product_item, print_item):
    for _ in range(3):
        assert admin.post("/api/orders", json={"contact": CONTACT, "items": [product_item, print_item]}).status_code == 201
    selects = []
    event.listen(admin.app.state.engine, "before_cursor_execute",
                 lambda conn, cur, statement, *rest: selects.append(statement) if statement.lstrip().upper().startswith("SELECT") else None)
    data = admin.get("/api/admin/orders").json()
    assert data["total"] == 3 and len(data["orders"]) == 3
    assert all(len(o["lines"]) == 2 and o["status"] == "pending_payment" for o in data["orders"])
    assert data["orders"][0]["lines"][0]["name"] == "Crochet mural"
    assert len(selects) == 3          # le compte administrateur, une jointure commandes + lignes, le total


# ── Tarifs ─────────────────────────────────────────────────────────────────
def test_modifier_les_tarifs_change_les_devis_immediatement(print_item):
    client = admin_client(catalog_ttl_seconds=60)                    # cache actif, comme en production
    client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    quote = lambda: client.post("/api/quotes/print", json={k: print_item[k] for k in ("geometry", "options", "qty")}).json()
    before = quote()
    assert client.put("/api/admin/pricing", json={**PRICING, "machineHourlyCents": 500, "setupFeeCents": 450}).status_code == 200
    after = quote()                                                  # le cache a été vidé par l'écriture
    assert abs(after["machineCents"] - before["machineCents"] * 2) <= 1     # au centime d'arrondi près
    assert after["setupCents"] == 450
    assert client.get("/api/config").json()["minUnitCents"] == 500


def test_remises_modifiables_et_triees(admin, print_item):
    tiers = [{"minQty": 20, "rate": 0.3}, {"minQty": 2, "rate": 0.1}]
    out = admin.put("/api/admin/pricing", json={**PRICING, "discounts": tiers}).json()
    assert out["discounts"] == [{"minQty": 2, "rate": 0.1}, {"minQty": 20, "rate": 0.3}]
    body = {k: print_item[k] for k in ("geometry", "options")}
    assert admin.post("/api/quotes/print", json={**body, "qty": 1}).json()["discount"] == 0
    assert admin.post("/api/quotes/print", json={**body, "qty": 3}).json()["discount"] == 0.1
    assert admin.post("/api/quotes/print", json={**body, "qty": 20}).json()["discount"] == 0.3
    assert admin.put("/api/admin/pricing", json={**PRICING, "discounts": []}).json()["discounts"] == []


@pytest.mark.parametrize("change", [
    {"machineHourlyCents": -1}, {"machineHourlyCents": 2.5}, {"machineHourlyCents": "250"},
    {"setupFeeCents": 10_000_01}, {"wasteFactor": 0.5}, {"wasteFactor": 3}, {"minUnitCents": None},
    {"discounts": [{"minQty": 1, "rate": 0.1}]}, {"discounts": [{"minQty": 5, "rate": 1.0}]},
    {"discounts": [{"minQty": 5, "rate": 0.1}, {"minQty": 5, "rate": 0.2}]},
    {"discounts": [{"minQty": 5, "rate": 0.1}] * 11}, {"inconnu": 1},
])
def test_tarifs_invalides_refuses_sans_rien_changer(admin, change):
    before = admin.get("/api/admin/state").json()["pricing"]
    assert admin.put("/api/admin/pricing", json={**PRICING, **change}).status_code == 422
    assert admin.get("/api/admin/state").json()["pricing"] == before


# ── Machine ────────────────────────────────────────────────────────────────
def quote_of(client, print_item):
    return client.post("/api/quotes/print", json={k: print_item[k] for k in ("geometry", "options", "qty")})


def test_le_calage_de_la_duree_change_le_temps_et_le_prix_immediatement(print_item):
    client = admin_client(catalog_ttl_seconds=60)                    # cache actif, comme en production
    client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    before = quote_of(client, print_item).json()
    out = client.put("/api/admin/printer", json={**PRINTER, "timeFactor": 1.2})
    assert out.status_code == 200 and out.json() == {**PRINTER, "timeFactor": 1.2}
    after = quote_of(client, print_item).json()                      # le cache a été vidé par l'écriture
    assert after["seconds"] == pytest.approx(before["seconds"] * 1.2)
    assert after["machineCents"] > before["machineCents"] and after["totalCents"] > before["totalCents"]
    assert after["grams"] == before["grams"]                         # la matière ne bouge pas
    assert client.get("/api/admin/state").json()["printer"]["timeFactor"] == 1.2


def test_les_reglages_de_la_machine_changent_matiere_et_temps(admin, print_item):
    before = quote_of(admin, print_item).json()
    admin.put("/api/admin/printer", json={**PRINTER, "walls": 5, "avgSpeed": 110, "supportDensity": 0.3})
    after = quote_of(admin, print_item).json()
    assert after["grams"] > before["grams"] and after["supportGrams"] == pytest.approx(before["supportGrams"] * 2)


def test_le_plateau_suit_le_reglage_dans_la_configuration_et_les_devis(admin, print_item):
    assert admin.get("/api/config").json()["bed"] == [256, 256, 256]
    print_item["geometry"]["height"] = 60
    assert quote_of(admin, print_item).status_code == 200
    assert admin.put("/api/admin/printer", json={**PRINTER, "bedX": 300, "bedY": 200, "bedZ": 50}).status_code == 200
    assert admin.get("/api/config").json()["bed"] == [300, 200, 50]
    refused = quote_of(admin, print_item)                            # la pièce de 60 mm ne tient plus
    assert refused.status_code == 422
    assert refused.json() == {"error": "La pièce ne tient pas sur le plateau de la machine.", "field": "geometry.height"}
    order = admin.post("/api/orders/quote", json={"items": [print_item]})
    assert order.status_code == 422 and order.json()["field"] == "items[0].geometry.height"


@pytest.mark.parametrize("geometry, field", [
    ({"volume": 2_000_000, "height": 40}, "geometry.volume"),
    ({"supportVolume": 2_000_000}, "geometry.supportVolume"),
])
def test_une_piece_plus_grosse_que_le_plateau_est_refusee(admin, print_item, geometry, field):
    admin.put("/api/admin/printer", json={**PRINTER, "bedX": 100, "bedY": 100, "bedZ": 100})   # 1 000 000 mm³
    print_item["geometry"].update(geometry)
    refused = quote_of(admin, print_item)
    assert refused.status_code == 422 and refused.json()["field"] == field


def test_un_plateau_agrandi_accepte_une_piece_plus_haute(admin, print_item):
    print_item["geometry"]["height"] = 500
    assert quote_of(admin, print_item).status_code == 422
    admin.put("/api/admin/printer", json={**PRINTER, "bedZ": 600})
    assert quote_of(admin, print_item).status_code == 200


@pytest.mark.parametrize("change", [
    {"bedX": 49}, {"bedZ": 1001}, {"lineWidth": 0}, {"walls": 0}, {"walls": 2.5}, {"walls": "3"},
    {"avgSpeed": 4}, {"layerOverhead": -1}, {"warmup": 7201}, {"supportDensity": 0}, {"supportDensity": 1.5},
    {"timeFactor": 0.4}, {"timeFactor": 3.1}, {"timeFactor": None}, {"timeFactor": "1,2"}, {"inconnu": 1},
])
def test_reglages_machine_invalides_refuses_sans_rien_changer(admin, change):
    assert admin.put("/api/admin/printer", json={**PRINTER, **change}).status_code == 422
    assert admin.get("/api/admin/state").json()["printer"] == PRINTER


def test_reglages_machine_refuses_depuis_un_autre_site(admin):
    assert admin.put("/api/admin/printer", json=PRINTER, headers={"origin": "https://pirate.example"}).status_code == 403


# ── Catalogue ──────────────────────────────────────────────────────────────
def test_creer_modifier_supprimer_une_matiere(admin, print_item):
    created = admin.put("/api/admin/materials/nylon", json=MATERIAL)
    assert created.status_code == 200 and created.json()["position"] == 5
    assert "nylon" in {m["id"] for m in admin.get("/api/config").json()["materials"]}
    item = {**print_item, "options": {**print_item["options"], "material": "nylon"}}
    cheap = admin.post("/api/orders/quote", json={"items": [item]}).json()["totalCents"]

    assert admin.put("/api/admin/materials/nylon", json={**MATERIAL, "pricePerKgCents": 60000}).status_code == 200
    assert admin.post("/api/orders/quote", json={"items": [item]}).json()["totalCents"] > cheap

    assert admin.delete("/api/admin/materials/nylon").status_code == 204
    assert admin.post("/api/orders/quote", json={"items": [item]}).status_code == 422
    assert admin.delete("/api/admin/materials/nylon").status_code == 404


def test_produit_cree_desactive_puis_supprime(admin):
    assert admin.put("/api/admin/products/dessous-verre", json=PRODUCT).status_code == 200
    item = {"type": "product", "id": "dessous-verre", "color": "noir", "qty": 3}
    assert admin.post("/api/orders/quote", json={"items": [item]}).json()["totalCents"] == 2100

    assert admin.put("/api/admin/products/dessous-verre", json={**PRODUCT, "active": False, "position": 0}).json()["position"] == 0
    assert "dessous-verre" not in {p["id"] for p in admin.get("/api/config").json()["products"]}
    assert admin.post("/api/orders/quote", json={"items": [item]}).status_code == 422
    assert "dessous-verre" in {p["id"] for p in admin.get("/api/admin/state").json()["products"]}   # toujours visible pour l'admin

    assert admin.delete("/api/admin/products/dessous-verre").status_code == 204
    assert len(admin.get("/api/admin/state").json()["products"]) == 8


def test_qualite_et_couleur(admin):
    assert admin.put("/api/admin/qualities/ultra", json={"label": "Ultra — 0,08 mm", "layer": 0.08}).status_code == 200
    assert admin.put("/api/admin/colors/violet", json={"name": "Violet", "hex": "#8a2be2"}).status_code == 200
    config = admin.get("/api/config").json()
    assert "ultra" in {q["id"] for q in config["qualities"]} and "violet" in {c["id"] for c in config["colors"]}
    assert admin.delete("/api/admin/colors/violet").status_code == 204


def test_impossible_de_supprimer_le_dernier_element_indispensable(admin):
    for quality in ("draft", "fine"):
        assert admin.delete(f"/api/admin/qualities/{quality}").status_code == 204
    r = admin.delete("/api/admin/qualities/standard")
    assert r.status_code == 409 and "dernier" in r.json()["error"]
    assert [q["id"] for q in admin.get("/api/config").json()["qualities"]] == ["standard"]


@pytest.mark.parametrize("segment,item_id,body", [
    ("materials", "nylon", {**MATERIAL, "density": 0}),
    ("materials", "nylon", {**MATERIAL, "pricePerKgCents": -5}),
    ("materials", "nylon", {**MATERIAL, "speedFactor": 10}),
    ("materials", "nylon", {**MATERIAL, "name": ""}),
    ("materials", "nylon", {**MATERIAL, "name": "x" * 81}),
    ("materials", "Nylon_66", MATERIAL),                       # identifiant hors [a-z0-9-]
    ("materials", "x' OR 1=1 --", MATERIAL),
    ("qualities", "ultra", {"label": "Ultra", "layer": 0}),
    ("qualities", "ultra", {"label": "Ultra", "layer": 5}),
    ("colors", "violet", {"name": "Violet", "hex": "violet"}),
    ("colors", "violet", {"name": "Violet", "hex": "#8a2be2; background:url(x)"}),
    ("products", "p", {**PRODUCT, "priceCents": 9.99}),
    ("products", "p", {**PRODUCT, "icon": "<script>"}),
    ("products", "p", {**PRODUCT, "active": "oui"}),
    ("products", "p", {**PRODUCT, "prixCache": 1}),
    ("products", "p", {**PRODUCT, "position": -1}),
])
def test_saisies_invalides_refusees(admin, segment, item_id, body):
    before = admin.get("/api/admin/state").json()
    assert admin.put(f"/api/admin/{segment}/{item_id}", json=body).status_code in (404, 422)
    assert admin.get("/api/admin/state").json() == before


def test_texte_nettoye_et_jamais_interprete(admin):
    r = admin.put("/api/admin/products/p", json={**PRODUCT, "name": "  <b>Gras</b>\x00\x07  ", "description": "ligne\nsuivante"})
    assert r.json()["name"] == "<b>Gras</b>" and r.json()["description"] == "lignesuivante"
    # Stocké tel quel (c'est le front qui l'affiche comme du texte) ; aucun caractère de contrôle.
    assert "\x00" not in admin.get("/api/config").text


def test_une_panne_pendant_l_enregistrement_ne_laisse_rien(admin, monkeypatch):
    from sqlalchemy.orm import Session

    def failing_commit(self):
        raise RuntimeError("base injoignable")

    monkeypatch.setattr(Session, "commit", failing_commit)
    assert admin.put("/api/admin/products/p", json=PRODUCT).status_code == 500
    assert admin.put("/api/admin/pricing", json={**PRICING, "minUnitCents": 9999}).status_code == 500
    assert admin.put("/api/admin/printer", json={**PRINTER, "timeFactor": 2}).status_code == 500
    monkeypatch.undo()
    state = admin.get("/api/admin/state").json()
    assert "p" not in {p["id"] for p in state["products"]} and state["pricing"]["minUnitCents"] == 500
    assert state["printer"]["timeFactor"] == 1.0


def test_session_expiree_apres_la_duree_configuree(monkeypatch):
    """Horloge du jeton fixée (aucune attente) : connexion à une fraction de seconde près de la seconde
    suivante. La session vit au moins la durée configurée, et pas une seconde entière de plus."""
    import types

    import app.admin_auth

    clock = [1_000_000.9]
    monkeypatch.setattr(app.admin_auth, "time", types.SimpleNamespace(time=lambda: clock[0]))
    client = admin_client(admin_session_hours=1)                     # une heure
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    for elapsed, code in ((0, 200), (3599.5, 200), (3600.95, 401)):
        clock[0] = 1_000_000.9 + elapsed
        assert client.get("/api/admin/session").status_code == code, elapsed


# ── Commandes : coordonnées du client et droit à l'effacement ──────────────
def test_les_coordonnees_du_client_sont_visibles_du_seul_administrateur(admin, product_item):
    created = admin.post("/api/orders", json={"contact": {"email": "  Camille.Martin@Exemple.FR ", "name": " Camille\x00 Martin "}, "items": [product_item]})
    assert created.status_code == 201
    assert "exemple" not in created.text.lower()     # la réponse publique ne renvoie pas les coordonnées
    order = admin.get("/api/admin/orders").json()["orders"][0]
    assert order["customerEmail"] == "camille.martin@exemple.fr" and order["customerName"] == "Camille Martin"
    admin.post("/api/admin/logout", json={})
    assert admin.get("/api/admin/orders").status_code == 401


def test_supprimer_une_commande_efface_aussi_ses_lignes_et_ses_coordonnees(admin, product_item, print_item):
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session

    from app.models import Order, OrderLine

    ids = [admin.post("/api/orders", json={"contact": CONTACT, "items": [product_item, print_item]}).json()["id"] for _ in range(2)]
    assert admin.delete(f"/api/admin/orders/{ids[0]}").status_code == 204
    with Session(admin.app.state.engine) as s:
        assert s.scalar(select(func.count()).select_from(Order)) == 1
        assert s.scalar(select(func.count()).select_from(OrderLine)) == 2
    assert [o["id"] for o in admin.get("/api/admin/orders").json()["orders"]] == [ids[1]]
    assert admin.delete(f"/api/admin/orders/{ids[0]}").status_code == 404
    assert admin.delete("/api/admin/orders/pas-un-identifiant").status_code == 422
    assert admin.delete(f"/api/admin/orders/{ids[1]}", headers={"origin": "https://pirate.example"}).status_code == 403


def test_une_commande_facturee_ne_se_supprime_pas(admin, product_item, print_item):
    """La suite des numéros de facture reste sans trou : 409 avec la raison, rien n'est effacé ;
    annuler reste possible et garde la facture. Une commande sans facture reste supprimable."""
    from sqlalchemy.orm import Session

    from app.models import Order

    billed, free = (admin.post("/api/orders", json={"contact": CONTACT, "items": [product_item, print_item]}).json()
                    for _ in range(2))
    assert admin.put(f"/api/admin/orders/{billed['id']}/status", json={"status": "paid"}).status_code == 200
    r = admin.delete(f"/api/admin/orders/{billed['id']}")
    assert r.status_code == 409
    reason = r.json()["error"]                                     # le message que l'administration affiche
    assert "facture" in reason and "sans trou" in reason and "annuler" in reason
    with Session(admin.app.state.engine) as s:
        kept = s.get(Order, billed["id"])
        assert kept is not None and kept.invoice_number == 1 and len(kept.lines) == 2 and kept.customer_email
    assert admin.put(f"/api/admin/orders/{billed['id']}/status", json={"status": "cancelled"}).status_code == 200
    assert admin.delete(f"/api/admin/orders/{billed['id']}").status_code == 409       # annulée : toujours facturée
    assert admin.get(f"/api/track/{billed['trackingToken']}").json()["invoice"] is True
    assert admin.delete(f"/api/admin/orders/{free['id']}").status_code == 204


def test_facture_emise_pendant_la_suppression(admin, product_item, monkeypatch):
    """Course : la facture est validée (autre transaction) entre la lecture de la commande et l'effacement.
    L'effacement est conditionnel à l'absence de facture au moment même : 409, rien n'est effacé."""
    from sqlalchemy.orm import Session

    from app.models import Order

    placed = admin.post("/api/orders", json={"contact": CONTACT, "items": [product_item]}).json()
    real_get = Session.get
    engine = admin.app.state.engine

    def get_then_invoice(self, entity, ident, *args, **kwargs):
        found = real_get(self, entity, ident, *args, **kwargs)
        if entity is Order and ident == placed["id"]:
            monkeypatch.setattr(Session, "get", real_get)
            with Session(engine) as other:                      # le paiement arrive à cet instant
                real_get(other, Order, ident).invoice_number = 42
                other.commit()
        return found

    monkeypatch.setattr(Session, "get", get_then_invoice)
    r = admin.delete(f"/api/admin/orders/{placed['id']}")
    assert r.status_code == 409 and "sans trou" in r.json()["error"]
    with Session(engine) as s:
        assert s.get(Order, placed["id"]).invoice_number == 42


def test_https_de_l_adresse_publique_insensible_a_la_casse_et_aux_espaces(caplog):
    import logging

    from app.settings import Settings
    for url in ("HTTPS://atelier.example.fr", "  https://atelier.example.fr", "Https://atelier.example.fr"):
        assert Settings(public_url=url).public_https is True
        caplog.clear()
        caplog.set_level(logging.WARNING, logger="atelier3d")
        client = admin_client(public_url=url)
        assert "TRUST_PROXY" in caplog.text
        r = client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
        assert "Secure" in r.headers["set-cookie"]
        client.base_url = "https://testserver"
        assert client.get("/api/admin/checklist").json()[1]["ok"] is False          # proxy non déclaré
    for url in ("http://atelier.example.fr", "", " ftp://https://x"):
        assert Settings(public_url=url).public_https is False


def test_deconnexion_et_renouvellement_portent_secure():
    client = admin_client(public_url="https://atelier.example.fr")
    client.base_url = "https://testserver"
    client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    r = client.put("/api/admin/account", json={"currentPassword": PASSWORD, "username": "gerant",
                                               "newPassword": "un-autre-mot-de-passe-5678"})
    assert r.status_code == 200 and "Secure" in r.headers["set-cookie"]
    r = client.post("/api/admin/logout", json={})
    assert r.status_code == 204 and "Secure" in r.headers["set-cookie"] and 'Max-Age=0' in r.headers["set-cookie"]
    plain = admin_client()
    plain.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    assert "Secure" not in plain.post("/api/admin/logout", json={}).headers["set-cookie"]


def test_supprimer_une_commande_exige_une_session(anonymous, product_item):
    order_id = anonymous.post("/api/orders", json={"contact": CONTACT, "items": [product_item]}).json()["id"]
    assert anonymous.delete(f"/api/admin/orders/{order_id}").status_code == 401


# ── Compte : identifiant, et changement des identifiants par l'administrateur ──
NEW_PASSWORD = "un-nouveau-mot-de-passe-solide"


def test_il_faut_le_bon_identifiant_et_le_bon_mot_de_passe(anonymous):
    for username, password in (("autre", PASSWORD), ("admin", "mauvais-mot-de-passe"), ("autre", "mauvais-mot-de-passe")):
        r = anonymous.post("/api/admin/login", json={"username": username, "password": password})
        assert r.status_code == 401
        assert r.json() == {"error": "Identifiant ou mot de passe incorrect."}     # ne dit pas lequel
    assert anonymous.post("/api/admin/login", json={"username": " ADMIN ", "password": PASSWORD}).status_code == 204   # casse et espaces tolérés
    assert anonymous.post("/api/admin/login", json={"password": PASSWORD}).status_code == 422                            # identifiant obligatoire


def test_identifiant_de_depart_configurable():
    client = make_client(admin_password_hash=HASH, admin_username="gerant")
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 401
    assert client.post("/api/admin/login", json={"username": "gerant", "password": PASSWORD}).status_code == 204
    assert client.get("/api/admin/session").json() == {"authenticated": True, "username": "gerant", "provisional": True}


def test_l_administrateur_remplace_ses_identifiants_de_depart(admin):
    change = {"currentPassword": PASSWORD, "username": "camille", "newPassword": NEW_PASSWORD}
    r = admin.put("/api/admin/account", json=change)
    assert r.status_code == 200 and r.json() == {"authenticated": True, "username": "camille", "provisional": False}
    assert NEW_PASSWORD not in r.text and "scrypt" not in r.text
    # Sa session reste ouverte, avec les nouveaux identifiants…
    assert admin.get("/api/admin/session").json() == {"authenticated": True, "username": "camille", "provisional": False}
    # …et les anciens ne fonctionnent plus, même après un redémarrage (ils sont en base).
    admin.post("/api/admin/logout", json={})
    assert admin.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 401
    assert admin.post("/api/admin/login", json={"username": "camille", "password": PASSWORD}).status_code == 401
    assert admin.post("/api/admin/login", json={"username": "camille", "password": NEW_PASSWORD}).status_code == 204


def test_changer_le_mot_de_passe_ferme_les_autres_sessions(admin):
    other = TestClientOnSameApp(admin)
    assert other.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    assert admin.put("/api/admin/account", json={"currentPassword": PASSWORD, "username": "admin", "newPassword": NEW_PASSWORD}).status_code == 200
    assert other.get("/api/admin/state").status_code == 401          # l'autre navigateur est déconnecté
    assert admin.get("/api/admin/state").status_code == 200          # celui qui a fait le changement reste connecté


def test_changer_seulement_l_identifiant_une_fois_le_compte_personnalise(admin):
    admin.put("/api/admin/account", json={"currentPassword": PASSWORD, "username": "camille", "newPassword": NEW_PASSWORD})
    r = admin.put("/api/admin/account", json={"currentPassword": NEW_PASSWORD, "username": "camille.martin"})
    assert r.status_code == 200 and r.json()["username"] == "camille.martin"
    assert admin.put("/api/admin/account", json={"currentPassword": NEW_PASSWORD, "username": "camille.martin"}).json() == {"error": "Aucun changement demandé."}


@pytest.mark.parametrize("change,status,message", [
    ({"currentPassword": "pas-le-bon", "username": "camille", "newPassword": NEW_PASSWORD}, 403, "Mot de passe actuel incorrect."),
    ({"currentPassword": PASSWORD, "username": "camille"}, 422, "Choisissez un nouveau mot de passe pour remplacer le mot de passe provisoire."),
    ({"currentPassword": PASSWORD, "username": "camille", "newPassword": PASSWORD}, 422, "Le nouveau mot de passe doit être différent de l'actuel."),
    ({"currentPassword": PASSWORD, "username": "camille", "newPassword": "trop-court"}, 422, "Requête invalide."),
    ({"currentPassword": PASSWORD, "username": "ab", "newPassword": NEW_PASSWORD}, 422, "Requête invalide."),
    ({"currentPassword": PASSWORD, "username": "<script>", "newPassword": NEW_PASSWORD}, 422, "Requête invalide."),
    ({"currentPassword": PASSWORD, "username": "camille", "newPassword": NEW_PASSWORD, "role": "superadmin"}, 422, "Requête invalide."),
    ({"username": "camille", "newPassword": NEW_PASSWORD}, 422, "Requête invalide."),
])
def test_changements_de_compte_refuses_sans_rien_modifier(admin, change, status, message):
    r = admin.put("/api/admin/account", json=change)
    assert r.status_code == status and r.json()["error"] == message
    assert admin.get("/api/admin/session").json() == {"authenticated": True, "username": "admin", "provisional": True}


def test_le_changement_de_compte_exige_une_session_et_la_meme_origine(anonymous, admin):
    change = {"currentPassword": PASSWORD, "username": "pirate", "newPassword": NEW_PASSWORD}
    assert anonymous.put("/api/admin/account", json=change).status_code == 401
    assert admin.put("/api/admin/account", json=change, headers={"origin": "https://pirate.example"}).status_code == 403
    assert admin.get("/api/admin/session").json()["username"] == "admin"


def test_les_essais_sur_le_mot_de_passe_actuel_sont_limites():
    client = admin_client(admin_login_limit_per_minute=3)
    client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD})
    codes = [client.put("/api/admin/account", json={"currentPassword": f"essai-{i}", "username": "x-y-z", "newPassword": NEW_PASSWORD}).status_code for i in range(4)]
    assert codes == [403, 403, 429, 429]             # la connexion a déjà compté pour un essai


def test_une_panne_pendant_le_changement_laisse_les_anciens_identifiants(admin, monkeypatch):
    from sqlalchemy.orm import Session

    def failing_commit(self):
        raise RuntimeError("base injoignable")

    monkeypatch.setattr(Session, "commit", failing_commit)
    assert admin.put("/api/admin/account", json={"currentPassword": PASSWORD, "username": "camille", "newPassword": NEW_PASSWORD}).status_code == 500
    monkeypatch.undo()
    admin.post("/api/admin/logout", json={})
    assert admin.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204


def TestClientOnSameApp(client):
    """Un second navigateur (cookies séparés) sur la même application."""
    from fastapi.testclient import TestClient
    return TestClient(client.app, raise_server_exceptions=False)


def test_echec_de_connexion_journalise_l_adresse_retenue_par_le_limiteur(caplog):
    """Derrière le proxy déclaré (TRUST_PROXY=1), le journal donne l'adresse du client, celle que retient
    le limiteur (la dernière de X-Forwarded-For), et celle du proxy. Sans proxy déclaré, l'en-tête est ignoré."""
    import logging

    caplog.set_level(logging.WARNING, logger="atelier3d")
    for trust, expected in ((True, "198.51.100.2 (par le proxy testclient)"), (False, "testclient")):
        caplog.clear()
        client = admin_client(trust_proxy=trust)
        r = client.post("/api/admin/login", json={"username": "admin", "password": "faux"},
                        headers={"x-forwarded-for": "203.0.113.9, 198.51.100.2"})
        assert r.status_code == 401
        failures = [m for m in caplog.messages if "échec de connexion" in m]
        assert failures == [f"administration : échec de connexion depuis {expected}"], failures
