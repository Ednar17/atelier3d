"""Crée l'empreinte du mot de passe administrateur.

    python -m app.admin_password        (depuis le dossier backend/)

Le mot de passe est demandé au clavier sans s'afficher, et n'est écrit nulle part.
Copiez la ligne obtenue dans le fichier .env (ou dans le coffre à secrets en production).
"""
import getpass
import sys

from .admin_auth import MIN_PASSWORD_LENGTH, hash_password


def main() -> int:
    password = getpass.getpass(f"Mot de passe administrateur ({MIN_PASSWORD_LENGTH} caractères minimum) : ")
    if password != getpass.getpass("Confirmez : "):
        print("Les deux saisies diffèrent.", file=sys.stderr)
        return 1
    try:
        print(f"ADMIN_PASSWORD_HASH={hash_password(password)}")
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
