"""Import d'un releve du reseau a plusieurs colonnes de chiffres.

Audit « nouvel utilisateur » du 11/11/2026, N3 : seule la premiere colonne
contenant un nombre etait lue, sans un mot. Quatre fichiers plausibles,
quatre resultats faux. Valeurs inventees et rondes.

    py -m pytest tests/test_import_plusieurs_colonnes.py
"""
from __future__ import annotations

import pytest

import data_loaders as dl


def _fichier(tmp_path, contenu: str) -> str:
    p = tmp_path / "releve.csv"
    p.write_text(contenu, encoding="utf-8")
    return str(p)


def test_la_colonne_des_euros_est_ignoree(tmp_path):
    """« Coût (€) » placee avant la consommation : les euros etaient pris
    pour des kWh (3,85 au lieu de 20,6)."""
    chemin = _fichier(tmp_path, "Date;Coût (€);Consommation (kWh)\n"
                                "01/10/2026;3,85;20,6\n"
                                "02/10/2026;4,10;22,0\n")
    resultat = dl.parse_enedis_fichier(chemin)
    assert resultat == {"Conso_réseau_Jour": {"01/10/2026": "20,6",
                                              "02/10/2026": "22"}}


def test_deux_colonnes_d_heures_creuses_et_pleines_refusees(tmp_path):
    """Les heures pleines etaient ignorees : 12,571 kWh au lieu de 20,6."""
    chemin = _fichier(tmp_path,
                      "Date;Consommation heures creuses (Wh);"
                      "Consommation heures pleines (Wh)\n"
                      "01/10/2026;12571;8029\n")
    with pytest.raises(ValueError, match="plusieurs colonnes de chiffres"):
        dl.parse_enedis_fichier(chemin)


def test_une_colonne_par_couleur_tempo_refusee(tmp_path):
    chemin = _fichier(tmp_path,
                      "Date;Consommation Bleu HC (kWh);Consommation Bleu HP (kWh);"
                      "Consommation Blanc HC (kWh);Consommation Blanc HP (kWh)\n"
                      "01/10/2026;2,0;3,2;;\n"
                      "02/10/2026;;;5,1;7,2\n")
    with pytest.raises(ValueError, match="plusieurs colonnes de chiffres") as err:
        dl.parse_enedis_fichier(chemin)
    # Le message nomme les colonnes trouvees, pour que l'on s'y retrouve.
    assert "Consommation Bleu HC (kWh)" in str(err.value)


def test_date_et_heure_dans_deux_colonnes_refusees(tmp_path):
    """Une ligne par demi-heure : seule la derniere restait (0,6 kWh au lieu
    de 14,4)."""
    lignes = ["Date;Heure;Consommation (kWh)"]
    for demi_heure in range(48):
        h, m = divmod(demi_heure * 30, 60)
        lignes.append(f"01/10/2026;{h:02d}:{m:02d};0,3")
    chemin = _fichier(tmp_path, "\n".join(lignes) + "\n")
    with pytest.raises(ValueError, match="courbe de charge"):
        dl.parse_enedis_fichier(chemin)


def test_une_seule_colonne_de_chiffres_reste_lue(tmp_path):
    """Le cas courant ne change pas."""
    chemin = _fichier(tmp_path, "Date;Consommation (kWh)\n01/10/2026;5,5\n")
    assert dl.parse_enedis_fichier(chemin) == {
        "Conso_réseau_Jour": {"01/10/2026": "5,5"}}
