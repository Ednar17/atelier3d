"""Fichiers 3D envoyés par les clients à la commande.

Le devis se fait entièrement dans le navigateur ; le fichier d'origine n'est envoyé qu'une fois la
commande enregistrée, pour que l'atelier ait la pièce à imprimer. Règles :
- le nom stocké est tiré au hasard par le serveur : le nom donné par le client n'entre jamais dans
  un chemin (il est seulement gardé en base pour le téléchargement) ;
- le dossier n'est servi par aucune route publique : seul l'administrateur télécharge, par la route
  protégée de l'administration ;
- un fichier trop gros est refusé pendant la réception, et le morceau déjà écrit est effacé.
"""
import asyncio
import logging
import os
import re
import shutil
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

log = logging.getLogger("atelier3d.files")

EXTENSIONS = ("stl", "stp", "step", "3mf", "obj")
_KEY = re.compile(r"^[0-9a-f]{32}\.(stl|stp|step|3mf|obj|gcode|jpg|png|webp)$")
_UNSAFE = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]')


class TooLarge(Exception):
    pass


class DiskFull(Exception):
    """Moins de place libre que la réserve : on refuse plutôt que de remplir le disque (base comprise)."""


class BadContent(Exception):
    """Contenu vide ou qui contredit de façon certaine le format annoncé par l'extension."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


# Débuts d'exécutables et d'archives (Windows, Linux, macOS, zip, rar, 7z, gzip).
_FOREIGN = (b"MZ", b"\x7fELF", b"PK\x03\x04", b"PK\x05\x06", b"Rar!", b"7z\xbc\xaf\x27\x1c", b"\x1f\x8b",
            b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf")
_HEAD = 4096                       # octets gardés du début du fichier : jamais le fichier entier
_TEXT = ("obj", "step", "stp")     # formats texte (le STL peut être l'un ou l'autre)


def _start(head: bytes) -> bytes:
    """Début significatif d'un fichier texte : sans BOM UTF-8 ni blancs en tête."""
    return head.removeprefix(b"\xef\xbb\xbf").lstrip()


