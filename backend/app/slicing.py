"""Prix ferme par un vrai tranchage, sans trancheur dans le site.

Le moteur tourne dans un service séparé (dossier `slicer/`, son propre conteneur, réseau interne).
Le site ne connaît que ce contrat :
  entrée  : fichier 3D + réglages (matière, couche, remplissage, supports, orientation, échelle, machine)
  sortie  : secondes, grammes de pièce, grammes de supports, version du moteur (+ le G-code produit)

Parcours : rien n'est tranché tant que le client ne commande pas. Quand le fichier d'une ligne arrive
(axe « envoi du fichier »), la ligne part dans une file ; un nombre borné de tranchages tourne en
tâche de fond, jamais pendant une requête HTTP. Le résultat est relu ensuite (onglet Commandes).

- Une empreinte (fichier + réglages + version du moteur) évite de trancher deux fois la même pièce.
- Le prix ferme est noté sur la ligne, qui passe `verified` à vrai. S'il s'écarte de l'estimation au-delà
  du seuil réglé, la commande est marquée « prix à confirmer » : le montant facturé ne change JAMAIS
  en silence, c'est le gérant qui décide avec le client.
- Service absent ou en panne : la ligne reste « mesures à vérifier », le site fonctionne comme avant.
"""
import hashlib
import json
import logging
import threading
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from .catalog import CatalogCache
from .files import FileStore
from .models import OrderLine, SliceCache
from .pricing import firm_fdm

log = logging.getLogger("atelier3d.slicing")


class SlicerUnavailable(Exception):
    """Service injoignable ou en panne : on réessaiera, l'estimation reste en place."""


class SlicerRefused(Exception):
    """Le moteur refuse la pièce (hors plateau, maillage illisible…) : le gérant doit regarder."""


@dataclass(frozen=True)
class SliceResult:
    seconds: float
    part_grams: float
    support_grams: float
    engine: str


class Slicer(Protocol):
    def version(self) -> str: ...

    def slice(self, model: bytes, ext: str, settings: dict) -> tuple[SliceResult, bytes]: ...


class HttpSlicer:
    """Client du service de tranchage (contrat décrit dans slicer/service.py)."""

    def __init__(self, url: str, timeout: float, opener=urllib.request.urlopen):
        self.url, self.timeout, self._open = url.rstrip("/"), timeout, opener

    def _call(self, request: urllib.request.Request):
        try:
            return self._open(request, timeout=self.timeout)
        except urllib.error.HTTPError as error:
            message = error.read().decode("utf-8", "replace")[:300]
            if 400 <= error.code < 500:
                raise SlicerRefused(message) from error
            raise SlicerUnavailable(f"{error.code} {message}") from error
        except OSError as error:
            raise SlicerUnavailable(str(error)) from error

    def version(self) -> str:
        with self._call(urllib.request.Request(f"{self.url}/version")) as response:  # noqa: S310 (adresse de la configuration)
            return str(json.loads(response.read())["engine"])

    def slice(self, model: bytes, ext: str, settings: dict) -> tuple[SliceResult, bytes]:
        request = urllib.request.Request(  # noqa: S310 (adresse de la configuration, réseau interne)
            f"{self.url}/slice", data=model, method="POST",
            headers={"Content-Type": "application/octet-stream", "X-File-Ext": ext, "X-Slice-Settings": json.dumps(settings)})
        with self._call(request) as response:
            result = json.loads(response.headers["X-Slice-Result"])
            return SliceResult(float(result["seconds"]), float(result["part_grams"]), float(result["support_grams"]),
                               str(result["engine"])), response.read()


def settings_for(spec: dict, material, quality, printer) -> dict:
    """Réglages du tranchage, tirés de la ligne commandée et des réglages de l'administration."""
    options, transform = spec["options"], spec.get("transform") or {}
    return {
        "layer_height": quality.layer,
        "infill": options["infill"],
        "supports": options["withSupports"],
        "rotation": list(transform.get("rotation", (0, 0, 0))),
        "scale": transform.get("scale", 1.0),
        "material": {"density": material.density, "speed_factor": material.speed_factor},
        "printer": {"bed": list(printer.bed), "line_width": printer.line_width, "walls": printer.walls,
                    "avg_speed": printer.avg_speed, "support_density": printer.support_density},
    }


def fingerprint(model: bytes, ext: str, settings: dict, engine: str) -> str:
    digest = hashlib.sha256(model)
    digest.update(json.dumps([ext, settings, engine], sort_keys=True).encode())
    return digest.hexdigest()


