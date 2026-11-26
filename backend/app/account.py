"""Compte de l'administrateur : identifiants en vigueur et changement par l'intéressé.

Au départ, les identifiants viennent de la configuration (ADMIN_USERNAME, ADMIN_PASSWORD_HASH),
posés à l'installation. Dès que l'administrateur les change depuis l'écran « Compte », ils sont
conservés en base et ceux de la configuration ne servent plus.

Tant que le compte vient de la configuration, il est signalé « provisoire » : l'écran
d'administration invite à choisir ses propres identifiants.
"""
import hmac
from dataclasses import dataclass

from sqlalchemy.orm import Session

from .admin_auth import hash_password, verify_password
from .models import AdminAccount
from .settings import Settings


class AccountError(Exception):
    def __init__(self, message: str, status: int = 422):
        super().__init__(message)
        self.message, self.status = message, status


@dataclass(frozen=True)
class Credentials:
    username: str
    password_hash: str
    provisional: bool     # vrai tant que l'administrateur n'a pas choisi ses propres identifiants

    @property
    def enabled(self) -> bool:
        return bool(self.password_hash)


def current_credentials(session: Session, settings: Settings) -> Credentials:
    account = session.get(AdminAccount, 1)
    if account is not None:
        return Credentials(account.username, account.password_hash, provisional=False)
    return Credentials(settings.admin_username, settings.admin_password_hash, provisional=True)


def check_login(credentials: Credentials, username: str, password: str) -> bool:
    """Compare identifiant ET mot de passe sans s'arrêter au premier faux : le temps de réponse
    ne révèle pas lequel des deux est erroné."""
    same_user = hmac.compare_digest(username.strip().lower().encode(), credentials.username.lower().encode())
    same_password = verify_password(password, credentials.password_hash)
    return same_user and same_password


def change_credentials(session: Session, settings: Settings, *, current_password: str,
                       username: str, new_password: str | None) -> Credentials:
    """Remplace l'identifiant et, s'il est fourni, le mot de passe. Exige le mot de passe actuel.

    Changer le mot de passe invalide toutes les sessions ouvertes (leur signature en dépend).
    L'appelant valide la transaction.
    """
    credentials = current_credentials(session, settings)
    if not verify_password(current_password, credentials.password_hash):
        raise AccountError("Mot de passe actuel incorrect.", 403)
    if new_password is None and username == credentials.username and not credentials.provisional:
        raise AccountError("Aucun changement demandé.")
    if new_password is None and credentials.provisional:
        raise AccountError("Choisissez un nouveau mot de passe pour remplacer le mot de passe provisoire.")
    if new_password is not None and verify_password(new_password, credentials.password_hash):
        raise AccountError("Le nouveau mot de passe doit être différent de l'actuel.")
    # La longueur minimale est déjà imposée par le schéma d'entrée ; hash_password la revérifie.
    new_hash = hash_password(new_password) if new_password is not None else credentials.password_hash

    account = session.get(AdminAccount, 1)
    if account is None:
        account = AdminAccount(id=1)
        session.add(account)
    account.username, account.password_hash = username, new_hash
    session.flush()
    return Credentials(username, new_hash, provisional=False)
