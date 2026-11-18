"""Rapport de production ou la meme heure apparait deux fois.

Audit « nouvel utilisateur » du 11/11/2026, N9 : un bloc colle deux fois
dans le rapport etait additionne, 3,5 kWh au lieu de 1,76. Decision
de l'auteur (18/11/2026) : refuser le fichier, avec l'heure en cause. Un
doublon a 0 ne change pas le total et ne fait pas refuser : la nuit du
passage a l'heure d'hiver, l'heure de 2 h a 3 h existe vraiment deux fois
dans un rapport a l'heure locale, et la production y vaut 0. Valeurs
inventees et rondes.

    py -m pytest tests/test_import_production_doublons.py
"""
from __future__ import annotations

import zipfile

import pytest

import data_loaders as dl


def _fichier(tmp_path, contenu: str) -> str:
    p = tmp_path / "production.csv"
    p.write_text(contenu, encoding="utf-8")
    return str(p)


_BLOC = "2026-10-01 12:00:00;850\n2026-10-01 12:15:00;910\n"
_COLLE_DEUX_FOIS = "Horodate;Energie (Wh)\n" + 2 * _BLOC


def test_bloc_colle_deux_fois_refuse(tmp_path):
    with pytest.raises(ValueError, match="deux fois") as err:
        dl.parse_enphase_fichier(_fichier(tmp_path, _COLLE_DEUX_FOIS))
    # Le message cite l'heure en cause.
    assert "2026-10-01 12:00:00" in str(err.value)


def test_meme_jour_deux_fois_dans_un_releve_quotidien_refuse(tmp_path):
    chemin = _fichier(tmp_path, "Date;Production (kWh)\n"
                                "01/10/2026;12,5\n01/10/2026;12,5\n")
    with pytest.raises(ValueError, match="deux fois"):
        dl.parse_enphase_fichier(chemin)


def test_heure_dans_sa_propre_colonne(tmp_path):
    """« date;heure;valeur » : deux heures differentes du meme jour restent
    lues, la meme heure deux fois est refusee."""
    bon = ("Date;Heure;Energie (Wh)\n"
           "01/10/2026;12:00;850\n01/10/2026;12:15;910\n")
    assert dl.parse_enphase_fichier(_fichier(tmp_path, bon)) == {
        "Prod_Jour": {"01/10/2026": "1,8"}}
    double = bon + "01/10/2026;12:00;850\n"
    with pytest.raises(ValueError, match="deux fois"):
        dl.parse_enphase_fichier(_fichier(tmp_path, double))


def test_doublon_a_zero_du_changement_d_heure_accepte(tmp_path):
    chemin = _fichier(tmp_path,
                      "Horodate;Energie (Wh)\n"
                      "2026-10-25 02:00:00;0\n2026-10-25 02:00:00;0\n"
                      "2026-10-25 12:00:00;600\n")
    assert dl.parse_enphase_fichier(chemin) == {
        "Prod_Jour": {"25/10/2026": "0,6"}}


def test_un_rapport_au_quart_d_heure_sans_doublon_reste_lu(tmp_path):
    chemin = _fichier(tmp_path, "Horodate;Energie (Wh)\n" + _BLOC)
    assert dl.parse_enphase_fichier(chemin) == {
        "Prod_Jour": {"01/10/2026": "1,8"}}


def test_doublon_dans_une_archive_refuse(tmp_path):
    archive = tmp_path / "rapport.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("octobre.csv", _COLLE_DEUX_FOIS)
    with pytest.raises(ValueError, match="deux fois"):
        dl.parse_enphase_fichier(str(archive))
