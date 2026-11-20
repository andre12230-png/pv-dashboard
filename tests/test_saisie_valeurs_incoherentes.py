# Les outils de test de la Saisie (vue, dates du fichier...) sont repris de
# test_saisie_view : pytest les passe en parametres, ce que Ruff prendrait
# pour une redefinition.
# ruff: noqa: F811
"""Saisie a la main : valeurs incoherentes d'une meme journee.

Audit « nouvel utilisateur » du 11/11/2026, N12 : une injection superieure
a la production (5 produits, 9 injectes) s'enregistrait (autoconsommation a
0, 9 kWh comptes vendus) ; heures creuses + heures pleines differentes du
total aussi (3 + 3 pour 10). L'import prevenait pour le premier cas, la
saisie non. Desormais une question, « Annuler » par defaut ; les journees
non touchees ne sont pas controlees. Valeurs inventees et rondes.

    py -m pytest tests/test_saisie_valeurs_incoherentes.py
"""
from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from test_saisie_view import (  # noqa: E402,F401
    _cellule,
    _dates_du_fichier,
    qapp,
    vue,
)

import views.saisie as saisie_module  # noqa: E402

_DATES_DEPART = ["01/05/2026", "02/05/2026", "03/05/2026"]


@pytest.fixture
def questions(monkeypatch):
    """Intercepte les questions ; `reponse` dit ce que l'on y repond."""
    class _Questions(list):
        etat = {"reponse": False}

    posees = _Questions()
    etat = posees.etat

    def confirmer(_parent, titre, message, action, **_options):
        posees.append((titre, message, action))
        return etat["reponse"]

    monkeypatch.setattr(saisie_module, "confirmer", confirmer)
    return posees


def _nouvelle_journee(vue, **valeurs) -> None:
    _cellule(vue, 0, "Date", "04/05/2026")
    for col, texte in valeurs.items():
        _cellule(vue, 0, col, texte)


def test_injection_superieure_a_la_production_demandee(vue, questions):
    _nouvelle_journee(vue, Prod_Jour="5", Inj_Jour="9")
    assert not vue._enregistrer()
    assert _dates_du_fichier(vue) == _DATES_DEPART
    assert len(questions) == 1
    _titre, message, action = questions[0]
    assert "04/05/2026" in message
    assert "injection" in message and "production" in message
    assert action == "Enregistrer quand même"


def test_hc_plus_hp_different_du_total_demande(vue, questions):
    _nouvelle_journee(vue, Prod_Jour="15", Conso_réseau_Jour="10",
                      Conso_HC="3", Conso_HP="3")
    assert not vue._enregistrer()
    assert _dates_du_fichier(vue) == _DATES_DEPART
    _titre, message, _action = questions[0]
    assert "heures creuses" in message and "10" in message


def test_enregistrer_quand_meme_ecrit(vue, questions):
    questions.etat["reponse"] = True
    _nouvelle_journee(vue, Prod_Jour="5", Inj_Jour="9")
    assert vue._enregistrer()
    assert "04/05/2026" in _dates_du_fichier(vue)


def test_une_journee_coherente_ne_pose_aucune_question(vue, questions):
    _nouvelle_journee(vue, Prod_Jour="15", Inj_Jour="9",
                      Conso_réseau_Jour="10", Conso_HC="4", Conso_HP="6")
    assert vue._enregistrer()
    assert questions == []


def test_un_arrondi_de_hc_plus_hp_ne_pose_aucune_question(vue, questions):
    _nouvelle_journee(vue, Conso_réseau_Jour="10", Conso_HC="3,96",
                      Conso_HP="6,0")
    assert vue._enregistrer()
    assert questions == []


def test_une_journee_non_touchee_n_est_pas_controlee(tmp_path, qapp,
                                                    questions):
    """Une ancienne journee incoherente (venue d'un import) ne bloque pas
    l'enregistrement d'une autre journee."""
    from types import SimpleNamespace

    import gui_theme
    from views.saisie import SaisieView

    csv = tmp_path / "Releves-pv.csv"
    csv.write_text(
        "Date;Prod_Jour;Inj_Jour;Conso_réseau_Jour;Conso_HC;Conso_HP\n"
        "01/05/2026;5;9;10;3;3\n", encoding="utf-8")
    vue = SaisieView(SimpleNamespace(releves_path=str(csv),
                                     current_period="all", puissance_kwc=6.0),
                     gui_theme.LIGHT)
    vue.populate("all")
    _cellule(vue, 0, "Date", "02/05/2026")
    _cellule(vue, 0, "Prod_Jour", "18")
    assert vue._enregistrer()
    assert questions == []


