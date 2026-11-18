"""Import d'un fichier aux dates a l'americaine (mois/jour/annee).

Audit « nouvel utilisateur » du 11/11/2026, N6 : dans un export en anglais,
« 10/01/2026 » (1er octobre) etait range au 10 janvier, et la ligne
« 10/13/2026 », impossible a lire en jour/mois, disparaissait sans un mot
(« 2 jours lus » pour 3 lignes). Une date au 13e « mois » prouve l'ordre
mois/jour : le fichier est refuse plutot que de ranger des jours au mauvais
mois. On ne sait pas quels portails exportent ce format. Valeurs inventees
et rondes.

    py -m pytest tests/test_import_dates_americaines.py
"""
from __future__ import annotations

import pytest

import data_loaders as dl


def _fichier(tmp_path, contenu: str, nom: str = "releve.csv") -> str:
    p = tmp_path / nom
    p.write_text(contenu, encoding="utf-8")
    return str(p)


_PRODUCTION_US = ("Date,Energy Produced (Wh)\n10/01/2026,12500\n"
                  "10/02/2026,11800\n10/13/2026,9900\n")


def test_production_aux_dates_americaines_refusee(tmp_path):
    chemin = _fichier(tmp_path, _PRODUCTION_US)
    with pytest.raises(ValueError, match="mois") as err:
        dl.parse_enphase_fichier(chemin)
    message = str(err.value)
    # Le message cite la date qui trahit le format, et dit quoi faire.
    assert "10/13/2026" in message
    assert "jour/mois/année" in message


def test_reseau_aux_dates_americaines_refuse(tmp_path):
    chemin = _fichier(tmp_path, "Date;Consommation (kWh)\n"
                                "10/01/2026;5,5\n10/13/2026;6\n")
    with pytest.raises(ValueError, match="mois"):
        dl.parse_enedis_fichier(chemin)


def test_detail_hc_hp_aux_dates_americaines_refuse(tmp_path):
    chemin = _fichier(tmp_path, "Date;HC;HP\n10/01/2026;2;3\n10/13/2026;2;3\n")
    with pytest.raises(ValueError, match="mois"):
        dl.parse_enedis_fichier(chemin)


def test_date_americaine_avec_heure_refusee(tmp_path):
    chemin = _fichier(tmp_path, "Date/Heure;Energie (Wh)\n"
                                "10/13/2026 12:00;600\n")
    with pytest.raises(ValueError, match="mois"):
        dl.parse_enphase_fichier(chemin)


def test_dates_francaises_toujours_lues(tmp_path):
    """Le 13 octobre en jour/mois reste lu : seul le 13e mois trahit."""
    chemin = _fichier(tmp_path, "Date;Production (kWh)\n"
                                "01/10/2026;12,5\n13/10/2026;9,9\n")
    assert dl.parse_enphase_fichier(chemin) == {
        "Prod_Jour": {"01/10/2026": "12,5", "13/10/2026": "9,9"}}


def test_dates_iso_toujours_lues(tmp_path):
    chemin = _fichier(tmp_path, "Date;Consommation (kWh)\n2026-10-13;6\n")
    assert dl.parse_enedis_fichier(chemin) == {
        "Conso_réseau_Jour": {"13/10/2026": "6"}}
