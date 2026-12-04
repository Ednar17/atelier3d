"""Garde-fou des modes de lancement : l'adresse retenue pour les limites ne vient jamais du client.

uvicorn sait réécrire l'adresse du client d'après X-Forwarded-For (--proxy-headers, actif par défaut pour
127.0.0.1). S'il fait confiance à l'expéditeur, un client qui change cet en-tête à chaque requête échappe à
toutes les limites (commandes, e-mails, connexion admin, suivi, envois). Rien n'est tenu par une liste écrite
à la main : chaque commande de lancement d'uvicorn écrite dans un fichier suivi par git (code, docs,
scripts, package.json, Dockerfile) est retrouvée, interprétée par uvicorn lui-même, puis l'application est
interrogée à travers la pile qu'il construirait. Les valeurs de TRUST_PROXY posées par l'image et les
fichiers compose sont lues comme Docker et l'application les liront. Le lancement à la main documenté
(`python -m app`, backend/app/__main__.py) n'a aucune option à oublier.
"""
import json
import os
import re
import runpy
import shlex
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest
import uvicorn
from starlette.testclient import TestClient
from uvicorn.main import main as uvicorn_cli

from app.settings import load_settings
from tests.conftest import make_client

ROOT = Path(__file__).resolve().parents[3]
LIMIT = 3
SELF = "backend/tests/unit/test_lancement.py"
PROXY_DECLARED = "installation/docker-compose.https.yml"       # Caddy devant : TRUST_PROXY=1 voulu


# ── Lecture des fichiers suivis ─────────────────────────────────────────────
def tracked() -> dict[str, str]:
    """Fichiers texte suivis par git (sauf ce garde-fou, qui cite des commandes fautives exprès)."""
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout   # noqa: S607
    texts = {}
    for name in names.decode().split("\0"):
        if not name or name == SELF:
            continue
        try:
            texts[name] = (ROOT / name).read_bytes().decode("utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue                                             # binaire, ou effacé sans être validé
    return texts


def substitute(value: str, env: dict[str, str]) -> str:
    """${VAR:-défaut}, ${VAR-défaut}, ${VAR} et $VAR comme les remplacent docker compose et Docker."""
    def one(match: re.Match) -> str:
        name, op, default = match.group(1) or match.group(4), match.group(2), match.group(3) or ""
        current = env.get(name)
        if op == ":-":
            return current or default
        if op == "-":
            return default if current is None else current
        return current or ""
    return re.sub(r"\$\{(\w+)(:?-)?([^}]*)\}|\$(\w+)", one, value)


def trusted(value: str | None) -> bool:
    """TRUST_PROXY tel que l'application le lira au démarrage."""
    env = {k: v for k, v in os.environ.items() if k != "TRUST_PROXY"}
    if value is not None:
        env["TRUST_PROXY"] = value
    with mock.patch.dict(os.environ, env, clear=True):
        return load_settings().trust_proxy


# ── Commandes de lancement d'uvicorn ────────────────────────────────────────
# Toute occurrence de « uvicorn » suivie d'un espace : c'est une commande si ce qui suit commence par une
# option ou une cible `module:objet` et contient une cible, quelle que soit la place des options.
SHELL = re.compile(r"\buvicorn\s+((?:[^\n\\]|\\\n)*)")
TARGET = re.compile(r"^[\w.]+:\w+$")
CALL = re.compile(r"\buvicorn\.(?:run|Config)\s*\(")         # lancement depuis Python
NODE = re.compile(r"""['"]uvicorn['"]\s*,(.*?)\]""", re.S)


def shell_args(rest: str) -> list[str]:
    """Arguments d'une commande écrite en texte (shell, Dockerfile, doc), jusqu'à la fin de la commande."""
    rest = re.split(r"[`\"'|;#()]|&&", rest.replace("\\\n", " "))[0]
    return shlex.split(substitute(rest, {"PORT": "8000"}))


def node_args(array: str) -> list[str]:
    """Arguments d'un tableau JavaScript : les chaînes telles quelles, une expression vaut une valeur."""
    tokens = re.findall(r"'[^']*'|\"[^\"]*\"|path\.join\([^)]*\)|String\([^)]*\)|[\w.]+", array)
    return [t[1:-1] if t[0] in "'\"" else "8000" for t in tokens]


def commands(texts: dict[str, str]) -> dict[str, list[str]]:
    """Chaque commande de lancement d'uvicorn trouvée : « fichier:ligne » → arguments donnés à uvicorn."""
    found = {}
    for name, text in texts.items():
        for pattern, parse in ((SHELL, shell_args), (NODE, node_args)):
            for match in pattern.finditer(text):
                args = parse(match.group(1))
                if pattern is NODE or (args and (args[0].startswith("-") or TARGET.match(args[0]))
                                       and any(TARGET.match(a) for a in args)):
                    found[f"{name}:{text.count(chr(10), 0, match.start()) + 1}"] = args
    return found


def calls(texts: dict[str, str]) -> dict[str, str]:
    """Chaque appel uvicorn.run(…) ou uvicorn.Config(…) : « fichier:ligne » → texte de ses arguments."""
    found = {}
    for name, text in texts.items():
        for match in CALL.finditer(text):
            depth, end = 1, match.end()
            while depth and end < len(text):
                depth += {"(": 1, ")": -1}.get(text[end], 0)
                end += 1
            found[f"{name}:{text.count(chr(10), 0, match.start()) + 1}"] = text[match.end():end]
    return found


def unprotected(texts: dict[str, str]) -> list[str]:
    """Les commandes après lesquelles uvicorn croirait X-Forwarded-For (ou qu'il ne saurait pas lire)."""
    bad = []
    for where, args in commands(texts).items():
        try:
            params = uvicorn_cli.make_context("uvicorn", list(args)).params
        except Exception as error:                               # noqa: BLE001 - commande illisible : fautive
            bad.append(f"{where} ({error})")
            continue
        if params["proxy_headers"] is not False:
            bad.append(where)
    bad += [f"{where} (sans proxy_headers=False)" for where, args in calls(texts).items()
            if not re.search(r"\bproxy_headers\s*=\s*False\b", args)]
    return bad


# ── Valeurs de TRUST_PROXY posées par l'image et les fichiers compose ───────
def dockerfile_trust(text: str) -> str | None:
    """Valeur de TRUST_PROXY dans l'environnement de l'image, ENV et ARG interprétés comme Docker
    (lignes de continuation, forme `ENV clé valeur`, forme `clé=valeur` multiple, guillemets)."""
    env: dict[str, str] = {}
    exported: set[str] = set()
    logical = re.sub(r"\\\r?\n", " ", "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#")))
    for line in logical.splitlines():
        instruction, _, rest = line.strip().partition(" ")
        if instruction.upper() not in ("ENV", "ARG"):
            continue
        words = shlex.split(rest)
        if instruction.upper() == "ENV" and words and "=" not in words[0]:
            pairs = [(words[0], substitute(" ".join(words[1:]), env))]   # forme ancienne : ENV clé valeur
        else:
            pairs = [(k, substitute(v, env)) for k, _, v in (w.partition("=") for w in words)]
        for key, value in pairs:
            env[key] = value
            if instruction.upper() == "ENV":
                exported.add(key)
    return env.get("TRUST_PROXY") if "TRUST_PROXY" in exported else None


