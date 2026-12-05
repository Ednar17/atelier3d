"""Défenses transverses : en-têtes, taille des requêtes, débit, origine."""
import re
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# Politique de contenu de la page : tout vient de notre origine, aucun script ni style en
# ligne (le front Angular n'utilise que la feuille de style globale), aucun eval.
CSP = "; ".join([
    "default-src 'self'",
    "script-src 'self'",
    "style-src 'self'",
    "img-src 'self' data: blob:",
    "connect-src 'self'",
    "manifest-src 'self'",
    "worker-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
])

# Le lecteur STEP (OpenCascade/WebAssembly) génère du code à l'exécution. Plutôt que
# d'autoriser eval sur toute la page, on le confine dans un web worker servi avec cette
# politique-ci : il ne peut rien charger d'ailleurs et n'a accès ni au DOM ni au stockage.
WORKER_PATH = "/occt/step-worker.js"
WORKER_CSP = "default-src 'none'; script-src 'self' 'unsafe-eval' 'wasm-unsafe-eval'; connect-src 'self'"

HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=()",
}

_HASHED = re.compile(r"-[A-Za-z0-9_-]{8}\.(js|css|wasm)$")  # fichiers nommés par empreinte au build


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp, trust_proxy: bool = False, catalog_max_age: int = 0):
        self.app, self.trust_proxy = app, trust_proxy
        # Le catalogue public (identique pour tous, sans donnée personnelle) peut être gardé par
        # le navigateur et le CDN aussi longtemps que le serveur le garde lui-même en mémoire.
        self.catalog_cache = f"public, max-age={catalog_max_age}".encode() if catalog_max_age > 0 else b"no-store"

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        path = scope["path"]
        https = self.trust_proxy and dict(scope["headers"]).get(b"x-forwarded-proto") == b"https"
        if https:
            # Derrière le proxy de confiance, l'application reprend elle-même le protocole qu'il annonce :
            # uvicorn est lancé avec --no-proxy-headers et ne le fait plus (liens absolus en https).
            scope = {**scope, "scheme": "https"}

        async def send_with_headers(message: Message):
            if message["type"] == "http.response.start":
                headers = [(k, v) for k, v in message.get("headers", []) if k.lower() != b"cache-control"]
                for name, value in HEADERS.items():
                    if name == "Content-Security-Policy" and path == WORKER_PATH:
                        value = WORKER_CSP
                    headers.append((name.lower().encode(), value.encode()))
                if https:
                    headers.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                if path == "/api/config" and scope["method"] == "GET" and message["status"] == 200:
                    cache = self.catalog_cache
                elif path.startswith("/api/") or path in ("/healthz", "/readyz"):
                    cache = b"no-store"  # un devis ou une commande ne se met jamais en cache
                elif _HASHED.search(path) or path.startswith(("/occt/", "/medias/")):
                    cache = b"public, max-age=31536000, immutable"
                else:
                    cache = b"no-cache"
                headers.append((b"cache-control", cache))
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_with_headers)


class _TooLarge(Exception):
    pass


class BodyLimitMiddleware:
    """Refuse (413) tout corps de requête dépassant la limite, annoncé ou non par Content-Length."""

    def __init__(self, app: ASGIApp, max_bytes: int = 64 * 1024, large: tuple[tuple[re.Pattern, int], ...] = ()):
        # large : (chemins concernés, limite) pour les seules routes qui reçoivent des fichiers.
        self.app, self.max_bytes, self.large = app, max_bytes, large

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        limit = next((size for pattern, size in self.large if pattern.fullmatch(scope["path"])), self.max_bytes)
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            return await self._reject(send)
        total = 0

        async def limited() -> Message:
            nonlocal total
            message = await receive()
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > limit:
                    raise _TooLarge
            return message

        try:
            await self.app(scope, limited, send)
        except _TooLarge:
            await self._reject(send)

    @staticmethod
    async def _reject(send: Send):
        body = '{"error":"Requête trop volumineuse."}'.encode()
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json; charset=utf-8"),
                                (b"content-length", str(len(body)).encode())]})
        await send({"type": "http.response.body", "body": body})


def client_address(request: Request, trust_proxy: bool) -> str:
    """Adresse du client retenue par les limites (et le journal).
    X-Forwarded-For n'est cru que derrière un proxy de confiance, sinon il est falsifiable.
    On lit la DERNIÈRE adresse : c'est celle qu'a ajoutée notre proxy. Les précédentes
    viennent du client lui-même, qui peut y écrire ce qu'il veut pour échapper à la limite."""
    if trust_proxy:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        if forwarded:
            return forwarded
    return request.client.host if request.client else "inconnu"


class RateLimiter:
    """Fenêtre glissante par adresse, en mémoire.

    Suffisant pour une instance. Avec plusieurs instances derrière un répartiteur,
    déplacer ce contrôle vers la passerelle/WAF ou un Redis partagé.
    """

    def __init__(self, max_requests: int, window_seconds: float = 60, trust_proxy: bool = False):
        self.max_requests, self.window, self.trust_proxy = max_requests, window_seconds, trust_proxy
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def _client(self, request: Request) -> str:
        return client_address(request, self.trust_proxy)

    def __call__(self, request: Request) -> None:
        if not self.allow(self._client(request)):
            raise HTTPException(429, "Trop de requêtes, réessayez dans une minute.",
                                headers={"Retry-After": str(int(self.window))})

    def allow(self, key: str) -> bool:
        """Compte un passage pour `key` (adresse, boîte e-mail…) ; faux si la limite est atteinte."""
        return self.reserve(key) is not None

    def release(self, key: str, slot: float) -> None:
        """Rend une place prise par `reserve` (envoi en échec). Place déjà expirée ou oubliée : rien."""
        with self._lock:
            hits = self._hits.get(key, ())
            if slot in hits:
                hits.remove(slot)

    def reserve(self, key: str) -> float | None:
        """Prend une place pour `key`, sous le verrou ; None si la limite est atteinte. Le contrôle et le comptage
        sont un seul geste : deux fils ne peuvent pas prendre la dernière place. Rendre la place : `release`."""
        with self._lock:                 # appelé aussi depuis les tâches de fond (plusieurs fils)
            now = time.monotonic()
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.max_requests:
                return None
            hits.append(now)
            if len(self._hits) > 10_000:  # borne mémoire : on oublie les clés inactives
                for old in [k for k, v in self._hits.items() if not v or v[-1] <= now - self.window]:
                    del self._hits[old]
            return now


def mailbox(email: str) -> str:
    """Boîte de réception visée par une adresse : sans « +étiquette », ni points chez Gmail (mêmes
    boîtes). Sert à compter les e-mails envoyés à une même personne."""
    local, _, domain = email.strip().lower().rpartition("@")
    local = local.split("+", 1)[0]
    if domain in ("gmail.com", "googlemail.com"):
        local, domain = local.replace(".", ""), "gmail.com"
    return f"{local}@{domain}"


def same_origin(request: Request) -> None:
    """Refuse les écritures venant d'un autre site (un navigateur envoie toujours Origin sur un POST)."""
    origin = request.headers.get("origin")
    host = request.headers.get("host", "")
    if origin is not None and origin not in (f"http://{host}", f"https://{host}"):
        raise HTTPException(403, "Origine refusée.")


def json_only(request: Request) -> None:
    if not request.headers.get("content-type", "").lower().startswith("application/json"):
        raise HTTPException(415, "Content-Type application/json attendu.")
