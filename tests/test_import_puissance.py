"""Import d'un fichier de PUISSANCE donne au bouton du reseau.

Audit « nouvel utilisateur » du 11/11/2026, N4 : Enedis propose, a cote de
la consommation journaliere, la « puissance maximale journaliere ». Ce
fichier passait : 5 200 VA devenaient 5,2 kWh d'achat au reseau, avec la
mention « valeurs lues en Wh ». Les en-tetes ci-dessous sont plausibles, pas
copies d'un vrai fichier Enedis (l'audit l'a ecrit de memoire). Valeurs
inventees et rondes.

    py -m pytest tests/test_import_puissance.py
"""
from __future__ import annotations

import pytest

import data_loaders as dl


def _fichier(tmp_path, contenu: str) -> str:
    p = tmp_path / "releve.csv"
    p.write_text(contenu, encoding="utf-8")
    return str(p)


def test_puissance_maximale_avec_son_unite_refusee(tmp_path):
    chemin = _fichier(tmp_path, "Date;Consommation - Puissance maximale (VA)\n"
                                "01/10/2026;5200\n02/10/2026;4800\n")
    with pytest.raises(ValueError, match="puissance") as err:
        dl.parse_enedis_fichier(chemin)
    # Le message dit quoi telecharger a la place.
    assert "consommation" in str(err.value)
    assert "kWh" in str(err.value)


def test_unite_de_puissance_dans_une_case_seule_refusee(tmp_path):
    """Forme des metadonnees Enedis : une ligne de libelles, une ligne de
    valeurs, dont l'unite seule dans sa case."""
    chemin = _fichier(tmp_path,
                      "Identifiant PRM;Type de donnees;Unite\n"
                      "00000000000000;Consommation quotidienne;VA\n"
                      "Horodate;Valeur\n"
                      "2026-10-01;5200\n2026-10-02;4800\n")
    with pytest.raises(ValueError, match="puissance"):
        dl.parse_enedis_fichier(chemin)


@pytest.mark.parametrize("unite", ["kW", "W", "kVA"])
def test_les_autres_unites_de_puissance_refusees(tmp_path, unite):
    chemin = _fichier(tmp_path, f"Date;Consommation ({unite})\n"
                                "01/10/2026;5,2\n")
    with pytest.raises(ValueError, match="puissance"):
        dl.parse_enedis_fichier(chemin)


def test_la_puissance_souscrite_ne_fait_pas_refuser_une_consommation(tmp_path):
    """Un vrai releve de consommation peut citer la puissance du contrat :
    il reste lu."""
    chemin = _fichier(tmp_path,
                      "Puissance souscrite : 9 kVA\n"
                      "Date;Consommation (kWh)\n"
                      "01/10/2026;5,5\n")
    assert dl.parse_enedis_fichier(chemin) == {
        "Conso_réseau_Jour": {"01/10/2026": "5,5"}}


def test_wh_et_kwh_restent_des_energies(tmp_path):
    for entete, valeur, attendu in (("Consommation (Wh)", "5500", "5,5"),
                                    ("Consommation en kWh", "5,5", "5,5")):
        chemin = _fichier(tmp_path, f"Date;{entete}\n01/10/2026;{valeur}\n")
        assert dl.parse_enedis_fichier(chemin) == {
            "Conso_réseau_Jour": {"01/10/2026": attendu}}