def compose_trust(text: str) -> list[str]:
    """Valeurs de TRUST_PROXY d'un fichier compose (forme `clé: valeur` ou `- clé=valeur`), après
    remplacement des ${…} comme sans fichier .env."""
    values = []
    for match in re.finditer(r"""^\s*-?\s*["']?TRUST_PROXY["']?\s*[:=][ \t]*(.*?)\s*(?:#.*)?$""", text, re.M):
        raw = match.group(1).strip()
        if raw[:1] in "'\"" and raw[-1:] == raw[:1]:
            raw = raw[1:-1]
        values.append(substitute(raw, {}))
    return values


def compose_files(texts: dict[str, str]) -> list[str]:
    return [name for name in texts if re.search(r"(^|/)[\w.-]*compose[\w.-]*\.ya?ml$", name)]


def trust_faults(texts: dict[str, str]) -> list[str]:
    faults = []
    for name, text in texts.items():
        if Path(name).name == "Dockerfile" and trusted(dockerfile_trust(text)):
            faults.append(name)
    for name in compose_files(texts):
        for value in compose_trust(texts[name]):
            if trusted(value) != (name == PROXY_DECLARED):
                faults.append(f"{name} : TRUST_PROXY={value!r}")
    return faults


# ── Le dépôt tel qu'il est ─────────────────────────────────────────────────
TEXTS = tracked()


def launcher_kwargs(argv: list[str]) -> dict:
    """Ce que le lancement à la main (python -m app) passe à uvicorn.run."""
    with mock.patch.object(uvicorn, "run") as run, mock.patch.object(sys, "argv", ["app", *argv]):
        runpy.run_module("app", run_name="__main__", alter_sys=True)
    (target,), kwargs = run.call_args
    assert target == "app.main:create_app"
    return kwargs


LAUNCHES = {where: (lambda args=args: (uvicorn_cli.make_context("uvicorn", list(args)).params["proxy_headers"],
                                       uvicorn_cli.make_context("uvicorn", list(args)).params["forwarded_allow_ips"]))
            for where, args in commands(TEXTS).items()}
