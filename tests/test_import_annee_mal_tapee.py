# Les outils de test de la Saisie (vue, dialogue...) sont repris de
# test_saisie_view : pytest les passe en parametres, ce que Ruff prendrait
# pour une redefinition.
# ruff: noqa: F811
"""Import d'un fichier avec une annee mal tapee (1926, 2006 pour 2026).

Audit « nouvel utilisateur » du 11/11/2026, N11. La Saisie refuse une annee
d'avant 2000 et demande confirmation d'une date de plus d'un an avant le
premier releve depuis le 12/11/2026 (tests/test_corrections_avant_sortie.py).
Les imports, eux, acceptaient encore une ligne datee de 1926 ou de 2006 :
une seule suffit a ajouter des dizaines d'annees de jours vides (« 36 531
jours » dans la barre du bas, moyennes par jour faussees). Desormais :
- une annee d'avant 2000 fait refuser le fichier, comme dans la Saisie ;
- une date isolee, a plus d'un an de tous les autres releves (ceux du
  fichier et ceux deja enregistres), donne une alerte en tete du
  recapitulatif, « Annuler » par defaut. Un historique de plusieurs annees,
  dont les dates se suivent, passe sans alerte.
Valeurs inventees et rondes.

    py -m pytest tests/test_import_annee_mal_tapee.py
"""
from __future__ import annotations

import pytest

import data_loaders as dl

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QMessageBox  # noqa: E402
from test_saisie_view import (  # noqa: E402,F401
    dialogue,
    fichier_choisi,
    qapp,
    vue,
)


def _fichier(tmp_path, contenu: str, nom: str = "releve.csv") -> str:
    p = tmp_path / nom
    p.write_text(contenu, encoding="utf-8")
    return str(p)


# --- Une annee d'avant 2000 : refus ---------------------------------------

@pytest.mark.parametrize("date_tapee", ["01/10/1926", "1926-10-01",
                                        "01/10/1999"])
def test_production_d_avant_2000_refusee(tmp_path, date_tapee):
    chemin = _fichier(tmp_path, "Date;Production (kWh)\n"
                                f"01/10/2026;12,5\n{date_tapee};11\n")
    with pytest.raises(ValueError, match="avant 2000") as err:
        dl.parse_enphase_fichier(chemin, [])
    assert "01/10/" in str(err.value)


def test_reseau_d_avant_2000_refuse(tmp_path):
    chemin = _fichier(tmp_path, "Date;Consommation (kWh)\n"
                                "01/10/2026;5\n01/10/1926;6\n")
    with pytest.raises(ValueError, match="avant 2000"):
        dl.parse_enedis_fichier(chemin, [])


# --- Une date isolee : alerte ----------------------------------------------

def _lignes(*dates: str) -> list[dict[str, str]]:
    return [{"Date": d} for d in dates]


def test_une_date_isolee_est_signalee():
    alerte = dl.controle_dates_isolees(
        _lignes("01/05/2026", "02/05/2026"),
        {"03/05/2026": "5", "03/05/2006": "6"})
    assert alerte is not None
    assert "03/05/2006" in alerte
    assert "03/05/2026" not in alerte


def test_un_historique_qui_se_suit_n_est_pas_signale():
    """Trois ans d'historique d'un coup, avant le premier releve : legitime."""
    historique = {f"{j:02d}/{m:02d}/{a}": "10"
                  for a in (2023, 2024, 2025) for m in range(1, 13)
                  for j in (1, 15)}
    assert dl.controle_dates_isolees(_lignes("01/05/2026"),
                                     historique) is None


def test_un_premier_import_d_un_seul_jour_n_est_pas_signale():
    assert dl.controle_dates_isolees([], {"01/10/2026": "5"}) is None


def test_un_jour_loin_des_releves_deja_enregistres_est_signale():
    """Le fichier n'a qu'une ligne, mais elle tombe vingt ans avant tout le
    reste : c'est la faute de frappe typique."""
    alerte = dl.controle_dates_isolees(
        _lignes("01/05/2026", "02/05/2026"), {"01/05/2006": "5"})
    assert alerte is not None and "01/05/2006" in alerte


# --- Dans la vraie fenetre de Saisie ---------------------------------------

def test_l_import_d_une_date_isolee_alerte_et_annuler_par_defaut(
        vue, dialogue, fichier_choisi, tmp_path):
    fichier_choisi["path"] = _fichier(
        tmp_path, "Date;Consommation (kWh)\n04/05/2026;5,5\n04/05/2006;6\n")
    dialogue.reponse = dialogue.No

    vue._importer_enedis()

    assert "04/05/2006" in dialogue.messages[0]
    assert "plus d'un an" in dialogue.messages[0]
    assert dialogue.defauts[0] == QMessageBox.No
    # Annuler : rien n'est ecrit.
    dates = {r["Date"] for r in dl.read_releves_raw(vue.data.releves_path)}
    assert "04/05/2006" not in dates


def test_l_import_ordinaire_reste_sans_alerte(vue, dialogue, fichier_choisi,
                                              tmp_path):
    fichier_choisi["path"] = _fichier(
        tmp_path, "Date;Consommation (kWh)\n04/05/2026;5,5\n")
    dialogue.reponse = dialogue.No

    vue._importer_enedis()

    assert "plus d'un an" not in dialogue.messages[0]
    assert dialogue.defauts[0] == QMessageBox.Yes
