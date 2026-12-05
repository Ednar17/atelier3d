"""Envoi du fichier 3D d'origine à la commande, téléchargement et effacement par le gérant."""
import asyncio
import os
import struct
from pathlib import Path

import pytest
from sqlalchemy.orm import Session

from app.files import FileStore, TooLarge, clean_name, extension
from app.models import Order
from tests.conftest import CONTACT, make_client
from tests.functional.test_admin import PASSWORD, admin_client

STL = b"solid cube\nendsolid cube\n" * 10
ZIP = b"PK\x03\x04\x14\x00" + b"\x00" * 60                  # début d'une archive zip (3MF)


def stl_text(size: int) -> bytes:
    """STL texte de `size` octets exactement."""
    return (b"solid x\n" + b"x" * size)[:size]


def binary_stl(triangles: int, header: bytes = b"export binaire") -> bytes:
    return header.ljust(80, b"\x00") + struct.pack("<I", triangles) + b"\x01" * 50 * triangles


def utf16_text(encoding: str, bom: bytes = b"", triangles: int = 40) -> bytes:
    """V2 : texte UTF-16 quelconque, à la taille d'un STL binaire cohérent (84 + 50 × n octets)."""
    text = "Note de l'atelier : pièce n°1, côté 20 mm, angle à 45°.\r\n\tFin.\r\n" * 200
    return (bom + text.encode(encoding))[:84 + 50 * triangles]


OCTETS = {"content-type": "application/octet-stream"}


def order_with(client, *items):
    r = client.post("/api/orders", json={"contact": CONTACT, "items": list(items)})
    assert r.status_code == 201
    return r.json()


def send(client, order, index=1, name="cube.stl", body=STL, token=None, headers=None):
    token = order["uploadToken"] if token is None else token
    return client.put(f"/api/orders/{order['id']}/files/{index}", params={"name": name}, content=body,
                      headers={**OCTETS, "x-upload-token": token, **(headers or {})})


def stored(client):
    return sorted(os.listdir(client.app.state.files.directory))


def lines_of(client, order_id):
    with Session(client.app.state.engine) as s:
        return [(line.type, line.file_name, line.file_size, line.file_key)
                for line in sorted(s.get(Order, order_id).lines, key=lambda line: line.id)]


@pytest.fixture
def admin():
    client = admin_client()
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    return client


# ── Envoi ──────────────────────────────────────────────────────────────────
def test_une_commande_sans_impression_n_ouvre_aucun_envoi(client, product_item):
    assert order_with(client, product_item)["uploadToken"] is None


def test_le_fichier_est_stocke_sous_un_nom_tire_par_le_serveur(client, product_item, print_item):
    order = order_with(client, product_item, print_item)
    assert len(order["uploadToken"]) >= 40
    assert send(client, order, name="../../etc/Pièce:finale.STL").status_code == 204
    (key,) = stored(client)
    assert key.endswith(".stl") and len(key) == 36 and "Pi" not in key          # rien du nom du client
    assert (client.app.state.files.directory / key).read_bytes() == STL
    assert lines_of(client, order["id"])[1] == ("print", "_.._etc_Pièce_finale.STL", len(STL), key)
    with Session(client.app.state.engine) as s:
        assert s.get(Order, order["id"]).upload_token == ""                    # tout est reçu : jeton fermé
    assert send(client, order).status_code == 403                               # usage unique


def test_le_jeton_n_est_garde_qu_en_empreinte(client, print_item):
    order = order_with(client, print_item)
    with Session(client.app.state.engine) as s:
        assert order["uploadToken"] not in s.get(Order, order["id"]).upload_token


def test_plusieurs_lignes_chacune_son_fichier(client, print_item):
    other = {**print_item, "name": "support.obj", "qty": 2}
    order = order_with(client, print_item, other)
    assert send(client, order, index=1, name="support.obj", body=b"v 0 0 0\n").status_code == 204
    assert send(client, order, index=1, name="support.obj").status_code == 409  # déjà reçu
    assert send(client, order, index=0, name="cube.3mf", body=ZIP).status_code == 204
    assert len(stored(client)) == 2