LAUNCHES["python -m app (backend/app/__main__.py)"] = lambda: (launcher_kwargs([])["proxy_headers"], None)


def test_les_lancements_sont_retrouves_dans_les_fichiers_suivis():
    """La recherche voit bien l'image, npm start et le serveur des tests e2e, sans liste écrite à la main."""
    found = {where.split(":")[0] for where in commands(TEXTS)}
    assert {"Dockerfile", "e2e/support/run-server.mjs", "e2e/support/server.mjs"} <= found, found


def test_aucune_commande_de_lancement_ne_fait_confiance_a_x_forwarded_for():
    assert unprotected(TEXTS) == []


def test_l_image_et_les_fichiers_compose_ne_croient_le_proxy_que_derriere_caddy():
    assert PROXY_DECLARED in compose_files(TEXTS) and compose_trust(TEXTS[PROXY_DECLARED]) == ["1"]
    assert trust_faults(TEXTS) == []


def test_le_lancement_a_la_main_ne_croit_jamais_x_forwarded_for():
    kwargs = launcher_kwargs(["--host", "192.0.2.10", "--port", "8123"])
    assert kwargs == {"factory": True, "host": "192.0.2.10", "port": 8123, "proxy_headers": False}
    assert launcher_kwargs([])["host"] == "127.0.0.1" and launcher_kwargs([])["port"] == 8000
    main_doc = TEXTS["backend/app/main.py"].splitlines()[2]
    assert "python -m app" in main_doc and "uvicorn" not in main_doc     # main.py:3 dit le lancement documenté


# ── Le garde-fou voit les défauts relevés par l'audit ───────────────────────
DOCKERFILE = TEXTS["Dockerfile"]
COMPOSE = "docker-compose.yml"


@pytest.mark.parametrize("defect", [
    "ENV PORT=8000 \\\n    TRUST_PROXY=1 UPLOAD_DIR=/data/fichiers",          # ligne de continuation
    "ENV TRUST_PROXY 1",                                                   # forme ancienne
    'ENV TRUST_PROXY="1"',
    "ARG PROXY=1\nENV TRUST_PROXY=${PROXY}",
])
def test_le_garde_fou_voit_trust_proxy_rendu_a_l_image(defect):
    texts = {**TEXTS, "Dockerfile": DOCKERFILE.replace("EXPOSE 8000", f"{defect}\nEXPOSE 8000")}
    assert trust_faults(texts) == ["Dockerfile"]


def test_le_garde_fou_ignore_un_commentaire_ou_un_arg_seul():
    texts = {**TEXTS, "Dockerfile": DOCKERFILE.replace("EXPOSE 8000", "# ENV TRUST_PROXY=1\nARG TRUST_PROXY=1\nEXPOSE 8000")}
    assert trust_faults(texts) == []


@pytest.mark.parametrize("value", ["${TRUST_PROXY:-1}", '"1"', "1"])
def test_le_garde_fou_voit_trust_proxy_par_defaut_dans_un_fichier_compose(value):
    texts = {**TEXTS, COMPOSE: TEXTS[COMPOSE].replace("${TRUST_PROXY:-0}", value)}
    assert trust_faults(texts) == [f"{COMPOSE} : TRUST_PROXY='1'"]
    listed = {**TEXTS, COMPOSE: TEXTS[COMPOSE].replace("TRUST_PROXY: ${TRUST_PROXY:-0}", "- TRUST_PROXY=1")}
    assert trust_faults(listed) == [f"{COMPOSE} : TRUST_PROXY='1'"]


def test_le_garde_fou_exige_trust_proxy_derriere_caddy():
    texts = {**TEXTS, PROXY_DECLARED: TEXTS[PROXY_DECLARED].replace('TRUST_PROXY: "1"', "TRUST_PROXY: ${TRUST_PROXY-0}")}
    assert trust_faults(texts) == [f"{PROXY_DECLARED} : TRUST_PROXY='0'"]


