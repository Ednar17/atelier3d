"""Lancement à la main, depuis le dossier backend/ :  python -m app [--host 127.0.0.1] [--port 8000]

uvicorn n'y croit jamais X-Forwarded-For ni X-Forwarded-Proto (proxy_headers=False, sans option à
penser) : un client qui écrirait lui-même ces en-têtes échapperait aux limites de débit. Derrière un
proxy déclaré, c'est l'application qui les lit, avec TRUST_PROXY=1 (garde-fou : tests/unit/test_lancement.py).
"""
import argparse

import uvicorn

parser = argparse.ArgumentParser(prog="python -m app", description="Lance le site Atelier 3D.")
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=8000)
options = parser.parse_args()
uvicorn.run("app.main:create_app", factory=True, host=options.host, port=options.port, proxy_headers=False)
