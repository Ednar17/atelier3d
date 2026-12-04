"""Garde-fou des modes de lancement : l'adresse retenue pour les limites ne vient jamais du client.

uvicorn sait réécrire l'adresse du client d'après X-Forwarded-For (--proxy-headers). S'il fait confiance
à l'expéditeur, un client qui change cet en-tête à chaque requête échappe à toutes les limites (commandes,
e-mails, connexion admin, suivi, envois). Chaque commande de lancement documentée est donc relue ici,
interprétée par uvicorn lui-même, puis l'application est interrogée à travers la pile qu'il construirait.
"""
import json
import re
import shlex
from pathlib import Path

import pytest
import uvicorn
from starlette.testclient import TestClient
from uvicorn.main import main as uvicorn_cli

from tests.conftest import make_client

ROOT = Path(__file__).resolve().parents[3]
LIMIT = 3


def dockerfile_args() -> list[str]:
    cmd = next(line for line in (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines() if line.startswith("CMD ["))
    shell = json.loads(cmd[4:])[-1].replace("${PORT}", "8000")
    words = shlex.split(shell)
    return words[words.index("uvicorn") + 1:]


def node_args(relative: str) -> list[str]:
    source = (ROOT / relative).read_text(encoding="utf-8")
    array = re.search(r"\[\s*'-m',\s*'uvicorn',(.*?)\]", source, re.S).group(1)
    tokens = re.findall(r"'[^']*'|path\.join\([^)]*\)|String\([^)]*\)|\w+", array)
    return [t[1:-1] if t.startswith("'") else "8000" for t in tokens]


LAUNCHES = {
    "image (Dockerfile, docker-compose, scripts d'installation)": dockerfile_args,
    "npm start (e2e/support/run-server.mjs)": lambda: node_args("e2e/support/run-server.mjs"),
    "serveur des tests e2e (e2e/support/server.mjs)": lambda: node_args("e2e/support/server.mjs"),
}


def stack(args: list[str], **settings) -> uvicorn.Config:
    """La pile ASGI que uvicorn monterait avec ces arguments, autour de l'application de test."""
    params = uvicorn_cli.make_context("uvicorn", list(args)).params
    config = uvicorn.Config(make_client(rate_limit_per_minute=LIMIT, **settings).app, log_config=None,
                            proxy_headers=params["proxy_headers"], forwarded_allow_ips=params["forwarded_allow_ips"])
    config.load()
    return config


@pytest.mark.parametrize("launch", LAUNCHES)
def test_x_forwarded_for_du_client_ne_change_pas_les_limites(launch):
    """TRUST_PROXY absent : changer X-Forwarded-For à chaque requête ne donne pas de requêtes en plus.
    Le client est sur la machine (127.0.0.1, l'adresse à laquelle uvicorn fait confiance par défaut)."""
    client = TestClient(stack(LAUNCHES[launch]()).loaded_app, client=("127.0.0.1", 50000))
    codes = [client.get("/api/config", headers={"x-forwarded-for": f"203.0.113.{i}"}).status_code
             for i in range(LIMIT + 2)]
    assert codes == [200] * LIMIT + [429, 429], launch


@pytest.mark.parametrize("launch", LAUNCHES)
def test_x_forwarded_proto_du_client_ignore_sans_proxy_de_confiance(launch):
    client = TestClient(stack(LAUNCHES[launch]()).loaded_app, client=("127.0.0.1", 50000))
    assert "http://testserver/" in client.get("/robots.txt", headers={"x-forwarded-proto": "https"}).text


def test_derriere_le_proxy_fourni_l_adresse_posee_par_le_proxy_compte():
    """TRUST_PROXY=1 derrière Caddy : la dernière adresse de X-Forwarded-For est celle qu'il a posée ;
    ce que le client a écrit avant ne change rien. Le protocole annoncé par le proxy est repris."""
    client = TestClient(stack(dockerfile_args(), trust_proxy=True).loaded_app, client=("172.18.0.5", 50000))
    codes = [client.get("/api/config", headers={"x-forwarded-for": f"faux-{i}, 198.51.100.7"}).status_code
             for i in range(LIMIT + 1)]
    assert codes == [200] * LIMIT + [429]
    assert client.get("/api/config", headers={"x-forwarded-for": "198.51.100.8"}).status_code == 200
    assert "https://testserver/" in client.get("/robots.txt", headers={"x-forwarded-proto": "https"}).text


def test_l_image_ne_fait_confiance_a_aucun_expediteur():
    """Garde-fou : ni l'image ni les fichiers compose ne redonnent à uvicorn la confiance dans les en-têtes."""
    params = uvicorn_cli.make_context("uvicorn", dockerfile_args()).params
    assert params["proxy_headers"] is False
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    assert not re.search(r"^ENV .*TRUST_PROXY=1", dockerfile, re.M)     # absent : 0, aucun en-tête cru
    for name in ("Dockerfile", "docker-compose.yml", "docker-compose.test.yml", "installation/docker-compose.yml",
                 "installation/docker-compose.https.yml"):
        text = (ROOT / name).read_text(encoding="utf-8").lower()
        assert "forwarded-allow-ips" not in text and "forwarded_allow_ips" not in text, name
        assert name == "Dockerfile" or "uvicorn" not in text, name      # aucune commande de lancement remplacée
