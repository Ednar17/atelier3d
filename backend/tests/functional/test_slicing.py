"""Prix ferme par tranchage : file en tâche de fond, cache par empreinte, écart signalé (moteur simulé)."""
import io
import json
import urllib.error

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Order, OrderLine, SliceCache
from app.slicing import HttpSlicer, SliceResult, SlicerRefused, SlicerUnavailable, fingerprint, settings_for
from tests.conftest import CONTACT
from tests.functional.test_admin import PASSWORD, admin_client

STL = b"solid cube\nendsolid cube\n" * 4
GCODE = b"; G-code de test\nG1 X1 E1\n"


class FakeSlicer:
    """Moteur simulé : répond ce qu'on lui dit, compte ses tranchages."""

    def __init__(self, seconds=1800.0, part=20.0, support=2.0, error=None):
        self.seconds, self.part, self.support, self.error = seconds, part, support, error
        self.calls, self.engine = [], "PrusaSlicer-2.8.1+simulé"

    def version(self):
        if isinstance(self.error, SlicerUnavailable):
            raise self.error
        return self.engine

    def slice(self, model, ext, settings):
        if self.error:
            raise self.error
        self.calls.append((ext, settings))
        return SliceResult(self.seconds, self.part, self.support, self.engine), GCODE


@pytest.fixture
def admin():
    client = admin_client()
    assert client.post("/api/admin/login", json={"username": "admin", "password": PASSWORD}).status_code == 204
    return client


def with_slicer(client, slicer):
    queue = client.app.state.slicing
    queue.slicer, queue.synchronous = slicer, True
    return slicer


def order_and_send(client, item, name="cube.stl", body=STL):
    placed = client.post("/api/orders", json={"contact": CONTACT, "items": [item]}).json()
    r = client.put(f"/api/orders/{placed['id']}/files/0", params={"name": name}, content=body,
                   headers={"content-type": "application/octet-stream", "x-upload-token": placed["uploadToken"]})
    assert r.status_code == 204
    return placed


def line_of(client, order_id):
    with Session(client.app.state.engine) as s:
        order = s.get(Order, order_id)
        line = order.lines[0]
        return {"status": line.slice_status, "message": line.slice_message, "firm": line.firm_total_cents,
                "estimate": line.total_cents, "verified": line.verified, "gcode": line.gcode_key,
                "engine": line.engine_version, "confirm": order.price_to_confirm, "review": order.needs_review,
                "seconds": line.slice_seconds, "grams": line.slice_grams}


# ── Parcours ───────────────────────────────────────────────────────────────
def test_sans_service_rien_ne_change(admin, print_item):
    placed = order_and_send(admin, print_item)
    line = line_of(admin, placed["id"])
    assert line["status"] == "" and line["firm"] is None and line["verified"] is False
    assert admin.get("/api/admin/orders").json()["slicerEnabled"] is False


def test_prix_ferme_enregistre_sans_toucher_au_montant(admin, print_item):
    slicer = with_slicer(admin, FakeSlicer())
    print_item["transform"] = {"rotation": [90, 0, 45], "scale": 2.0}
    placed = order_and_send(admin, print_item)
    line = line_of(admin, placed["id"])
    assert line["status"] == "done" and line["verified"] is True and line["review"] is False
    assert line["firm"] is not None and line["engine"] == "PrusaSlicer-2.8.1+simulé"
    assert line["seconds"] == 1800 and line["grams"] == 22
    assert db_total(admin, placed["id"]) == placed["totalCents"]                  # jamais modifié en silence
    ext, settings = slicer.calls[0]
    assert ext == "stl" and settings["rotation"] == [90, 0, 45] and settings["scale"] == 2.0
    assert settings["layer_height"] == 0.2 and settings["infill"] == 0.2 and settings["supports"] is True
    assert settings["material"] == {"density": 1.24, "speed_factor": 1.0}
    assert settings["printer"]["bed"] == [256, 256, 256]
    listed = admin.get("/api/admin/orders").json()
    assert listed["slicerEnabled"] is True
    out = listed["orders"][0]["lines"][0]
    assert out["sliceStatus"] == "done" and out["hasGcode"] is True and out["firmTotalCents"] == line["firm"]
    r = admin.get(f"/api/admin/orders/{placed['id']}/gcode/{out['id']}")
    assert r.status_code == 200 and r.content == GCODE
    assert r.headers["content-disposition"].startswith("attachment;") and "cube.gcode" in r.headers["content-disposition"]


def db_total(client, order_id):
    with Session(client.app.state.engine) as s:
        return s.get(Order, order_id).total_cents


def test_ecart_au_dela_du_seuil_signale(admin, print_item):
    with_slicer(admin, FakeSlicer(seconds=36000, part=400))           # bien plus cher que l'estimation
    placed = order_and_send(admin, print_item)
    line = line_of(admin, placed["id"])
    assert line["confirm"] is True and line["firm"] > line["estimate"]
    assert db_total(admin, placed["id"]) == placed["totalCents"]
    assert admin.get("/api/admin/orders").json()["orders"][0]["priceToConfirm"] is True