@pytest.mark.parametrize("token", ["", "faux", "x" * 129])
def test_pas_d_envoi_sans_le_bon_jeton(client, print_item, token):
    order = order_with(client, print_item)
    assert send(client, order, index=0, token=token).status_code in (403, 422)
    assert stored(client) == []


def test_pas_d_envoi_sur_une_commande_inconnue_ou_apres_le_delai(client, print_item):
    order = order_with(client, print_item)
    unknown = {**order, "id": "00000000-0000-4000-8000-000000000000"}
    assert send(client, unknown, index=0).json() == {"error": "Envoi non autorisé."}
    with Session(client.app.state.engine) as s:
        s.get(Order, order["id"]).upload_expires = 0
        s.commit()
    assert send(client, order, index=0).status_code == 403
    assert stored(client) == []


@pytest.mark.parametrize("name", ["cube.exe", "cube", "cube.stl.html", "cube.stl.zip"])
def test_extensions_refusees(client, print_item, name):
    order = order_with(client, print_item)
    r = send(client, order, index=0, name=name)
    assert r.status_code == 422 and r.json()["field"] == "name"
    assert stored(client) == []


def test_ligne_inexistante_ou_produit_de_la_boutique(client, product_item, print_item):
    order = order_with(client, product_item, print_item)
    assert send(client, order, index=0).status_code == 409                      # ligne de la boutique
    assert send(client, order, index=2).status_code == 404
    assert send(client, order, index=50).status_code == 422


def test_seul_le_contenu_brut_est_accepte_depuis_le_site(client, print_item):
    order = order_with(client, print_item)
    assert send(client, order, index=0, headers={"content-type": "multipart/form-data"}).status_code == 415
    assert send(client, order, index=0, headers={"origin": "https://pirate.example"}).status_code == 403
    assert stored(client) == []


def test_fichier_trop_volumineux_refuse_sans_rien_laisser(print_item):
    client = make_client(upload_max_mb=1 / 1024)                                  # 1 Ko
    order = order_with(client, print_item)
    assert send(client, order, index=0, body=stl_text(2048)).status_code == 413  # mesuré à la réception
    assert send(client, order, index=0, body=stl_text(80_000)).status_code == 413  # refusé dès l'annonce
    assert stored(client) == []
    assert send(client, order, index=0, body=stl_text(1024)).status_code == 204  # la limite elle-même passe


def test_les_autres_routes_gardent_la_petite_limite(client, product_item):
    r = client.post("/api/orders", content=b"x" * 70_000, headers={"content-type": "application/json"})
    assert r.status_code == 413


def test_les_envois_sont_limites_en_debit(print_item):
    client = make_client(upload_limit_per_minute=2)
    order = order_with(client, print_item)
    codes = [send(client, order, index=0, name="x.exe").status_code for _ in range(3)]
    assert codes == [422, 422, 429]


def test_un_enregistrement_rate_ne_laisse_pas_de_fichier(client, print_item, monkeypatch):
    order = order_with(client, print_item)

    def failing_commit(self):
        raise RuntimeError("base injoignable")

    monkeypatch.setattr(Session, "commit", failing_commit)
    assert send(client, order, index=0).status_code == 500
    monkeypatch.undo()
    assert stored(client) == [] and lines_of(client, order["id"])[0][3] == ""
    assert send(client, order, index=0).status_code == 204                      # le client peut réessayer


def test_aucune_route_publique_ne_sert_les_fichiers(client, print_item):
    order = order_with(client, print_item)
    send(client, order, index=0)
    (key,) = stored(client)
    for path in (f"/{key}", f"/data/fichiers/{key}", f"/api/files/{key}", f"/api/orders/{order['id']}/files/0"):
        assert STL not in client.get(path).content


