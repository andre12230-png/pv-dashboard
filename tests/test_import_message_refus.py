"""N20 (audit du 11-11-2026) : un refus clair de l'application ne doit pas
etre suivi de « Le fichier est peut-etre abime... », qui le contredit.

    py -m pytest tests/test_import_message_refus.py
"""
import zipfile

import pytest

pytest.importorskip("PySide6")

from views.saisie import texte_import_impossible  # noqa: E402


def test_refus_redige_par_l_application_sans_phrase_contradictoire():
    exc = ValueError("Ce fichier donne plusieurs valeurs par jour : c'est "
                     "une courbe de charge.")
    texte = texte_import_impossible(exc)
    assert "courbe de charge" in texte
    assert "abîmé" not in texte


def test_fichier_vraiment_abime_garde_la_piste_du_format():
    texte = texte_import_impossible(zipfile.BadZipFile("File is not a zip"))
    assert "abîmé" in texte


def test_erreur_technique_garde_la_phrase_finale():
    texte = texte_import_impossible(PermissionError(13, "refus", "r.csv"))
    assert "Import impossible" in texte
    assert "d'un autre format que celui attendu" in texte