def test_changer_la_production_ne_questionne_pas_les_heures_creuses(
        tmp_path, qapp, questions):
    """Le jour existe deja avec des heures creuses qui ne font pas le total
    (venues d'un import) : en corriger la production ne pose pas de
    question sur ce qu'on n'a pas touche."""
    from types import SimpleNamespace

    import gui_theme
    from views.saisie import SaisieView

    csv = tmp_path / "Releves-pv.csv"
    csv.write_text(
        "Date;Prod_Jour;Inj_Jour;Conso_réseau_Jour;Conso_HC;Conso_HP\n"
        "01/05/2026;20,5;15,2;2;1,5;1,6\n", encoding="utf-8")
    vue = SaisieView(SimpleNamespace(releves_path=str(csv),
                                     current_period="all", puissance_kwc=6.0),
                     gui_theme.LIGHT)
    vue.populate("all")
    _cellule(vue, 1, "Prod_Jour", "21")
    assert vue._enregistrer()
    assert questions == []


# ---------------------------------------------------------------------------
# Une seule des deux cases heures creuses / heures pleines remplie
# (decision de l'auteur du 18/11/2026) : l'autre manque, et le jour n'aurait pas
# de detail complet. Une question, pas un refus.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("remplie, manquante", [
    ({"Conso_HC": "4"}, "heures pleines"),
    ({"Conso_HP": "6"}, "heures creuses"),
])
def test_une_seule_case_hc_ou_hp_est_demandee(vue, questions, remplie,
                                              manquante):
    _nouvelle_journee(vue, Conso_réseau_Jour="10", **remplie)
    assert not vue._enregistrer()
    assert _dates_du_fichier(vue) == _DATES_DEPART
    assert len(questions) == 1
    _titre, message, action = questions[0]
    assert "04/05/2026" in message
    assert f"pas les {manquante}" in message
    assert action == "Enregistrer quand même"


def test_aucune_case_hc_hp_ne_pose_pas_de_question(vue, questions):
    """Le total seul est une saisie permise (jour sans detail)."""
    _nouvelle_journee(vue, Prod_Jour="15", Conso_réseau_Jour="10")
    assert vue._enregistrer()
    assert questions == []


def test_une_seule_case_hc_hp_ancienne_n_est_pas_controlee(tmp_path, qapp,
                                                          questions):
    """Un jour venu d'un import avec une seule case ne bloque pas la
    correction d'une autre valeur."""
    from types import SimpleNamespace

    import gui_theme
    from views.saisie import SaisieView

    csv = tmp_path / "Releves-pv.csv"
    csv.write_text(
        "Date;Prod_Jour;Inj_Jour;Conso_réseau_Jour;Conso_HC;Conso_HP\n"
        "01/05/2026;20,5;15,2;10;4;\n", encoding="utf-8")
    vue = SaisieView(SimpleNamespace(releves_path=str(csv),
                                     current_period="all", puissance_kwc=6.0),
                     gui_theme.LIGHT)
    vue.populate("all")
    _cellule(vue, 1, "Prod_Jour", "21")
    assert vue._enregistrer()
    assert questions == []


def test_le_message_d_une_case_manquante_ne_parle_pas_de_contradiction(
        vue, questions):
    _nouvelle_journee(vue, Conso_réseau_Jour="10", Conso_HC="4")
    assert not vue._enregistrer()
    _titre, message, _action = questions[0]
    assert "Il manque une case" in message
    assert "se contredisent" not in message
    assert "injection" not in message.lower()


def test_une_contradiction_et_une_case_manquante_se_disent_ensemble(
        vue, questions):
    """Deux journees touchees : l'une se contredit, l'autre est a moitie
    remplie. Une seule question, avec les deux paragraphes."""
    _nouvelle_journee(vue, Prod_Jour="5", Inj_Jour="9")
    # Une journee deja enregistree dont on vide les heures creuses.
    _cellule(vue, 1, "Conso_HC", "")
    assert not vue._enregistrer()
    assert len(questions) == 1
    _titre, message, _action = questions[0]
    assert "Ces valeurs se contredisent" in message
    assert "Il manque aussi une case" in message