# ── Administration ─────────────────────────────────────────────────────────
def test_le_gerant_voit_et_telecharge_le_fichier(admin, product_item, print_item):
    order = order_with(admin, product_item, print_item, {**print_item, "name": "sans-fichier.stl"})
    send(admin, order, index=1, name="Équerre v2.STL")
    lines = admin.get("/api/admin/orders").json()["orders"][0]["lines"]
    assert [(line["hasFile"], line["fileName"]) for line in lines] == [
        (False, ""), (True, "Équerre v2.STL"), (False, "")]                   # la 3e : fichier à demander
    r = admin.get(f"/api/admin/orders/{order['id']}/files/{lines[1]['id']}")
    assert r.status_code == 200 and r.content == STL
    assert r.headers["content-type"] == "application/octet-stream"
    assert r.headers["content-disposition"].startswith("attachment;")
    assert "%C3%89querre%20v2.STL" in r.headers["content-disposition"]
    assert r.headers["cache-control"] == "no-store" and r.headers["x-content-type-options"] == "nosniff"
    for line_id in (lines[0]["id"], lines[2]["id"], 9999):
        assert admin.get(f"/api/admin/orders/{order['id']}/files/{line_id}").status_code == 404
    other = order_with(admin, print_item)
    assert admin.get(f"/api/admin/orders/{other['id']}/files/{lines[1]['id']}").status_code == 404


def test_le_telechargement_exige_une_session(admin, print_item):
    order = order_with(admin, print_item)
    send(admin, order, index=0)
    line_id = admin.get("/api/admin/orders").json()["orders"][0]["lines"][0]["id"]
    admin.post("/api/admin/logout")
    r = admin.get(f"/api/admin/orders/{order['id']}/files/{line_id}")
    assert r.status_code == 401 and STL not in r.content


def test_fichier_disparu_du_disque(admin, print_item):
    order = order_with(admin, print_item)
    send(admin, order, index=0)
    for key in stored(admin):
        os.remove(admin.app.state.files.directory / key)
    line_id = admin.get("/api/admin/orders").json()["orders"][0]["lines"][0]["id"]
    assert admin.get(f"/api/admin/orders/{order['id']}/files/{line_id}").status_code == 404


def test_supprimer_la_commande_efface_ses_fichiers(admin, print_item):
    kept, deleted = order_with(admin, print_item), order_with(admin, print_item)
    send(admin, kept, index=0)
    send(admin, deleted, index=0)
    assert len(stored(admin)) == 2
    assert admin.delete(f"/api/admin/orders/{deleted['id']}").status_code == 204
    assert len(stored(admin)) == 1
    assert lines_of(admin, kept["id"])[0][3] == stored(admin)[0]


def test_une_commande_facturee_refusee_garde_ses_fichiers(admin, print_item):
    order = order_with(admin, print_item)
    send(admin, order, index=0)
    assert admin.put(f"/api/admin/orders/{order['id']}/status", json={"status": "paid"}).status_code == 200
    assert admin.delete(f"/api/admin/orders/{order['id']}").status_code == 409
    assert len(stored(admin)) == 1 and lines_of(admin, order["id"])[0][3] == stored(admin)[0]


def test_une_suppression_annulee_garde_les_fichiers(admin, print_item, monkeypatch):
    order = order_with(admin, print_item)
    send(admin, order, index=0)

    def failing_commit(self):
        raise RuntimeError("base injoignable")

    monkeypatch.setattr(Session, "commit", failing_commit)
    assert admin.delete(f"/api/admin/orders/{order['id']}").status_code == 500
    assert len(stored(admin)) == 1


# ── Stockage (unitaire) ────────────────────────────────────────────────────
def test_extensions_et_noms():
    assert [extension(n) for n in ("a.STL", "a.stp", "a.step", "a.3mf", "a.obj", "a.zip", "stl")] == \
        ["stl", "stp", "step", "3mf", "obj", None, None]
    assert clean_name('a/b\\c:d*e?"f<g>h|i\x00.stl') == "a_b_c_d_e__f_g_h_i_.stl"
    assert clean_name(" ... ") == "piece" and len(clean_name("x" * 300 + ".stl")) == 120


def test_le_stockage_n_ouvre_que_ses_propres_cles(tmp_path):
    store = FileStore(tmp_path / "fichiers", 10)
    (tmp_path / "secret.txt").write_text("x")
    for key in ("../secret.txt", "secret.txt", "", "0" * 32 + ".exe", "0" * 32 + ".stl"):
        assert store.path(key) is None
        store.delete(key)                                                       # sans effet ni erreur
    assert (tmp_path / "secret.txt").exists()