def _utf16_text(head: bytes) -> bool:
    """Début lisible comme un texte UTF-16 (avec ou sans BOM). Un STL binaire ne l'est jamais : son compteur
    de triangles (octets 80 à 83) et ses coordonnées donnent des caractères de contrôle (U+0000…)."""
    for encoding in ("utf-16-le", "utf-16-be"):
        text = head[:len(head) // 2 * 2].decode(encoding, errors="replace").lstrip("﻿")
        if all(char.isprintable() or char in "\r\n\t" for char in text):
            return True
    return False


class ContentCheck:
    """Contrôle, au fil de la réception, que le contenu ne contredit pas son extension. Dans le doute, on
    accepte : un vrai client ne doit jamais être refusé à tort. La géométrie n'est pas mesurée ici."""

    def __init__(self, ext: str):
        self.ext, self.head, self.size, self.nul, self.checked = ext, b"", 0, False, False

    def feed(self, chunk: bytes) -> None:
        self.size += len(chunk)
        if len(self.head) < _HEAD:
            self.head += chunk[:_HEAD - len(self.head)]
        # Aucun modèle légitime ne commence ainsi, pas même un STL binaire (en-tête libre, mais jamais
        # celui d'un exécutable ou d'une archive) : refusé même complété à une taille de STL cohérente.
        if self.ext != "3mf" and self.head.startswith(_FOREIGN):
            raise BadContent(f"Ce fichier .{self.ext} est un exécutable ou une archive, pas un fichier "
                             f"{self.ext.upper()}.")
        self.nul = self.nul or b"\x00" in chunk
        if self.nul and self.ext in _TEXT:
            raise BadContent(f"Contenu binaire dans un fichier .{self.ext}, qui est un format texte.")
        if not self.checked and len(self.head) >= _HEAD:
            self._check_head()

    def _check_head(self) -> None:
        self.checked = True
        if self.ext == "3mf" and not self.head.startswith((b"PK\x03\x04", b"PK\x07\x08")):
            raise BadContent("Ce fichier .3mf n'est pas une archive zip : un 3MF en est toujours une.")
        if self.ext in ("step", "stp") and not _start(self.head).startswith(b"ISO-10303-21"):
            raise BadContent(f"Ce fichier .{self.ext} n'a pas l'en-tête ISO-10303-21 d'un fichier STEP.")

    def finish(self) -> None:
        if self.size == 0:
            raise BadContent("Le fichier est vide.")
        if not self.checked:
            self._check_head()
        if self.ext == "stl":
            # Binaire : 84 octets d'en-tête puis 50 par triangle, au moins un. Le compteur de triangles
            # (octets 80 à 83) n'est pas exigé : des exportateurs l'écrivent faux, et les trancheurs lisent
            # d'après la taille. Un octet nul au moins : un texte quelconque n'en contient pas, sauf en UTF-16,
            # reconnu à son début (V2).
            binary = (self.nul and self.size >= 134 and (self.size - 84) % 50 == 0
                      and not _utf16_text(self.head))
            text = not self.nul and _start(self.head)[:5].lower() == b"solid"
            if not (binary or text):
                raise BadContent("Ce fichier .stl n'est ni un STL binaire cohérent ni un STL texte.")


def extension(name: str) -> str | None:
    """Extension autorisée du nom donné par le client (en minuscules), sinon None."""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return ext if ext in EXTENSIONS else None


def clean_name(name: str) -> str:
    """Nom proposé au téléchargement : sans chemin ni caractère spécial, longueur bornée."""
    return _UNSAFE.sub("_", name).strip(" .")[-120:] or "piece"


class KeyedLock:
    """Un verrou par clé (ici : la commande), oublié dès que personne ne le tient ni ne l'attend.
    Les envois d'une même commande passent l'un après l'autre : chacun lit le reste du quota après
    l'enregistrement du précédent. Valable pour un processus (une instance, comme la limite de débit)."""

    def __init__(self):
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    def waiting(self, key: str) -> bool:
        """Vrai si quelqu'un attend son tour pour cette clé (pour les tests)."""
        entry = self._locks.get(key)
        return entry is not None and entry[1] > 1

    @asynccontextmanager
    async def hold(self, key: str):
        lock, users = self._locks.get(key, (None, 0))
        lock = lock or asyncio.Lock()
        self._locks[key] = (lock, users + 1)
        try:
            async with lock:
                yield
        finally:
            lock, users = self._locks[key]
            if users == 1:
                del self._locks[key]
            else:
                self._locks[key] = (lock, users - 1)


class FileStore:
    def __init__(self, directory: Path, max_bytes: int, min_free_bytes: int = 0):
        self.directory, self.max_bytes, self.min_free_bytes = Path(directory), max_bytes, min_free_bytes
        self.directory.mkdir(parents=True, exist_ok=True)

    def free_bytes(self) -> int:
        return shutil.disk_usage(self.directory).free

    def path(self, key: str) -> Path | None:
        """Chemin d'un fichier reçu ; None pour une clé mal formée ou un fichier absent."""
        if not _KEY.fullmatch(key):
            return None
        path = self.directory / key
        return path if path.is_file() else None

    async def save(self, chunks: AsyncIterator[bytes], ext: str, limit: int | None = None) -> tuple[str, int]:
        """Écrit le flux reçu sous un nom aléatoire. Renvoie (clé, taille). Rien ne reste en cas d'échec.
        `limit` : plafond plus bas que la taille maximale (reste du quota d'une commande)."""
        if self.free_bytes() < self.min_free_bytes:
            raise DiskFull
        cap = self.max_bytes if limit is None else min(limit, self.max_bytes)
        key = f"{uuid.uuid4().hex}.{ext}"
        target = self.directory / key
        size, check = 0, ContentCheck(ext)
        try:
            # « x » : création exclusive, jamais d'écrasement d'un fichier existant.
            with open(target, "xb") as out:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > cap:
                        raise TooLarge
                    check.feed(chunk)
                    out.write(chunk)
                check.finish()
        except BaseException:
            target.unlink(missing_ok=True)
            raise
        return key, size

    def save_bytes(self, data: bytes, ext: str) -> str:
        """Range un contenu produit par le serveur (G-code) sous un nom aléatoire. Renvoie la clé."""
        key = f"{uuid.uuid4().hex}.{ext}"
        (self.directory / key).write_bytes(data)
        return key

    def delete(self, key: str) -> None:
        """Efface un fichier (commande supprimée, enregistrement raté). Une erreur est journalisée, pas propagée."""
        if not _KEY.fullmatch(key):
            return
        try:
            os.remove(self.directory / key)
        except FileNotFoundError:
            pass
        except OSError:
            log.exception("fichier client impossible à effacer : %s", key)
