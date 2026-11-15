"""Deux abonnements dans la grille EDF de comparaison (15/11/2026).

La grille n'avait qu'un abonnement par période, commun à l'option Base et à
l'option Heures pleines / Heures creuses. Or ils ont différé (janvier 2026) :
l'option Base était surestimée, l'autre sous-estimée. Une période peut
désormais donner `abonnement_base` et `abonnement_hphc` ; l'ancien champ
`abonnement`, seul, vaut toujours pour les deux. Données inventées.

    py -m pytest tests/test_abonnements_edf.py
"""
from __future__ import annotations

import pandas as pd
import pytest

import calculations as calc

# Un jour de février 2026 : 28 jours dans le mois.
JOUR = pd.DatetimeIndex(["2026-02-15"])


def _releve() -> pd.DataFrame:
    return pd.DataFrame({"soutirage_kwh": [10.0], "cout_reseau_eur": [3.5],
                         "abonnement_eur": [0.5]}, index=JOUR)


def _grille(**abonnements) -> list[dict]:
    return [{"debut": "2026-01-01", "fin": None, "prix_base": 0.25,
             "prix_hp": 0.30, "prix_hc": 0.18, **abonnements}]


def _parts_fixes(grille) -> tuple[float, float]:
    """La part d'abonnement du jour dans chaque option : coût total moins
    le coût des kWh (10 kWh, sans détail HC / HP : un tiers en HC)."""
    out = calc.comparaison_octopus_edf(_releve(), grille)
    base = out["cout_edf_base_eur"].iloc[0] - 10 * 0.25
    hphc = out["cout_edf_hphc_eur"].iloc[0] - 10 * (0.18 / 3 + 0.30 * 2 / 3)
    return base, hphc


def test_chaque_option_a_son_abonnement():
    base, hphc = _parts_fixes(_grille(abonnement_base=14.0, abonnement_hphc=28.0))
    assert base == pytest.approx(14.0 / 28)
    assert hphc == pytest.approx(28.0 / 28)


def test_l_ancien_champ_seul_vaut_pour_les_deux():
    base, hphc = _parts_fixes(_grille(abonnement=14.0))
    assert base == pytest.approx(14.0 / 28)
    assert hphc == pytest.approx(14.0 / 28)


def test_un_seul_des_deux_nouveaux_champs_complete_l_ancien():
    base, hphc = _parts_fixes(_grille(abonnement=14.0, abonnement_hphc=28.0))
    assert base == pytest.approx(14.0 / 28)
    assert hphc == pytest.approx(28.0 / 28)


def test_les_deux_nouveaux_champs_suffisent():
    assert calc.abonnements_edf(
        {"abonnement_base": 19.0, "abonnement_hphc": 20.0}) == (19.0, 20.0)


def test_une_periode_sans_abonnement_est_dite_en_clair():
    with pytest.raises(ValueError) as erreur:
        calc.abonnements_edf({"debut": "2026-01-01", "prix_base": 0.25})
    texte = str(erreur.value)
    assert "comparaison_edf" in texte and "abonnement" in texte
    assert "2026-01-01" in texte


def test_les_abonnements_suivent_leur_periode():
    """Janvier avec deux abonnements, février avec l'ancien champ."""
    grille = [
        {"debut": "2026-01-01", "fin": "2026-01-31", "abonnement_base": 31.0,
         "abonnement_hphc": 62.0, "prix_base": 0.0, "prix_hp": 0.0, "prix_hc": 0.0},
        {"debut": "2026-02-01", "fin": None, "abonnement": 28.0,
         "prix_base": 0.0, "prix_hp": 0.0, "prix_hc": 0.0},
    ]
    jours = pd.DatetimeIndex(["2026-01-15", "2026-02-15"])
    df = pd.DataFrame({"soutirage_kwh": [10.0, 10.0], "cout_reseau_eur": [3.5, 3.5],
                       "abonnement_eur": [0.5, 0.5]}, index=jours)
    out = calc.comparaison_octopus_edf(df, grille)
    assert list(out["cout_edf_base_eur"]) == pytest.approx([1.0, 1.0])
    assert list(out["cout_edf_hphc_eur"]) == pytest.approx([2.0, 1.0])


# ---------- l'écran : les hypothèses du calcul ----------

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from gui_theme import LIGHT  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


def _hypotheses(grille) -> str:
    from views.octopus_edf import OctopusEdfView
    vue = OctopusEdfView.__new__(OctopusEdfView)
    vue.theme = LIGHT
    jours = pd.date_range("2026-01-01", "2026-03-31", freq="D")
    comp = pd.DataFrame({"soutirage_kwh": 10.0, "soutirage_hc_kwh": 4.0,
                         "soutirage_hp_kwh": 6.0}, index=jours)
    carte = vue._carte_hypotheses(grille, "Mon offre", "EDF Tarif Bleu", comp)
    return " ".join(lbl.text() for lbl in carte.findChildren(QLabel)).replace("\xa0", " ")


def test_les_hypotheses_donnent_les_deux_abonnements_quand_ils_different(qapp):
    texte = _hypotheses(_grille(abonnement_base=19.0, abonnement_hphc=20.0))
    assert "19,00 €/mois en Base" in texte
    assert "20,00 €/mois en heures pleines / creuses" in texte


def test_les_hypotheses_gardent_une_seule_valeur_quand_ils_sont_egaux(qapp):
    texte = _hypotheses(_grille(abonnement=20.0))
    assert "abonnement 20,00 €/mois," in texte
    assert "en Base" not in texte