def test_le_stockage_refuse_un_flux_trop_long(tmp_path):
    store = FileStore(tmp_path, 10)

    async def chunks():
        yield b"12345"
        yield b"678901"

    with pytest.raises(TooLarge):
        asyncio.run(store.save(chunks(), "stl"))
    assert list(tmp_path.iterdir()) == []


def test_un_effacement_impossible_est_journalise(tmp_path, caplog):
    store = FileStore(tmp_path, 10)
    key = "a" * 32 + ".stl"
    (tmp_path / key).mkdir()                                                    # un dossier : effacement impossible
    store.delete(key)
    assert "impossible à effacer" in caplog.text
    assert Path(tmp_path / key).exists()


# ── Contenu conforme au format (T1) ────────────────────────────────────────
LEGITIMES = [
    ("cube.stl", binary_stl(2)),
    ("cube.stl", binary_stl(1, header=b"solid exporte par un logiciel de CAO")),   # binaire commençant par « solid »
    ("cube.stl", b"\xef\xbb\xbf  solid cube\r\nendsolid cube\r\n"),                 # BOM, espaces, fins Windows
    ("cube.stl", b"\r\n\t SOLID cube\nendsolid\n"),
    ("cube.obj", b"# export\r\nv 0 0 0\r\nv 1 0 0\r\nf 1 2 1\r\n"),
    ("cube.step", b"\xef\xbb\xbfISO-10303-21;\r\nHEADER;\r\nENDSEC;\r\n"),
    ("cube.stp", b"  \r\nISO-10303-21;\nEND-ISO-10303-21;\n"),
    ("cube.3mf", ZIP),
    ("cube.stl", binary_stl(100)),                                # plus long que le début examiné
    # U3 : compteur de triangles faux, taille cohérente (84 + 50 × k) : les trancheurs lisent d'après la taille.
    ("cube.stl", binary_stl(2)[:80] + struct.pack("<I", 7) + binary_stl(2)[84:]),
    ("cube.stl", binary_stl(3)[:80] + struct.pack("<I", 0) + binary_stl(3)[84:]),
    ("cube.stl", binary_stl(100)[:80] + struct.pack("<I", 99) + binary_stl(100)[84:]),
]

REFUSES = [
    ("cube.stl", b"", "vide"),
    ("cube.obj", b"", "vide"),
    ("cube.stl", b"MZ\x90\x00" + b"\x00" * 200, "STL"),
    ("cube.obj", b"MZ\x90\x00\x03\x00" + b"\x00" * 200, "exécutable"),
    ("cube.step", ZIP, "archive"),
    ("cube.obj", b"\x7fELF\x02\x01\x01" + b"\x00" * 64, "exécutable"),
    ("cube.stl", ZIP, "STL"),
    ("cube.3mf", STL, "zip"),
    ("cube.3mf", STL * 300, "zip"),                               # 7,5 Ko : plus que le début examiné
    # Exécutables et archives complétés à la taille d'un STL binaire cohérent (84 + 50 × n) : refusés.
    ("cube.stl", binary_stl(2, header=b"MZ\x90\x00\x03\x00"), "exécutable"),
    ("cube.stl", binary_stl(3, header=b"PK\x03\x04\x14\x00"), "archive"),
    ("cube.stl", binary_stl(1, header=b"\x7fELF\x02\x01\x01"), "exécutable"),
    ("cube.stl", binary_stl(2)[:-1], "STL"),                      # taille incohérente
    ("cube.stl", binary_stl(0), "STL"),                           # aucun triangle
    ("cube.stl", b"x" * 1024, "STL"),
    ("cube.stl", b"x" * 134, "STL"),                              # U3 : texte quelconque, même à une taille cohérente
    ("cube.stl", b"\x00" * 133, "STL"),                           # U3 : moins d'un triangle
    # V2 : texte UTF-16 (octets nuls), avec ou sans BOM, à une taille cohérente : pas un STL binaire.
    ("cube.stl", utf16_text("utf-16-le"), "STL"),
    ("cube.stl", utf16_text("utf-16-be"), "STL"),
    ("cube.stl", utf16_text("utf-16-le", b"\xff\xfe"), "STL"),
    ("cube.stl", utf16_text("utf-16-be", b"\xfe\xff", triangles=100), "STL"),   # plus long que le début examiné
    ("cube.stl", utf16_text("utf-16-le", triangles=100), "STL"),
    # Texte français courant : espace insécable, espace fine, saut de page, séparateur de ligne.
    ("cube.stl", ("Prix : 20 € « devis »\f " * 300).encode("utf-16-le")[:84 + 50 * 40], "STL"),
    ("cube.stl", ("Prix : 20 € « devis »\f " * 300).encode("utf-16")[:84 + 50 * 40], "STL"),
    ("cube.stl", b"solid x\n\x00\x00\x07 suite binaire", "STL"),
    ("cube.step", b"HEADER;\nDATA;\nENDSEC;\n", "ISO-10303-21"),
    ("cube.obj", b"v 0 0 0\n\x00\x01\x02 binaire", "binaire"),
    ("cube.step", b"ISO-10303-21;\n\x00\x00", "binaire"),
]