def test_seuil_reglable(admin, print_item):
    state = admin.get("/api/admin/state").json()["printer"]
    assert state["priceTolerance"] == 15
    assert admin.put("/api/admin/printer", json={**state, "priceTolerance": 100}).status_code == 200
    assert admin.put("/api/admin/printer", json={**state, "priceTolerance": 101}).status_code == 422
    with_slicer(admin, FakeSlicer(seconds=3000, part=30))
    placed = order_and_send(admin, print_item)
    assert line_of(admin, placed["id"])["confirm"] is False


def test_une_piece_deja_tranchee_ne_l_est_pas_deux_fois(admin, print_item):
    slicer = with_slicer(admin, FakeSlicer())
    first = order_and_send(admin, print_item)
    second = order_and_send(admin, print_item)
    assert len(slicer.calls) == 1
    assert line_of(admin, first["id"])["gcode"] == line_of(admin, second["id"])["gcode"]
    order_and_send(admin, {**print_item, "options": {**print_item["options"], "infill": 0.5}})
    assert len(slicer.calls) == 2                                           # réglages différents : nouveau tranchage
    slicer.engine = "PrusaSlicer-2.9.0"
    order_and_send(admin, print_item)
    assert len(slicer.calls) == 3                                           # nouvelle version du moteur


def test_g_code_du_cache_disparu_la_piece_est_retranchee(admin, print_item):
    # Base restaurée sans les fichiers, ou dossier des fichiers remplacé : l'entrée du cache existe encore
    # mais son G-code non. La commande ne doit jamais pointer vers un fichier introuvable.
    slicer = with_slicer(admin, FakeSlicer())
    first = order_and_send(admin, print_item)
    files = admin.app.state.files
    files.delete(line_of(admin, first["id"])["gcode"])
    second = order_and_send(admin, print_item)
    assert len(slicer.calls) == 2
    gcode = line_of(admin, second["id"])["gcode"]
    assert files.path(gcode) is not None
    with Session(admin.app.state.engine) as s:
        assert [entry.gcode_key for entry in s.scalars(select(SliceCache))] == [gcode]


def test_service_en_panne_puis_repris_au_demarrage(admin, print_item):
    slicer = with_slicer(admin, FakeSlicer(error=SlicerUnavailable("connexion refusée")))
    placed = order_and_send(admin, print_item)
    line = line_of(admin, placed["id"])
    assert line["status"] == "unavailable" and line["verified"] is False and line["confirm"] is False
    slicer.error = None
    admin.app.state.slicing.resume()
    assert line_of(admin, placed["id"])["status"] == "done"


def test_piece_refusee_par_le_moteur(admin, print_item):
    with_slicer(admin, FakeSlicer(error=SlicerRefused("objet hors du plateau")))
    placed = order_and_send(admin, print_item)
    line = line_of(admin, placed["id"])
    assert line["status"] == "failed" and "hors du plateau" in line["message"] and line["confirm"] is True


def test_matiere_supprimee_entre_temps(admin, print_item):
    queue = admin.app.state.slicing
    placed = order_and_send(admin, {**print_item, "options": {**print_item["options"], "material": "tpu"}})
    admin.delete("/api/admin/materials/tpu")
    with_slicer(admin, FakeSlicer())
    queue.resume()
    assert line_of(admin, placed["id"])["status"] == "failed"


def test_lignes_ignorees_et_erreur_inattendue(admin, print_item, caplog, monkeypatch):
    queue = admin.app.state.slicing
    slicer = with_slicer(admin, FakeSlicer())
    queue.process(99999)                                                    # ligne inconnue
    placed = order_and_send(admin, print_item)
    with Session(admin.app.state.engine) as s:
        line_id = s.get(Order, placed["id"]).lines[0].id
    queue.process(line_id)                                                  # déjà tranchée : rien
    assert len(slicer.calls) == 1
    monkeypatch.setattr(queue.catalog, "get", lambda: 1 / 0)
    with Session(admin.app.state.engine) as s:
        s.get(OrderLine, line_id).slice_status = "pending"
        s.commit()
    queue.process(line_id)
    assert "erreur inattendue" in caplog.text


def test_file_en_tache_de_fond(admin, print_item):
    slicer = FakeSlicer()
    queue = admin.app.state.slicing
    queue.slicer = slicer                                                   # asynchrone, comme en production
    placed = order_and_send(admin, print_item)
    queue._pool.shutdown(wait=True)
    assert line_of(admin, placed["id"])["status"] == "done"


def test_supprimer_la_commande_efface_le_g_code_quand_plus_personne_ne_s_en_sert(admin, print_item):
    with_slicer(admin, FakeSlicer())
    first, second = order_and_send(admin, print_item), order_and_send(admin, print_item)
    gcode = line_of(admin, first["id"])["gcode"]
    files = admin.app.state.files
    assert files.path(gcode) is not None
    admin.delete(f"/api/admin/orders/{first['id']}")
    assert files.path(gcode) is not None                                    # encore utilisé par la 2e commande
    admin.delete(f"/api/admin/orders/{second['id']}")
    assert files.path(gcode) is None
    with Session(admin.app.state.engine) as s:
        assert s.scalars(select(SliceCache)).all() == []


