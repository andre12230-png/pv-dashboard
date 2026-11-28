# Les outils de test de la Saisie (vue, dialogue...) sont repris de
# test_saisie_view : pytest les passe en parametres, ce que Ruff prendrait
# pour une redefinition.
# ruff: noqa: F811
"""Un import ne remplace plus en silence une valeur deja enregistree.

Constat du 28-11-2026 : le releve quotidien d'un fournisseur se trompait
autour du 7 de chaque mois (consommation mal repartie entre deux jours, ou
environ 1 kWh de trop). Le reimporter remettait l'erreur par-dessus des
valeurs deja verifiees sur les index du compteur, et la fenetre ne disait
que « 1 remplace ». Desormais :
- un jour deja enregistre dont une valeur change de plus de 0,05 kWh est
  liste (date, ancienne valeur -> nouvelle) ;
- l'utilisateur choisit « Garder mes valeurs » ou « Remplacer aussi ces
  jours » ; les jours nouveaux et les petits ecarts (arrondis) passent
  dans les deux cas ;
- le bouton propose d'office est « Garder » pour un fichier CSV (releve
  d'un fournisseur), « Remplacer » pour un classeur Enedis (le compteur).
Valeurs inventees et rondes.

    py -m pytest tests/test_import_gros_ecarts.py
"""
from __future__ import annotations

import pytest

import data_loaders as dl

pytest.importorskip("PySide6")

from test_data_loaders import _classeur_index  # noqa: E402
from test_saisie_view import (  # noqa: E402,F401
    dialogue,
    fichier_choisi,
    qapp,
    vue,
)

# CSV de depart (test_saisie_view) : 02/05/2026 -> total 2, HC 1,5, HP 1,6 ;
# 03/05/2026 -> total 2,5.
GARDER = "Garder mes valeurs"
REMPLACER = "Remplacer aussi ces jours"


def _releve_fournisseur(tmp_path) -> str:
    """Releve quotidien a la forme de celui d'un fournisseur (HC / HP)."""
    p = tmp_path / "suivi_conso.csv"
    p.write_text(
        "Date;Consommation (kWh);Consommation HC (kWh);Consommation HP (kWh)\n"
        # Gros ecart sur un jour deja enregistre : a lister.
        "02/05/2026;4;2;2\n"
        # Ecart d'arrondi (0,01 kWh) : passe sans etre liste.
        "03/05/2026;2,51;1,2;1,3\n"
        # Jour nouveau : ajoute dans tous les cas.
        "04/05/2026;5;2;3\n",
        encoding="utf-8")
    return str(p)


def _lignes(vue) -> dict[str, dict[str, str]]:
    return {r["Date"]: r for r in dl.read_releves_raw(vue.data.releves_path)}


# --- Le tri des ecarts ------------------------------------------------------

def test_gros_ecarts_ne_garde_que_les_changements_de_plus_de_5_centiemes():
    lignes = [{"Date": "01/05/2026", "Conso_réseau_Jour": "10"},
              {"Date": "02/05/2026", "Conso_réseau_Jour": "10"},
              {"Date": "03/05/2026", "Conso_réseau_Jour": ""}]
    valeurs = {"01/05/2026": "11",       # 1 kWh de plus : liste
               "02/05/2026": "10,01",    # arrondi : non
               "03/05/2026": "7",        # case vide remplie : non
               "04/05/2026": "8"}        # jour nouveau : non
    assert dl.gros_ecarts(lignes, "Conso_réseau_Jour", valeurs) == [
        ("01/05/2026", "10", "11")]


def test_gros_ecarts_seuil_de_5_centiemes_exclu():
    lignes = [{"Date": "01/05/2026", "Conso_HC": "10"}]
    assert dl.gros_ecarts(lignes, "Conso_HC", {"01/05/2026": "10,05"}) == []
    assert dl.gros_ecarts(lignes, "Conso_HC", {"01/05/2026": "10,06"}) != []


# --- Dans la vraie fenetre de Saisie ----------------------------------------

