"""Fichiers 3D envoyés par les clients à la commande.

Le devis se fait entièrement dans le navigateur ; le fichier d'origine n'est envoyé qu'une fois la
commande enregistrée, pour que l'atelier ait la pièce à imprimer. Règles :
- le nom stocké est tiré au hasard par le serveur : le nom donné par le client n'entre jamais dans
  un chemin (il est seulement gardé en base pour le téléchargement) ;
- le dossier n'est servi par aucune route publique : seul l'administrateur télécharge, par la route
  protégée de l'administration ;
- un fichier trop gros est refusé pendant la réception, et le morceau déjà écrit est effacé.
"""
import logging
import os
import re
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

log = logging.getLogger("atelier3d.files")

EXTENSIONS = ("stl", "stp", "step", "3mf", "obj")
_KEY = re.compile(r"^[0-9a-f]{32}\.(stl|stp|step|3mf|obj|gcode|jpg|png|webp)$")
_UNSAFE = re.compile(r'[\x00-\x1f\x7f/\\:*?"<>|]')


class TooLarge(Exception):
    pass


def extension(name: str) -> str | None:
    """Extension autorisée du nom donné par le client (en minuscules), sinon None."""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    return ext if ext in EXTENSIONS else None


def clean_name(name: str) -> str:
    """Nom proposé au téléchargement : sans chemin ni caractère spécial, longueur bornée."""
    return _UNSAFE.sub("_", name).strip(" .")[-120:] or "piece"


class FileStore:
    def __init__(self, directory: Path, max_bytes: int):
        self.directory, self.max_bytes = Path(directory), max_bytes
        self.directory.mkdir(parents=True, exist_ok=True)

    def path(self, key: str) -> Path | None:
        """Chemin d'un fichier reçu ; None pour une clé mal formée ou un fichier absent."""
        if not _KEY.fullmatch(key):
            return None
        path = self.directory / key
        return path if path.is_file() else None

    async def save(self, chunks: AsyncIterator[bytes], ext: str) -> tuple[str, int]:
        """Écrit le flux reçu sous un nom aléatoire. Renvoie (clé, taille). Rien ne reste en cas d'échec."""
        key = f"{uuid.uuid4().hex}.{ext}"
        target = self.directory / key
        size = 0
        try:
            # « x » : création exclusive, jamais d'écrasement d'un fichier existant.
            with open(target, "xb") as out:
                async for chunk in chunks:
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise TooLarge
                    out.write(chunk)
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
