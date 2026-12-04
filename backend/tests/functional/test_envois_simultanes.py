"""U1 : des envois simultanés ne bloquent jamais le site.

Base SQLite dans un fichier (comme en production sous SQLite) : le réservoir de connexions est borné
(5 + 10). Ordre des événements imposé, sans dépendre du hasard : chaque envoi est retenu au milieu de son
fichier tant que le test ne l'a pas relâché."""
import asyncio
import tempfile
from pathlib import Path

import httpx

from tests.conftest import make_client
from tests.functional.test_protections import place, send
from tests.functional.test_slicing import STL

ENVOIS = 20                       # plus que les 15 connexions du réservoir SQLite


def file_client(**overrides):
    base = Path(tempfile.mkdtemp(prefix="atelier3d-base-")) / "atelier.db"
    client = make_client(database_url=f"sqlite:///{base.as_posix()}", order_limit_per_minute=1000,
                         upload_limit_per_minute=1000, order_email_limit_per_hour=1000, **overrides)
    client.app.state.engine.pool._timeout = 1      # réservoir épuisé : erreur en 1 s au lieu de 30 s
    return client


def test_envois_simultanes_toutes_les_reponses_et_le_site_repond(print_item):
    client = file_client()
    app, engine = client.app, client.app.state.engine
    orders = [place(client, print_item) for _ in range(ENVOIS)]

    async def scenario():
        started, release = [], asyncio.Event()

        def held_body(i):
            async def body():
                yield STL[:50]
                started.append(i)
                await release.wait()
                yield STL[50:]
            return body()

        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver") as http:
            tasks = [asyncio.create_task(http.put(
                f"/api/orders/{o['id']}/files/0", params={"name": "cube.stl"}, content=held_body(i),
                headers={"content-type": "application/octet-stream", "x-upload-token": o["uploadToken"]}))
                for i, o in enumerate(orders)]
            for _ in range(1000):                       # tous les envois sont en cours de réception
                if len(started) == ENVOIS or any(t.done() for t in tasks):
                    break
                await asyncio.sleep(0.01)
            # Pendant la réception : aucune connexion à la base n'est tenue, et le site répond.
            held = engine.pool.checkedout()
            other = await asyncio.wait_for(http.get(f"/api/track/{orders[0]['trackingToken']}"), 10)
            release.set()
            codes = [(await t).status_code for t in tasks]
            return held, other.status_code, codes

    held, other, codes = asyncio.run(scenario())
    assert codes == [204] * ENVOIS, codes
    assert held == 0 and other == 200, (held, other)
    stored = list(app.state.files.directory.iterdir())
    assert len(stored) == ENVOIS and all(f.stat().st_size == len(STL) for f in stored)


def test_reservoir_epuise_refus_propre_sans_fichier(print_item):
    """Base injoignable un instant (réservoir épuisé ici) : 503 « réessayez », jamais 500, rien sur le disque."""
    client = file_client()
    placed = place(client, print_item)
    engine = client.app.state.engine
    held = [engine.connect() for _ in range(15)]
    try:
        r = send(client, placed)
    finally:
        for connection in held:
            connection.close()
    assert r.status_code == 503 and "réessayez" in r.json()["error"] and r.headers["retry-after"]
    assert list(client.app.state.files.directory.iterdir()) == []
    assert send(client, placed).status_code == 204              # réessayé : il passe


def test_base_indisponible_a_l_enregistrement_fichier_efface(print_item, monkeypatch):
    """La base refuse l'enregistrement après la réception : 503, et le fichier reçu est effacé."""
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session

    client = file_client()
    placed = place(client, print_item)

    def locked(self):
        raise OperationalError("COMMIT", {}, Exception("database is locked"))

    monkeypatch.setattr(Session, "commit", locked)
    r = send(client, placed)
    assert r.status_code == 503 and "réessayez" in r.json()["error"]
    assert list(client.app.state.files.directory.iterdir()) == []