@pytest.mark.parametrize("name, text", [
    ("docs/DEVELOPPEMENT.md", "Lancer : `uvicorn app.main:app --reload --port 8000` depuis backend/."),
    ("installation/lancer.sh", "#!/bin/sh\nexec python -m uvicorn app.main:create_app --factory \\\n  --host 0.0.0.0 --port $PORT\n"),
    ("package.json", '{"scripts": {"dev": "cd backend && uvicorn app.main:app --proxy-headers"}}'),
    ("e2e/support/autre.mjs", "spawn(py, ['-m', 'uvicorn', 'app.main:create_app', '--factory', '--port', port]);"),
    ("Dockerfile", 'CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --forwarded-allow-ips=* --port ${PORT}"]'),
    # Options avant la cible, script shell, appel Python (audit 3, G1).
    ("docs/DEVELOPPEMENT.md", "Lancer : `uvicorn --reload app.main:app` depuis backend/."),
    ("docs/LANCER.md", "Depuis backend/ :\n\n    python -m uvicorn --port 8000 app.main:app\n"),
    ("installation/lancer.sh", "#!/bin/sh\nexec uvicorn --reload app.main:app\n"),
    ("backend/lancer.py", 'import uvicorn\n\nuvicorn.run("app.main:app", port=8000)\n'),
    ("backend/lancer2.py", 'import uvicorn\nuvicorn.run(\n    "app.main:create_app",\n    factory=True, proxy_headers=True)\n'),
    ("backend/pile.py", 'config = uvicorn.Config("app.main:app", port=8000)\n'),
])
def test_le_garde_fou_voit_une_commande_sans_protection_ou_qu_il_ajoute(name, text):
    assert len(set(unprotected({**TEXTS, name: text})) - set(unprotected(TEXTS))) == 1


def test_ni_la_prose_ni_un_appel_protege_ne_sont_signales():
    texts = {"docs/x.md": "uvicorn ne croit jamais app.main:app tout seul.",
             "backend/ok.py": 'uvicorn.run("app.main:create_app", factory=True, proxy_headers=False)\n'}
    assert unprotected(texts) == []


def test_une_commande_illisible_est_signalee():
    assert unprotected({"docs/x.md": "uvicorn app.main:app --port pas-un-nombre"})[0].startswith("docs/x.md:1 (")


def test_le_garde_fou_lit_bien_les_valeurs():
    assert substitute("${A-x}${B-y}$C", {"A": ""}) == "y" and trusted(None) is False


# ── Comportement de chaque lancement retrouvé ───────────────────────────────
def stack(proxy_headers: bool, forwarded_allow_ips, **settings) -> uvicorn.Config:
    """La pile ASGI que uvicorn monterait avec ces réglages, autour de l'application de test."""
    config = uvicorn.Config(make_client(rate_limit_per_minute=LIMIT, **settings).app, log_config=None,
                            proxy_headers=proxy_headers, forwarded_allow_ips=forwarded_allow_ips)
    config.load()
    return config


@pytest.mark.parametrize("launch", LAUNCHES)
def test_x_forwarded_for_du_client_ne_change_pas_les_limites(launch):
    """TRUST_PROXY absent : changer X-Forwarded-For à chaque requête ne donne pas de requêtes en plus.
    Le client est sur la machine (127.0.0.1, l'adresse à laquelle uvicorn fait confiance par défaut)."""
    client = TestClient(stack(*LAUNCHES[launch]()).loaded_app, client=("127.0.0.1", 50000))
    codes = [client.get("/api/config", headers={"x-forwarded-for": f"203.0.113.{i}"}).status_code
             for i in range(LIMIT + 2)]
    assert codes == [200] * LIMIT + [429, 429], launch


@pytest.mark.parametrize("launch", LAUNCHES)
def test_x_forwarded_proto_du_client_ignore_sans_proxy_de_confiance(launch):
    client = TestClient(stack(*LAUNCHES[launch]()).loaded_app, client=("127.0.0.1", 50000))
    assert "http://testserver/" in client.get("/robots.txt", headers={"x-forwarded-proto": "https"}).text


def test_derriere_le_proxy_fourni_l_adresse_posee_par_le_proxy_compte():
    """TRUST_PROXY=1 derrière Caddy : la dernière adresse de X-Forwarded-For est celle qu'il a posée ;
    ce que le client a écrit avant ne change rien. Le protocole annoncé par le proxy est repris."""
    cmd = next(line for line in DOCKERFILE.splitlines() if line.startswith("CMD ["))
    params = uvicorn_cli.make_context("uvicorn", shell_args(json.loads(cmd[4:])[-1].split("uvicorn", 1)[1])).params
    client = TestClient(stack(params["proxy_headers"], params["forwarded_allow_ips"], trust_proxy=True).loaded_app,
                        client=("172.18.0.5", 50000))
    codes = [client.get("/api/config", headers={"x-forwarded-for": f"faux-{i}, 198.51.100.7"}).status_code
             for i in range(LIMIT + 1)]
    assert codes == [200] * LIMIT + [429]
    assert client.get("/api/config", headers={"x-forwarded-for": "198.51.100.8"}).status_code == 200
    assert "https://testserver/" in client.get("/robots.txt", headers={"x-forwarded-proto": "https"}).text