class SliceQueue:
    """File de tranchage en tâche de fond, à parallélisme borné (concurrency, 1 par défaut)."""

    def __init__(self, session_factory: sessionmaker[Session], catalog: CatalogCache, files: FileStore,
                 slicer: Slicer | None, concurrency: int = 1):
        self.session_factory, self.catalog, self.files, self.slicer = session_factory, catalog, files, slicer
        self._pool = ThreadPoolExecutor(max_workers=concurrency, thread_name_prefix="tranchage")
        self._lock = threading.Lock()      # une empreinte n'est calculée qu'une fois, même en parallèle
        self.synchronous = False           # tests : traitement immédiat, dans le fil de l'appelant

    @property
    def enabled(self) -> bool:
        return self.slicer is not None

    def submit(self, line_id: int) -> None:
        if not self.enabled:
            return
        if self.synchronous:
            self.process(line_id)
        else:
            self._pool.submit(self.process, line_id)

    def resume(self) -> None:
        """Au démarrage : reprend les lignes reçues mais pas encore tranchées (service absent, arrêt…)."""
        if not self.enabled:
            return
        with self.session_factory() as session:
            ids = session.scalars(select(OrderLine.id).where(
                OrderLine.type == "print", OrderLine.file_key != "", OrderLine.slice_status.in_(("", "pending", "unavailable")))).all()
        for line_id in ids:
            self.submit(line_id)

    def process(self, line_id: int) -> None:
        """Tranche une ligne et enregistre son prix ferme. Ne lève jamais : tout échec est noté."""
        try:
            with self.session_factory() as session:
                line = session.get(OrderLine, line_id)
                if line is None or line.slice_status == "done" or not line.file_key:
                    return
                self._slice_line(session, line)
                session.commit()
        except Exception:
            log.exception("tranchage : erreur inattendue sur la ligne %s", line_id)

    def _slice_line(self, session: Session, line: OrderLine) -> None:
        catalog = self.catalog.get()
        spec = line.spec
        material = catalog.find("materials", spec["options"]["material"])
        quality = catalog.find("qualities", spec["options"]["quality"])
        path = self.files.path(line.file_key)
        if material is None or quality is None or path is None:
            line.slice_status, line.slice_message = "failed", "Matière, qualité ou fichier introuvable."
            return
        settings = settings_for(spec, material, quality, catalog.printer)
        ext = line.file_key.rsplit(".", 1)[1]
        model = path.read_bytes()
        try:
            with self._lock:
                engine = self.slicer.version()
                key = fingerprint(model, ext, settings, engine)
                cached = session.get(SliceCache, key)
                # Entrée dont le G-code a disparu (base restaurée sans les fichiers, dossier remplacé) :
                # on retranche plutôt que de lier la commande à un fichier introuvable.
                if cached is not None and self.files.path(cached.gcode_key) is None:
                    session.delete(cached)
                    session.flush()
                    cached = None
                if cached is None:
                    result, gcode = self.slicer.slice(model, ext, settings)
                    cached = SliceCache(key=key, seconds=result.seconds, part_grams=result.part_grams,
                                        support_grams=result.support_grams, engine=result.engine,
                                        gcode_key=self.files.save_bytes(gcode, "gcode"))
                    session.add(cached)
                    session.flush()
        except SlicerUnavailable as error:
            log.warning("tranchage : service indisponible (%s), estimation conservée", error)
            line.slice_status, line.slice_message = "unavailable", "Service de tranchage indisponible."
            return
        except SlicerRefused as error:
            line.slice_status, line.slice_message = "failed", f"Pièce refusée par le trancheur : {error}"[:300]
            line.order.price_to_confirm = True
            return
        firm = firm_fdm(part_grams=cached.part_grams, support_grams=cached.support_grams, seconds=cached.seconds,
                        material=material, qty=line.qty, printer=catalog.printer, pricing=catalog.pricing)
        line.slice_status, line.slice_message = "done", ""
        line.firm_unit_cents, line.firm_total_cents = firm.unit_cents, firm.total_cents
        line.slice_seconds, line.slice_grams = firm.seconds, cached.part_grams + cached.support_grams
        line.engine_version, line.gcode_key, line.verified = cached.engine, cached.gcode_key, True
        order = line.order
        if abs(firm.total_cents - line.total_cents) > line.total_cents * catalog.printer.price_tolerance / 100:
            order.price_to_confirm = True     # jamais facturé plus cher en silence : le gérant confirme
        order.needs_review = any(not other.verified for other in order.lines)
        log.info("tranchage : ligne %s, prix ferme %s (estimé %s)", line.id, firm.total_cents, line.total_cents)


def orphan_gcode(session: Session, keys: list[str]) -> list[str]:
    """Après la suppression d'une commande (lignes déjà retirées de la session) : retire du cache les
    G-code qui ne servent plus à aucune ligne et renvoie leurs clés, à effacer du disque après la
    validation. Le fichier d'un client ne survit pas à sa commande."""
    orphans = []
    for key in sorted(set(keys)):
        if session.scalar(select(func.count()).select_from(OrderLine).where(OrderLine.gcode_key == key)) == 0:
            for entry in session.scalars(select(SliceCache).where(SliceCache.gcode_key == key)):
                session.delete(entry)
            orphans.append(key)
    return orphans
