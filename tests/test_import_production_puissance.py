"""Import d'un rapport de production qui donne une PUISSANCE (W, kW, VA).

Audit « nouvel utilisateur » du 11/11/2026, N5 : un rapport qui donne la
puissance moyenne de chaque demi-heure etait additionne comme de l'energie.
Deux demi-heures a 2 400 W (soit 2,4 kWh d'energie) devenaient 4,8 kWh :
le double au pas d'une demi-heure, le quadruple au quart d'heure, avec la
mention rassurante « valeurs lues en Wh ». Le fichier est desormais refuse
(on ne convertit pas : le pas de temps n'est pas toujours sur). Memes
regles que l'import du reseau (tests/test_import_puissance.py). Valeurs
inventees et rondes.

    py -m pytest tests/test_import_production_puissance.py
"""
from __future__ import annotations

import zipfile

import pytest

import data_loaders as dl


def _fichier(tmp_path, contenu: str, nom: str = "production.csv") -> str:
    p = tmp_path / nom
    p.write_text(contenu, encoding="utf-8")
    return str(p)


_DEMI_HEURES_EN_W = ("Date/Heure;Puissance moyenne (W)\n"
                     "01/10/2026 12:00;2400\n"
                     "01/10/2026 12:30;2400\n")


def test_production_en_watts_refusee(tmp_path):
    chemin = _fichier(tmp_path, _DEMI_HEURES_EN_W)
    with pytest.raises(ValueError, match="puissance") as err:
        dl.parse_enphase_fichier(chemin)
    message = str(err.value)
    # Le message dit pourquoi, et quoi importer a la place.
    assert "énergie" in message
    assert "Wh" in message
    # Il parle de production, pas de la consommation du reseau.
    assert "production" in message


@pytest.mark.parametrize("entete", ["Production (kW)", "Production en W",
                                    "Production (VA)", "Puissance max"])
def test_les_autres_formes_de_puissance_refusees(tmp_path, entete):
    chemin = _fichier(tmp_path, f"Date;{entete}\n01/10/2026;2,4\n")
    with pytest.raises(ValueError, match="puissance"):
        dl.parse_enphase_fichier(chemin)


def test_unite_de_puissance_seule_dans_sa_case_refusee(tmp_path):
    chemin = _fichier(tmp_path, "Date;Production;Unité\n"
                                ";;W\n"
                                "01/10/2026;2400\n")
    with pytest.raises(ValueError, match="puissance"):
        dl.parse_enphase_fichier(chemin)


def test_puissance_dans_une_archive_refusee(tmp_path):
    archive = tmp_path / "rapport.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("octobre.csv", _DEMI_HEURES_EN_W)
    with pytest.raises(ValueError, match="puissance"):
        dl.parse_enphase_fichier(str(archive))


def test_energie_en_wh_ou_kwh_toujours_lue(tmp_path):
    """Le cas courant ne change pas : des Wh au quart d'heure s'additionnent."""
    for entete, valeurs, attendu in (
            ("Énergie produite (Wh)", ("600", "600"), "1,2"),
            ("Production en kWh", ("0,6", "0,6"), "1,2")):
        chemin = _fichier(tmp_path,
                          f"Date/Heure;{entete}\n"
                          f"01/10/2026 12:00;{valeurs[0]}\n"
                          f"01/10/2026 12:15;{valeurs[1]}\n")
        assert dl.parse_enphase_fichier(chemin) == {
            "Prod_Jour": {"01/10/2026": attendu}}


def test_puissance_crete_citee_ne_fait_pas_refuser(tmp_path):
    """Un rapport peut citer la puissance de l'installation : il reste lu."""
    chemin = _fichier(tmp_path, "Installation : 6 kWc\n"
                                "Date;Production (kWh)\n"
                                "01/10/2026;12,5\n")
    assert dl.parse_enphase_fichier(chemin) == {
        "Prod_Jour": {"01/10/2026": "12,5"}}
