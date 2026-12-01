"""Service de tranchage, avec un faux PrusaSlicer (le vrai n'est utilisé que dans l'image Docker)."""
import json
import math
import sys
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from slicer.service import (Engine, SliceError, check_settings, command, config_ini, env_int, limits, make_handler,
                            parse_gcode)

FAKE = [sys.executable, str(Path(__file__).with_name("faux_trancheur.py"))]
SETTINGS = {
    "layer_height": 0.2, "infill": 0.2, "supports": True, "rotation": [90, 0, 45], "scale": 2.0,
    "material": {"density": 1.24, "speed_factor": 1.0},
    "printer": {"bed": [256, 256, 256], "line_width": 0.42, "walls": 3, "avg_speed": 55, "support_density": 0.15},
}
GRAMS_PER_MM = math.pi * 0.875 ** 2 / 1000 * 1.24


@pytest.fixture
def engine():
    return Engine(FAKE, timeout=30, memory_mb=1500, cpu_seconds=600, concurrency=1)


@pytest.fixture
def server(engine):
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(engine, max_bytes=1000))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def call(url, path, body=None, headers=None):
    request = urllib.request.Request(url + path, data=body, headers=headers or {}, method="POST" if body is not None else "GET")  # noqa: S310 (serveur de test local)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            return response.status, response.headers, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers, error.read()


# ── Unitaire ───────────────────────────────────────────────────────────────
def test_reglages_valides_et_bornes():
    s = check_settings(SETTINGS)
    assert s["walls"] == 3 and s["bed"] == [256, 256, 256] and s["rotation"] == [90, 0, 45]
    for path, value in ((("layer_height",), 2), (("infill",), -1), (("supports",), "oui"), (("rotation",), [1, 2]),
                        (("printer", "bed"), [256, 256]), (("printer", "walls"), True), (("scale",), "2")):
        broken = json.loads(json.dumps(SETTINGS))
        target = broken
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = value
        with pytest.raises(SliceError):
            check_settings(broken)
    with pytest.raises(SliceError):
        check_settings({"layer_height": 0.2})


def test_configuration_generee_des_reglages_de_l_administration():
    ini = config_ini(check_settings(SETTINGS))
    for line in ("layer_height = 0.2", "fill_density = 20%", "perimeters = 3", "support_material = 1",
                 "bed_shape = 0x0,256.0x0,256.0x256.0,0x256.0", "filament_density = 1.24", "use_relative_e_distances = 1",
                 "perimeter_speed = 55.0", "support_material_spacing = 2.8"):
        assert line in ini


def test_ligne_de_commande(tmp_path):
    cmd = command(["prusa-slicer"], tmp_path / "c.ini", tmp_path / "p.stl", tmp_path / "p.gcode", check_settings(SETTINGS))
    assert cmd[:2] == ["prusa-slicer", "--export-gcode"]
    assert cmd[cmd.index("--rotate-x") + 1] == "90.0" and cmd[cmd.index("--rotate") + 1] == "45.0"
    assert cmd[cmd.index("--scale") + 1] == "2.0" and cmd[-1].endswith("p.stl")


def test_lecture_du_g_code():
    text = (";TYPE:Perimeter\nG1 X1 E10\nG1 E-2\n;TYPE:Support material\nG1 X2 E4\nM107\nG1 X3\n"
            "; estimated printing time (normal mode) = 1d 2h 3m 4s\n")
    seconds, part, support = parse_gcode(text, 1.24)
    assert seconds == 86400 + 2 * 3600 + 3 * 60 + 4
    assert part == pytest.approx(10 * GRAMS_PER_MM) and support == pytest.approx(4 * GRAMS_PER_MM)
    with pytest.raises(SliceError):
        parse_gcode("G1 E1\n", 1.24)


def test_reglage_par_variable_d_environnement(monkeypatch):
    monkeypatch.setenv("SLICER_CONCURRENCY", "3")
    assert env_int("SLICER_CONCURRENCY", 1) == 3 and env_int("ABSENTE_XYZ", 7) == 7


def test_limites_du_processus_selon_le_systeme():
    assert (limits(100, 10) is None) == (sys.platform == "win32")


# ── Moteur (faux PrusaSlicer) ──────────────────────────────────────────────
def test_tranchage_et_nettoyage(engine, tmp_path, monkeypatch):
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    result, gcode = engine.slice(b"solid cube\nendsolid\n", "stl", SETTINGS)
    assert result["seconds"] == 120 and result["engine"] == "PrusaSlicer-2.8.1+factice based on Slic3r"
    assert result["part_grams"] == pytest.approx(12.5 * GRAMS_PER_MM, abs=1e-3)
    assert result["support_grams"] == pytest.approx(6 * GRAMS_PER_MM, abs=1e-3)
    assert b"estimated printing time" in gcode
    assert list(tmp_path.iterdir()) == []                                  # dossier de travail effacé


