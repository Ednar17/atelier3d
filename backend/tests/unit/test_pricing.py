"""Tests unitaires du moteur de prix (fonctions pures, sans base ni HTTP)."""
from dataclasses import dataclass

import pytest

from app.pricing import cents, discount_for, estimate_fdm
from app.workshop import PRICING, PRINTER, Printer


@dataclass
class Mat:
    density: float = 1.24
    price_per_kg_cents: int = 2500
    speed_factor: float = 1.0


def est(**over):
    args = dict(volume=64000, area=9600, height=40, support_volume=20000, material=Mat(),
                layer=0.2, infill=0.2, qty=1, with_supports=False)
    return estimate_fdm(**{**args, **over})


@pytest.mark.parametrize("euros, expected", [(0, 0), (9.9, 990), (2.675, 268), (0.005, 1), (0.004, 0), (1234.565, 123457)])
def test_cents_arrondi_commercial(euros, expected):
    assert cents(euros) == expected


@pytest.mark.parametrize("qty, rate", [(1, 0), (4, 0), (5, 0.05), (9, 0.05), (10, 0.10), (24, 0.10), (25, 0.15), (500, 0.15)])
def test_remise_par_tranche(qty, rate):
    assert discount_for(qty) == rate


def test_plus_de_remplissage_plus_de_matiere_et_plus_cher():
    assert est(infill=0.8).grams > est().grams
    assert est(infill=0.8).unit_cents > est().unit_cents


def test_piece_pleine_pese_volume_fois_densite():
    expected = 64000 / 1000 * 1.24 * PRICING.waste_factor
    assert est(infill=1).grams == pytest.approx(expected)


def test_couches_fines_impression_plus_longue():
    assert est(layer=0.12).seconds > est(layer=0.28).seconds
    assert est(layer=0.2).layers == 200


def test_supports_ajoutent_matiere_temps_et_frais():
    sans, avec = est(), est(with_supports=True)
    assert sans.support_cents == 0 and sans.support_grams == 0
    assert avec.support_cents == cents(PRICING.support_removal_fee)
    assert avec.grams > sans.grams and avec.seconds > sans.seconds and avec.unit_cents > sans.unit_cents


def test_supports_demandes_mais_inutiles_aucun_frais():
    assert est(support_volume=0, with_supports=True).support_cents == 0


def test_matiere_lente_plus_de_temps_machine():
    assert est(material=Mat(speed_factor=0.5)).seconds > est().seconds


def test_prix_plancher_pour_les_petites_pieces():
    tiny = est(volume=100, area=130, height=5, support_volume=0)
    assert tiny.unit_cents == cents(PRICING.min_unit_price)


def test_total_en_centimes_entiers():
    e = est(qty=10)
    assert e.discount == 0.10
    assert e.total_cents == e.unit_cents * 10 + e.setup_cents
    assert isinstance(e.total_cents, int)


def test_remise_appliquee_au_prix_unitaire():
    assert est(qty=10).unit_cents == pytest.approx(est().unit_cents * 0.9, abs=1)


def test_fonction_pure_meme_entree_meme_sortie():
    assert est(with_supports=True, qty=3) == est(with_supports=True, qty=3)


def test_coefficient_de_duree_neutre_par_defaut():
    assert PRINTER.time_factor == 1.0
    assert est(printer=Printer(time_factor=1.0)) == est()


def test_coefficient_de_duree_allonge_le_temps_et_le_prix_machine_seulement():
    base, cale = est(), est(printer=Printer(time_factor=1.2))
    assert cale.seconds == pytest.approx(base.seconds * 1.2)     # chauffe et couches comprises
    assert cale.machine_cents == cents(base.seconds * 1.2 / 3600 * PRICING.machine_hourly)
    assert cale.grams == base.grams and cale.material_cents == base.material_cents
    assert est(printer=Printer(time_factor=0.5)).seconds == pytest.approx(base.seconds / 2)


def test_reglages_de_la_machine_pris_en_compte():
    assert est(printer=Printer(walls=6)).grams > est().grams
    assert est(printer=Printer(avg_speed=110)).seconds < est().seconds
    assert est(printer=Printer(warmup=0)).seconds == pytest.approx(est().seconds - PRINTER.warmup)