def test_g_code_absent_ou_d_une_autre_commande(admin, print_item):
    placed = order_and_send(admin, print_item)
    line_id = admin.get("/api/admin/orders").json()["orders"][0]["lines"][0]["id"]
    assert admin.get(f"/api/admin/orders/{placed['id']}/gcode/{line_id}").status_code == 404
    assert admin.get(f"/api/admin/orders/00000000-0000-4000-8000-000000000000/gcode/{line_id}").status_code == 404
    with_slicer(admin, FakeSlicer())
    admin.app.state.slicing.resume()
    admin.post("/api/admin/logout")
    assert admin.get(f"/api/admin/orders/{placed['id']}/gcode/{line_id}").status_code == 401


@pytest.mark.parametrize("transform", [{"rotation": [400, 0, 0]}, {"scale": 0}, {"scale": 101}, {"rotation": [1, 2]}])
def test_orientation_et_echelle_bornees(client, print_item, transform):
    print_item["transform"] = transform
    assert client.post("/api/orders/quote", json={"items": [print_item]}).status_code == 422


# ── Client HTTP du service (réseau simulé) ─────────────────────────────────
class Response(io.BytesIO):
    def __init__(self, body: bytes, headers=None):
        super().__init__(body)
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_client_http_respecte_le_contrat():
    seen = []

    def opener(request, timeout):
        seen.append((request.full_url, request.get_method(), dict(request.header_items()), request.data, timeout))
        if request.full_url.endswith("/version"):
            return Response(json.dumps({"engine": "PrusaSlicer-2.8.1"}).encode())
        result = {"seconds": 12.5, "part_grams": 3, "support_grams": 0.5, "engine": "PrusaSlicer-2.8.1"}
        return Response(GCODE, {"X-Slice-Result": json.dumps(result)})

    slicer = HttpSlicer("http://tranchage:8200/", 42, opener=opener)
    assert slicer.version() == "PrusaSlicer-2.8.1"
    result, gcode = slicer.slice(STL, "stl", {"infill": 0.2})
    assert result == SliceResult(12.5, 3.0, 0.5, "PrusaSlicer-2.8.1") and gcode == GCODE
    url, method, headers, data, timeout = seen[1]
    assert url == "http://tranchage:8200/slice" and method == "POST" and data == STL and timeout == 42
    assert headers["X-file-ext"] == "stl" and json.loads(headers["X-slice-settings"]) == {"infill": 0.2}


@pytest.mark.parametrize("failure, expected", [
    (urllib.error.HTTPError("u", 422, "x", {}, io.BytesIO(b"hors plateau")), SlicerRefused),
    (urllib.error.HTTPError("u", 504, "x", {}, io.BytesIO(b"trop long")), SlicerUnavailable),
    (ConnectionRefusedError("refusé"), SlicerUnavailable),
])
def test_client_http_erreurs(failure, expected):
    def opener(request, timeout):
        raise failure

    with pytest.raises(expected):
        HttpSlicer("http://tranchage:8200", 5, opener=opener).version()


def test_reglages_et_empreinte():
    material = type("M", (), {"density": 1.24, "speed_factor": 1.0})
    quality = type("Q", (), {"layer": 0.2})
    printer = type("P", (), {"bed": (256, 256, 256), "line_width": 0.42, "walls": 3, "avg_speed": 55, "support_density": 0.15})
    spec = {"options": {"infill": 0.2, "withSupports": False}}                # ligne d'avant l'orientation
    settings = settings_for(spec, material, quality, printer)
    assert settings["rotation"] == [0, 0, 0] and settings["scale"] == 1.0
    base = fingerprint(STL, "stl", settings, "v1")
    assert base == fingerprint(STL, "stl", dict(reversed(list(settings.items()))), "v1")    # ordre indifférent
    assert base != fingerprint(STL + b" ", "stl", settings, "v1")
    assert base != fingerprint(STL, "stl", {**settings, "infill": 0.3}, "v1")
    assert base != fingerprint(STL, "stl", settings, "v2")


def test_configuration_du_service(monkeypatch):
    from app.settings import load_settings
    monkeypatch.setenv("SLICER_URL", " http://tranchage:8200 ")
    monkeypatch.setenv("SLICER_CONCURRENCY", "0")
    monkeypatch.setenv("SLICER_TIMEOUT", "90")
    s = load_settings()
    assert (s.slicer_url, s.slicer_concurrency, s.slicer_timeout) == ("http://tranchage:8200", 1, 90)
    client = admin_client(slicer_url="http://127.0.0.1:9")                 # service absent : rien ne plante
    assert client.app.state.slicing.enabled is True