def test_le_releve_d_un_fournisseur_liste_les_jours_changes(
        vue, dialogue, fichier_choisi, tmp_path):
    fichier_choisi["path"] = _releve_fournisseur(tmp_path)
    dialogue.choix = "Annuler"

    vue._importer_enedis()

    message = dialogue.messages[0]
    assert "02/05/2026" in message
    # Valeur enregistree et valeur du fichier, en toutes lettres.
    assert "2\xa0kWh enregistré, 4\xa0kWh dans le fichier" in message
    assert "03/05/2026" not in message.split("Contenu du fichier")[0]
    # Le resume dit ce que fait chacun des deux choix, pas seulement le
    # remplacement (« 3 valeurs vont être corrigées » trompait).
    assert "Si vous gardez vos valeurs : " in message
    assert "Si vous remplacez aussi ces jours : " in message
    assert dialogue.actions == [GARDER, REMPLACER]
    # Un fichier CSV (fournisseur) : « Garder » propose d'office.
    assert dialogue.defauts[0] == GARDER
    # Annuler : rien n'est ecrit.
    assert "04/05/2026" not in _lignes(vue)


def test_garder_mes_valeurs_n_applique_que_le_reste(
        vue, dialogue, fichier_choisi, tmp_path):
    fichier_choisi["path"] = _releve_fournisseur(tmp_path)
    dialogue.choix = GARDER

    vue._importer_enedis()

    lignes = _lignes(vue)
    # Le jour deja enregistre ne bouge pas, ses trois valeurs comprises.
    assert lignes["02/05/2026"]["Conso_réseau_Jour"] == "2"
    assert lignes["02/05/2026"]["Conso_HC"] == "1,5"
    assert lignes["02/05/2026"]["Conso_HP"] == "1,6"
    # L'arrondi et le jour nouveau passent.
    assert lignes["03/05/2026"]["Conso_réseau_Jour"] == "2,51"
    assert lignes["04/05/2026"]["Conso_réseau_Jour"] == "5"


def test_remplacer_aussi_ces_jours_applique_tout(
        vue, dialogue, fichier_choisi, tmp_path):
    fichier_choisi["path"] = _releve_fournisseur(tmp_path)
    dialogue.choix = REMPLACER

    vue._importer_enedis()

    lignes = _lignes(vue)
    assert lignes["02/05/2026"]["Conso_réseau_Jour"] == "4"
    assert lignes["02/05/2026"]["Conso_HC"] == "2"
    assert lignes["04/05/2026"]["Conso_réseau_Jour"] == "5"


def test_garder_sans_rien_d_autre_dit_que_rien_ne_change(
        vue, dialogue, fichier_choisi, tmp_path):
    """Un fichier qui ne ferait que changer des jours deja enregistres :
    « Garder » ne change rien, et le resume le dit (et non « rien à changer :
    mêmes valeurs », qui serait faux)."""
    p = tmp_path / "suivi_conso.csv"
    p.write_text(
        "Date;Consommation (kWh);Consommation HC (kWh);Consommation HP (kWh)\n"
        "02/05/2026;4;2;2\n", encoding="utf-8")
    fichier_choisi["path"] = str(p)
    dialogue.choix = GARDER
    avant = open(vue.data.releves_path, encoding="utf-8").read()

    vue._importer_enedis()

    assert "Si vous gardez vos valeurs : rien ne change." in dialogue.messages[0]
    assert "mêmes valeurs" not in dialogue.messages[0]
    assert open(vue.data.releves_path, encoding="utf-8").read() == avant
    assert "gardées" in vue.status_label.text()


def test_l_export_d_index_enedis_propose_de_remplacer(
        vue, dialogue, fichier_choisi, tmp_path):
    """Le compteur fait foi : remplacer est propose d'office, mais les
    jours changes restent listes."""
    chemin = tmp_path / "Export_Index.xlsx"
    _classeur_index(chemin, lignes=[
        ("02/05/2026", 100.0, 60.0, 40.0),
        ("03/05/2026", 105.0, 63.0, 42.0),   # 02/05 : 5 kWh (au lieu de 2)
    ])
    fichier_choisi["path"] = str(chemin)
    dialogue.choix = "Annuler"

    vue._importer_enedis()

    assert "02/05/2026" in dialogue.messages[0]
    assert dialogue.defauts[0] == REMPLACER


def test_sans_gros_ecart_la_question_habituelle(vue, dialogue,
                                                fichier_choisi, tmp_path):
    """Un import qui ne fait qu'ajouter des jours garde sa fenetre a deux
    boutons (« Appliquer l'import » / « Annuler »)."""
    p = tmp_path / "conso.csv"
    p.write_text("Date;Consommation (kWh)\n04/05/2026;5,5\n", encoding="utf-8")
    fichier_choisi["path"] = str(p)
    dialogue.reponse = dialogue.Yes

    vue._importer_enedis()

    assert dialogue.actions is None           # pas de choix a trois boutons
    assert len(dialogue.messages) == 1
    assert _lignes(vue)["04/05/2026"]["Conso_réseau_Jour"] == "5,5"