@pytest.mark.parametrize("flag", ["--echec", "--vide"])
def test_echecs_du_moteur(flag):
    with pytest.raises(SliceError) as error:
        Engine([*FAKE, flag], 30, 1500, 600, 1).slice(b"x", "stl", SETTINGS)
    assert error.value.status == 422 and "tranchage impossible" in str(error.value)


def test_format_refuse(engine):
    with pytest.raises(SliceError):
        engine.slice(b"x", "exe", SETTINGS)


def test_tranchage_trop_long_tue():
    slow = Engine([*FAKE, "--lent"], timeout=1, memory_mb=1500, cpu_seconds=600, concurrency=1)
    with pytest.raises(SliceError) as error:
        slow.slice(b"x", "stl", SETTINGS)
    assert error.value.status == 504


def test_version_inconnue(tmp_path):
    silent = tmp_path / "muet.py"
    silent.write_text("pass\n")
    assert Engine([sys.executable, str(silent)], 30, 1500, 600, 1).version() == "inconnu"


# ── HTTP ───────────────────────────────────────────────────────────────────
def test_contrat_http(server):
    status, _, body = call(server, "/version")
    assert status == 200 and json.loads(body)["engine"].startswith("PrusaSlicer")
    assert call(server, "/healthz")[0] == 200
    status, headers, body = call(server, "/slice", b"solid\n", {"X-File-Ext": "stl", "X-Slice-Settings": json.dumps(SETTINGS)})
    assert status == 200 and b"estimated printing time" in body
    assert json.loads(headers["X-Slice-Result"])["seconds"] == 120


@pytest.mark.parametrize("path, body, headers, status", [
    ("/inconnu", None, {}, 404),
    ("/inconnu", b"", {}, 404),
    ("/slice", b"x", {"X-File-Ext": "stl", "X-Slice-Settings": "{pas du json"}, 422),
    ("/slice", b"x", {"X-File-Ext": "stl", "X-Slice-Settings": "[1]"}, 422),
    ("/slice", b"x", {"X-File-Ext": "stl"}, 422),
    ("/slice", b"x", {"X-File-Ext": "exe", "X-Slice-Settings": json.dumps(SETTINGS)}, 422),
])
def test_requetes_refusees(server, path, body, headers, status):
    assert call(server, path, body, headers)[0] == status


def test_fichier_trop_gros_refuse_avant_lecture(server):
    import http.client
    host, port = server.removeprefix("http://").split(":")
    connection = http.client.HTTPConnection(host, int(port), timeout=10)
    connection.putrequest("POST", "/slice")
    connection.putheader("Content-Length", "5000")             # annoncé, jamais envoyé : refusé sans attendre
    connection.endheaders()
    assert connection.getresponse().status == 413
    connection.close()


# ── Pièces de référence (contrôle de version du moteur) ─────────────────────
def test_controle_des_pieces_de_reference(engine, tmp_path, monkeypatch, capsys):
    from slicer import check_reference
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(engine, max_bytes=10**6))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    server = f"http://127.0.0.1:{httpd.server_address[1]}"
    reference = tmp_path / "reference.json"
    data = json.loads(check_reference.REFERENCE.read_text(encoding="utf-8"))
    for part in data["parts"]:                                            # comme avant le premier relevé
        part["expected"] = {key: None for key in part["expected"]}
    reference.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(check_reference, "REFERENCE", reference)
    assert check_reference.main(["x", server]) == 1                       # valeurs pas encore enregistrées
    assert "à enregistrer" in capsys.readouterr().out
    assert check_reference.main(["x", server, "--record"]) == 0
    assert check_reference.main(["x", server]) == 0                       # même moteur : identique
    recorded = json.loads(reference.read_text(encoding="utf-8"))
    recorded["parts"][0]["expected"]["seconds"] *= 2
    reference.write_text(json.dumps(recorded), encoding="utf-8")
    assert check_reference.main(["x", server]) == 1                       # le moteur a changé : écart signalé
    assert "ÉCART seconds" in capsys.readouterr().out
    recorded["parts"][0]["settings"]["layer_height"] = 9                  # refusé par le service
    reference.write_text(json.dumps(recorded), encoding="utf-8")
    before = reference.read_text(encoding="utf-8")
    assert check_reference.main(["x", server, "--record"]) == 1
    out = capsys.readouterr().out
    assert "REFUSÉ (422)" in out and "layer_height" in out                # le motif du refus est affiché
    assert reference.read_text(encoding="utf-8") == before                # rien d'enregistré après un refus
    httpd.shutdown()
    httpd.server_close()
