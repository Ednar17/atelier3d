"""Tests unitaires de la validation des entrées : tout ce qui est douteux est refusé."""
import copy

import pytest
from pydantic import ValidationError

from app.schemas import MAX_LINES, OrderRequest


def order(*items):
    return OrderRequest.model_validate({"items": list(items)})


def test_commande_valide(product_item, print_item):
    parsed = order(product_item, print_item)
    assert parsed.items[0].qty == 2
    assert parsed.items[1].geometry.support_volume == 20000


@pytest.mark.parametrize("qty", [0, -1, 501, 1.5, "2", None, True])
def test_quantite_invalide(product_item, qty):
    with pytest.raises(ValidationError):
        order({**product_item, "qty": qty})


@pytest.mark.parametrize("field", ["price", "unitPrice", "unitCents", "totalCents", "discount"])
def test_aucun_prix_accepte_du_client(product_item, field):
    with pytest.raises(ValidationError):
        order({**product_item, field: 1})


@pytest.mark.parametrize("ref", ["", "Crochet", "a b", "x' OR 1=1 --", "../etc", "a" * 65, 42])
def test_reference_mal_formee(product_item, ref):
    with pytest.raises(ValidationError):
        order({**product_item, "id": ref})


def test_type_de_ligne_inconnu(product_item):
    with pytest.raises(ValidationError):
        order({**product_item, "type": "gratuit"})


@pytest.mark.parametrize("n", [0, MAX_LINES + 1])
def test_nombre_de_lignes_borne(product_item, n):
    with pytest.raises(ValidationError):
        order(*[product_item] * n)


@pytest.mark.parametrize("key, value", [
    ("volume", 0), ("volume", -5), ("volume", 1e12), ("volume", "64000"),
    ("area", 0), ("area", 1e9), ("height", 0), ("height", 1001), ("supportVolume", -1), ("supportVolume", 1.1e9),
])
def test_geometrie_hors_limites(print_item, key, value):
    item = copy.deepcopy(print_item)
    item["geometry"][key] = value
    with pytest.raises(ValidationError):
        order(item)


@pytest.mark.parametrize("value", [float("nan"), float("inf")])
def test_nan_et_infini_refuses(print_item, value):
    item = copy.deepcopy(print_item)
    item["geometry"]["volume"] = value
    with pytest.raises(ValidationError):
        order(item)


@pytest.mark.parametrize("key, value", [("infill", 0), ("infill", 1.5), ("withSupports", "oui"), ("withSupports", 1)])
def test_options_invalides(print_item, key, value):
    item = copy.deepcopy(print_item)
    item["options"][key] = value
    with pytest.raises(ValidationError):
        order(item)


def test_nom_de_fichier_nettoye(print_item):
    parsed = order({**print_item, "name": "  piece\x00\r\n<b>.stl  "})
    assert parsed.items[0].name == "piece<b>.stl"  # caractères de contrôle retirés ; l'échappement HTML se fait à l'affichage


def test_nom_de_fichier_tronque_et_vide_refuse(print_item):
    assert len(order({**print_item, "name": "a" * 200}).items[0].name) == 120
    with pytest.raises(ValidationError):
        order({**print_item, "name": "\x00\x01 "})


# ── Coordonnées du client ──────────────────────────────────────────────────
def test_une_commande_exige_une_adresse_e_mail_plausible():
    from app.schemas import OrderCreateRequest

    item = {"type": "product", "id": "crochet", "color": "noir", "qty": 1}
    ok = OrderCreateRequest.model_validate({"items": [item], "contact": {"email": " Client@Exemple.FR ", "name": " Zoé\x07 "}})
    assert ok.contact.email == "client@exemple.fr" and ok.contact.name == "Zoé"
    assert OrderCreateRequest.model_validate({"items": [item], "contact": {"email": "a@b.fr"}}).contact.name == ""
    bad_contacts = [
        None, {}, {"email": ""}, {"email": "sans-arobase"}, {"email": "a@b"}, {"email": "a b@c.fr"},
        {"email": "a@b@c.fr"}, {"email": "<script>@x.fr"}, {"email": "a@b.fr, autre@x.fr"}, {"email": "x" * 250 + "@b.fr"},
        {"email": "a@b.fr", "name": "x" * 121}, {"email": "a@b.fr", "telephone": "0600000000"}, {"email": 42},
    ]
    for contact in bad_contacts:
        with pytest.raises(ValidationError):
            OrderCreateRequest.model_validate({"items": [item], "contact": contact})
    with pytest.raises(ValidationError):
        OrderCreateRequest.model_validate({"items": [item]})          # contact obligatoire
