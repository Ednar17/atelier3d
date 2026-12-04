"""Authentification de l'administrateur : un seul compte, protégé par mot de passe.

- Le mot de passe n'est jamais stocké : seule son empreinte scrypt (lente à tester, donc
  coûteuse à casser) figure dans la configuration, via ADMIN_PASSWORD_HASH.
- Après connexion, le navigateur reçoit un jeton signé (HMAC-SHA256) dans un cookie HttpOnly
  (illisible par le JavaScript), SameSite=Strict (jamais envoyé depuis un autre site) et
  limité à /api/admin.
- La clé de signature est tirée au hasard au démarrage et ne quitte jamais la mémoire : qui lit
  l'empreinte (.env, base, sauvegarde) ne peut pas fabriquer de jeton. Elle est liée à l'empreinte :
  changer le mot de passe invalide tous les jetons déjà émis. Une déconnexion révoque le jeton.
- Coût : un redémarrage ferme toutes les sessions (le gérant se reconnecte) ; avec plusieurs instances,
  un jeton n'est reconnu que par celle qui l'a émis (répartiteur à affinité nécessaire).
"""
import hashlib
import hmac
import math
import secrets
import time

COOKIE = "atelier_admin"
_N, _R, _P, _LEN = 2**14, 8, 1, 32   # paramètres scrypt (recommandation OWASP minimale)
MIN_PASSWORD_LENGTH = 12


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=_N, r=_R, p=_P, dklen=_LEN)


def hash_password(password: str) -> str:
    """Empreinte à placer dans ADMIN_PASSWORD_HASH. Format : scrypt:<sel>:<empreinte> (hexadécimal)."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"Mot de passe trop court : {MIN_PASSWORD_LENGTH} caractères minimum.")
    salt = secrets.token_bytes(16)
    return f"scrypt:{salt.hex()}:{_scrypt(password, salt).hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored.split(":")
        salt, expected = bytes.fromhex(salt_hex), bytes.fromhex(digest_hex)
    except ValueError:
        return False
    if scheme != "scrypt" or not expected or len(password) > 1024:
        return False
    # Comparaison à temps constant : la durée de la réponse ne révèle rien de l'empreinte.
    return hmac.compare_digest(_scrypt(password, salt), expected)


class AdminSessions:
    """Émet, vérifie et révoque les jetons de session, avec une clé connue de ce seul processus."""

    def __init__(self, secret: bytes | None = None):
        self._secret = secret or secrets.token_bytes(32)
        self._revoked: dict[str, int] = {}       # aléa du jeton → expiration (oublié une fois expiré)

    def _key(self, stored_hash: str) -> bytes:
        return hmac.new(self._secret, b"atelier3d-admin-session:" + stored_hash.encode(), hashlib.sha256).digest()

    def issue(self, stored_hash: str, lifetime_seconds: float, now: float | None = None) -> str:
        # Arrondi à la seconde SUPÉRIEURE : tronquer raccourcirait la session de presque une seconde.
        expires = math.ceil((time.time() if now is None else now) + lifetime_seconds)
        payload = f"{expires}.{secrets.token_hex(16)}"
        signature = hmac.new(self._key(stored_hash), payload.encode(), hashlib.sha256).hexdigest()
        return f"{payload}.{signature}"

    def is_valid(self, token: str | None, stored_hash: str, now: float | None = None) -> bool:
        if not token or not stored_hash or len(token) > 200:
            return False
        try:
            expires, nonce, signature = token.split(".")
            expected = hmac.new(self._key(stored_hash), f"{expires}.{nonce}".encode(), hashlib.sha256).hexdigest()
            return (hmac.compare_digest(signature, expected) and int(expires) > (time.time() if now is None else now)
                    and nonce not in self._revoked)
        except ValueError:
            return False

    def revoke(self, token: str | None, stored_hash: str, now: float | None = None) -> None:
        """Déconnexion : le jeton n'est plus accepté. Seul un jeton valide est retenu (mémoire bornée par
        les connexions réussies), et seulement jusqu'à son expiration."""
        now = time.time() if now is None else now
        self._revoked = {nonce: expires for nonce, expires in self._revoked.items() if expires > now}
        if self.is_valid(token, stored_hash, now):
            expires, nonce, _ = token.split(".")
            self._revoked[nonce] = int(expires)