@pytest.mark.parametrize(("name", "body"), LEGITIMES)
def test_un_fichier_legitime_est_toujours_accepte(client, print_item, name, body):
    order = order_with(client, print_item)
    assert send(client, order, index=0, name=name, body=body).status_code == 204
    assert len(stored(client)) == 1


@pytest.mark.parametrize(("name", "body", "reason"), REFUSES)
def test_un_contenu_qui_contredit_son_format_est_refuse(client, print_item, name, body, reason):
    order = order_with(client, print_item)
    r = send(client, order, index=0, name=name, body=body)
    assert r.status_code == 422, (name, body[:16], r.text)
    assert reason in r.json()["error"], r.json()
    assert stored(client) == []                                   # rien ne reste sur le disque
    assert lines_of(client, order["id"])[0][3] == ""
    assert send(client, order, index=0, name="cube.stl").status_code == 204   # le client peut renvoyer


def test_le_contenu_est_controle_pendant_la_reception(tmp_path):
    """Du binaire sous un format texte est refusé dès le morceau fautif : la suite n'est pas lue."""
    from app.files import BadContent

    store, read = FileStore(tmp_path, 10 ** 9), []

    async def chunks():
        yield b"v 0 0 0\n\x00\x00"
        read.append("suite")
        yield b"v 1 1 1\n"

    with pytest.raises(BadContent):
        asyncio.run(store.save(chunks(), "obj"))
    assert read == [] and list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(("ext", "start"), [("3mf", b"solid cube\n"), ("step", b"HEADER;\n")])
def test_3mf_et_step_refuses_avant_la_fin_d_un_flux_long(tmp_path, ext, start):
    """Le début contredit le format : refus dès les 4 premiers Ko, la suite du flux n'est pas lue."""
    from app.files import BadContent

    store, read = FileStore(tmp_path, 10 ** 9), []

    async def chunks():
        yield start + b"x" * 5000
        read.append("suite")
        yield b"x" * 10 ** 6

    with pytest.raises(BadContent):
        asyncio.run(store.save(chunks(), ext))
    assert read == [] and list(tmp_path.iterdir()) == []


def test_le_debut_garde_en_memoire_est_borne():
    """Sans charger le fichier : seuls les 4 premiers Ko sont gardés, quelle que soit la taille du flux."""
    from app.files import ContentCheck

    for ext, first in (("stl", b"solid cube\n"), ("obj", b"v 0 0 0\n"), ("step", b"ISO-10303-21;\n")):
        check = ContentCheck(ext)
        check.feed(first)
        for _ in range(50):
            check.feed(b"v 1 2 3\n" * 8192)                       # 64 Ko par morceau, 3,2 Mo en tout
        check.finish()
        assert len(check.head) == 4096 and check.size == len(first) + 50 * 65536
