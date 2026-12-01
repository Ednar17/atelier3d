"""Service de tranchage : enveloppe HTTP minimale autour de PrusaSlicer en ligne de commande.

Programme séparé, dans son propre conteneur, joignable du seul backend (jamais publié). Le moteur
(PrusaSlicer, licence AGPL-3.0) est appelé comme un programme externe : aucun code n'est lié au site.

Contrat (fixe, voir docs/ARCHITECTURE.md) :
  GET  /version  → {"engine": "PrusaSlicer-2.8.1+..."}
  POST /slice    corps = fichier 3D brut ; en-têtes X-File-Ext (stl, stp, step, 3mf, obj) et
                 X-Slice-Settings (JSON, voir `check_settings`)
               → 200, corps = G-code ; en-tête X-Slice-Result = {"seconds", "part_grams",
                 "support_grams", "engine"}

Limites par tranchage : durée (SLICER_TIMEOUT), mémoire (SLICER_MEMORY_MB) et temps processeur
(SLICER_CPU_SECONDS), dossier de travail temporaire effacé, processus tué au dépassement ; nombre
de tranchages simultanés borné (SLICER_CONCURRENCY, 1 par défaut).

Bibliothèque standard seulement : l'image reste légère et sans dépendance à surveiller.
"""
import json
import math
import os
import re
import shlex
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

EXTENSIONS = ("stl", "stp", "step", "3mf", "obj")
FILAMENT_DIAMETER = 1.75  # mm
_TIME = re.compile(r"^; estimated printing time \(normal mode\) = (.+)$", re.MULTILINE)
_DURATION = re.compile(r"(\d+)\s*([dhms])")
_SUPPORT_TYPES = ("Support material", "Support material interface")


class SliceError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.status = status


def env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


# ── Réglages ───────────────────────────────────────────────────────────────
def _number(value, low: float, high: float, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise SliceError(f"réglage hors bornes : {name}")
    return float(value)


def check_settings(raw: dict) -> dict:
    """Valide les réglages reçus (bornes larges : le backend les a déjà contrôlés)."""
    try:
        printer, material = raw["printer"], raw["material"]
        bed = [_number(v, 10, 2000, "printer.bed") for v in printer["bed"]]
        if len(bed) != 3:
            raise SliceError("réglage hors bornes : printer.bed")
        rotation = [_number(v, -360, 360, "rotation") for v in raw["rotation"]]
        if len(rotation) != 3:
            raise SliceError("réglage hors bornes : rotation")
        if not isinstance(raw["supports"], bool):
            raise SliceError("réglage hors bornes : supports")
        return {
            "layer_height": _number(raw["layer_height"], 0.04, 1, "layer_height"),
            "infill": _number(raw["infill"], 0, 1, "infill"),
            "supports": raw["supports"],
            "rotation": rotation,
            "scale": _number(raw["scale"], 0.001, 100, "scale"),
            "density": _number(material["density"], 0.1, 25, "material.density"),
            "speed_factor": _number(material["speed_factor"], 0.1, 3, "material.speed_factor"),
            "bed": bed,
            "line_width": _number(printer["line_width"], 0.1, 2, "printer.line_width"),
            "walls": int(_number(printer["walls"], 1, 20, "printer.walls")),
            "avg_speed": _number(printer["avg_speed"], 5, 1000, "printer.avg_speed"),
            "support_density": _number(printer["support_density"], 0.01, 1, "printer.support_density"),
        }
    except (KeyError, TypeError) as error:
        raise SliceError("réglages incomplets") from error


def config_ini(s: dict) -> str:
    """Fichier de configuration PrusaSlicer, généré des réglages de l'administration (une seule source)."""
    x, y, z = s["bed"]
    speed = round(s["avg_speed"] * s["speed_factor"], 1)
    lines = {
        "layer_height": s["layer_height"],
        "first_layer_height": s["layer_height"],
        "fill_density": f"{round(s['infill'] * 100)}%",
        "perimeters": s["walls"],
        "extrusion_width": s["line_width"],
        "perimeter_extrusion_width": s["line_width"],
        "infill_extrusion_width": s["line_width"],
        "support_material": int(s["supports"]),
        "support_material_auto": 1,
        "support_material_spacing": round(s["line_width"] / s["support_density"], 2),
        "bed_shape": f"0x0,{x}x0,{x}x{y},0x{y}",
        "max_print_height": z,
        "filament_diameter": FILAMENT_DIAMETER,
        "filament_density": s["density"],
        "perimeter_speed": speed,
        "external_perimeter_speed": speed,
        "infill_speed": speed,
        "solid_infill_speed": speed,
        "top_solid_infill_speed": speed,
        "support_material_speed": speed,
        "use_relative_e_distances": 1,
        "gcode_comments": 0,
    }
    return "".join(f"{key} = {value}\n" for key, value in lines.items())


def command(binary: list[str], config: Path, model: Path, output: Path, s: dict) -> list[str]:
    rx, ry, rz = s["rotation"]
    return [*binary, "--export-gcode", "--load", str(config), "--rotate-x", str(rx), "--rotate-y", str(ry),
            "--rotate", str(rz), "--scale", str(s["scale"]), "--center", f"{s['bed'][0] / 2},{s['bed'][1] / 2}",
            "--output", str(output), str(model)]


# ── Lecture du G-code ──────────────────────────────────────────────────────
def parse_gcode(text: str, density: float) -> tuple[float, float, float]:
    """(secondes, grammes de pièce, grammes de supports) d'un G-code PrusaSlicer en extrusion relative."""
    match = _TIME.search(text)
    if not match:
        raise SliceError("durée absente du G-code", 500)
    units = {"d": 86400, "h": 3600, "m": 60, "s": 1}
    seconds = float(sum(int(n) * units[u] for n, u in _DURATION.findall(match.group(1))))
    part = support = 0.0
    kind = ""
    for line in text.splitlines():
        if line.startswith(";TYPE:"):
            kind = line[6:].strip()
        elif line.startswith(("G1 ", "G0 ")) and " E" in line:
            for word in line.split():
                if word.startswith("E"):
                    length = float(word[1:])
                    if length > 0:
                        if kind in _SUPPORT_TYPES:
                            support += length
                        else:
                            part += length
    grams_per_mm = math.pi * (FILAMENT_DIAMETER / 2) ** 2 / 1000 * density
    return seconds, part * grams_per_mm, support * grams_per_mm


# ── Moteur ─────────────────────────────────────────────────────────────────
def limits(memory_mb: int, cpu_seconds: int):  # pragma: no cover - exécuté dans le processus fils
    def apply():
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (memory_mb * 1024 * 1024,) * 2)
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
    return apply if sys.platform != "win32" else None


