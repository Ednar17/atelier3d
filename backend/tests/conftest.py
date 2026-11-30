"""Outils communs : une application neuve, une base vide (en mémoire) et un dossier de fichiers vide par test."""
import tempfile

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.settings import Settings


CONTACT = {"email": "client@exemple.fr", "name": "Camille Martin"}


def make_client(**overrides) -> TestClient:
    # Cache du catalogue coupé par défaut : chaque test voit la base telle qu'il vient de la modifier.
    settings = Settings(**{"database_url": "sqlite://", "static_dir": None, "catalog_ttl_seconds": 0,
                           "upload_dir": tempfile.mkdtemp(prefix="atelier3d-fichiers-"), **overrides})
    return TestClient(create_app(settings), raise_server_exceptions=False)


@pytest.fixture
def client() -> TestClient:
    return make_client()


@pytest.fixture
def product_item() -> dict:
    return {"type": "product", "id": "crochet", "color": "noir", "qty": 2}


@pytest.fixture
def print_item() -> dict:
    # Cube plein de 40 mm avec un peu de supports.
    return {
        "type": "print",
        "name": "cube.stl",
        "geometry": {"volume": 64000, "area": 9600, "height": 40, "supportVolume": 20000},
        "options": {"material": "pla", "quality": "standard", "color": "orange", "infill": 0.2, "withSupports": True},
        "qty": 1,
    }