class Engine:
    def __init__(self, binary: list[str], timeout: int, memory_mb: int, cpu_seconds: int, concurrency: int):
        self.binary, self.timeout, self.memory_mb, self.cpu_seconds = binary, timeout, memory_mb, cpu_seconds
        self._slots = threading.BoundedSemaphore(concurrency)
        self._version = ""

    def version(self) -> str:
        if not self._version:
            out = subprocess.run([*self.binary, "--help"], capture_output=True, text=True, timeout=60)  # noqa: S603 (commande fixe, sans shell)
            first = (out.stdout or out.stderr).strip().splitlines()
            self._version = first[0].strip() if first else "inconnu"
        return self._version

    def slice(self, model: bytes, ext: str, settings: dict) -> tuple[dict, bytes]:
        if ext not in EXTENSIONS:
            raise SliceError("format refusé")
        s = check_settings(settings)
        with self._slots, tempfile.TemporaryDirectory(prefix="tranchage-") as work:
            folder = Path(work)
            model_path, config, output = folder / f"piece.{ext}", folder / "config.ini", folder / "piece.gcode"
            model_path.write_bytes(model)
            config.write_text(config_ini(s), encoding="utf-8")
            try:
                done = subprocess.run(command(self.binary, config, model_path, output, s), capture_output=True,  # noqa: S603 (sans shell, arguments en liste)
                                      text=True, timeout=self.timeout,
                                      preexec_fn=limits(self.memory_mb, self.cpu_seconds))
            except subprocess.TimeoutExpired as error:   # le processus est tué par subprocess.run
                raise SliceError("tranchage trop long", 504) from error
            if done.returncode != 0 or not output.is_file():
                raise SliceError("tranchage impossible : " + (done.stderr or done.stdout).strip()[-300:], 422)
            gcode = output.read_bytes()
        seconds, part, support = parse_gcode(gcode.decode("utf-8", "replace"), s["density"])
        return {"seconds": seconds, "part_grams": round(part, 3), "support_grams": round(support, 3),
                "engine": self.version()}, gcode


# ── HTTP ───────────────────────────────────────────────────────────────────
def make_handler(engine: Engine, max_bytes: int):
    class Handler(BaseHTTPRequestHandler):
        server_version = "tranchage"

        def log_message(self, *args):     # journal minimal : pas de détail de requête
            pass

        def reply(self, status: int, body: bytes, content_type: str, headers: dict | None = None):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def error(self, status: int, message: str):
            self.reply(status, json.dumps({"error": message}).encode(), "application/json")

        def do_GET(self):
            if self.path == "/version":
                return self.reply(200, json.dumps({"engine": engine.version()}).encode(), "application/json")
            if self.path == "/healthz":
                return self.reply(200, b'{"status":"ok"}', "application/json")
            self.error(404, "introuvable")

        def do_POST(self):
            if self.path != "/slice":
                return self.error(404, "introuvable")
            length = self.headers.get("Content-Length", "")
            if not length.isdigit() or not 0 < int(length) <= max_bytes:
                return self.error(413, "fichier absent ou trop volumineux")
            model = self.rfile.read(int(length))    # lu en entier avant toute réponse (taille déjà bornée)
            try:
                settings = json.loads(self.headers.get("X-Slice-Settings", "") or "null")
                if not isinstance(settings, dict):
                    raise SliceError("réglages absents")
                result, gcode = engine.slice(model, self.headers.get("X-File-Ext", ""), settings)
            except ValueError:
                return self.error(422, "réglages illisibles")
            except SliceError as error:
                return self.error(error.status, str(error))
            self.reply(200, gcode, "text/plain; charset=utf-8", {"X-Slice-Result": json.dumps(result)})

    return Handler


def main():  # pragma: no cover - point d'entrée du conteneur
    engine = Engine(shlex.split(os.environ.get("SLICER_BIN", "prusa-slicer")), env_int("SLICER_TIMEOUT", 300),
                    env_int("SLICER_MEMORY_MB", 1500), env_int("SLICER_CPU_SECONDS", 600), env_int("SLICER_CONCURRENCY", 1))
    server = ThreadingHTTPServer(("0.0.0.0", env_int("PORT", 8200)), make_handler(engine, env_int("MAX_FILE_MB", 100) * 1024 * 1024))  # noqa: S104 (réseau interne du conteneur)
    server.serve_forever()


if __name__ == "__main__":  # pragma: no cover
    main()
