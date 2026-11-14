"""Chiffres faux sans avertissement (audit a blanc du 03-11-2026).

D3 : l'unite (Wh ou kWh) etait cherchee dans TOUT le fichier importe. Une
     seule ligne « Total (kWh) » sous les donnees faisait lire des Wh comme
     des kWh : valeurs 1 000 fois trop grandes.
D4 : un jour declare « douteux » (config-local.yaml) sans facture pour le
     recaler gardait sa valeur douteuse dans les totaux, alors que le modele
     promet qu'il est « traite comme n'ayant pas de releve ».
D2 : une date presente deux fois dans les releves : les calculs gardent la
     derniere ligne, la Saisie montre les deux. Rien ne le disait.

Chaque test a d'abord ete vu en echec. Toutes les valeurs sont inventees.
"""
from __future__ import annotations

from datetime import date

import pytest
import yaml

import data_loaders as dl
import imports_releves
from views._helpers import fraicheur_donnees

# -----------------------------------------------------------------------------
# D3 — unite lue dans l'en-tete seulement
# -----------------------------------------------------------------------------

# En-tete muet sur l'unite, valeurs en Wh, et une ligne de total en kWh
# SOUS les donnees : c'est elle qui trompait la lecture.
CSV_WH_TOTAL_KWH = (
    "Type de donnees;Consommation quotidienne\n"
    "Date;Valeur\n"
    "01/05/2026;5000\n"
    "02/05/2026;6000\n"
    "Total (kWh);11\n"
)


def test_enedis_csv_unite_lue_dans_l_entete_seulement():
    _, valeurs = imports_releves.parse_enedis_csv_texte(CSV_WH_TOTAL_KWH, [])
    assert valeurs["01/05/2026"] == "5"
    assert valeurs["02/05/2026"] == "6"


def test_production_csv_unite_lue_dans_l_entete_seulement():
    texte = ("Date;Production\n"
             "01/05/2026;12000\n"
             "02/05/2026;14000\n"
             "Total (kWh);26\n")
    valeurs = imports_releves.parse_enphase_texte(texte, [])
    assert valeurs["01/05/2026"] == "12"
    assert valeurs["02/05/2026"] == "14"


def test_enedis_excel_unite_lue_dans_l_entete_seulement(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Consommation"
    ws.append(["Date", "Valeur"])
    ws.append(["01/05/2026", 5000])
    ws.append(["02/05/2026", 6000])
    ws.append(["Total (kWh)", 11])
    chemin = tmp_path / "conso.xlsx"
    wb.save(chemin)
    resultat = imports_releves.parse_enedis_xlsx(str(chemin), [])
    valeurs = next(iter(resultat.values()))
    assert valeurs["01/05/2026"] == "5"
    assert valeurs["02/05/2026"] == "6"


def test_unite_annoncee_dans_l_entete_toujours_respectee():
    # Garde-fou : la correction ne doit pas faire oublier une unite que
    # l'en-tete annonce bel et bien.
    texte = ("Type de donnees;Consommation quotidienne\n"
             "Date;Valeur (Wh)\n"
             "01/05/2026;50\n")
    _, valeurs = imports_releves.parse_enedis_csv_texte(texte, [])
    assert valeurs["01/05/2026"] == "0,05"


# -----------------------------------------------------------------------------
# D4 — jour douteux sans facture : compte comme un jour sans releve
# -----------------------------------------------------------------------------

pytest.importorskip("PySide6")

import app_desktop  # noqa: E402


def _donnees(tmp_path, monkeypatch, releves: str, sources: dict):
    """Le modele livre, sur quelques journees inventees, avec des sources
    supplementaires (celles qu'on ecrit d'habitude dans config-local.yaml)."""
    cfg = yaml.safe_load(app_desktop.CONFIG_PATH.read_text(encoding="utf-8"))
    (tmp_path / "config.yaml").write_text(
        yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(app_desktop, "BASE_DIR", tmp_path)
    monkeypatch.setattr(app_desktop, "CONFIG_PATH", tmp_path / "config.yaml")
    monkeypatch.setattr(app_desktop, "CONFIG_LOCAL_PATH",
                        tmp_path / "config-local.yaml")
    (tmp_path / "Releves-pv.csv").write_text(
        ";".join(dl.RELEVES_HEADER) + "\n" + releves, encoding="utf-8")
    lu = app_desktop.normaliser_config(
        app_desktop._lire_yaml(tmp_path / "config.yaml"))
    lu["sources"].update(sources)
    app_desktop.verifier_config(lu)
    return app_desktop.build_dataset(lu)


RELEVES_TROIS_JOURS = (
    "01/06/2026;20;12;5;2;3\n"
    "02/06/2026;18;10;30;10;20\n"   # le jour « douteux » : 30 kWh interpoles
    "03/06/2026;19;11;4;2;2\n"
)


def test_jour_douteux_sans_facture_ne_compte_plus(tmp_path, monkeypatch):
    data = _donnees(tmp_path, monkeypatch, RELEVES_TROIS_JOURS, {
        "conso_reseau_douteuse": [
            {"debut": "2026-06-02", "fin": "2026-06-02", "motif": "panne"}],
    })
    jour = data.df.loc["2026-06-02"]
    assert jour["soutirage_kwh"] == 0
    assert jour["conso_absente"] == 1          # signale comme sans releve
    # Les jours voisins ne bougent pas.
    assert data.df.loc["2026-06-01", "soutirage_kwh"] == 5
    assert data.df.loc["2026-06-03", "soutirage_kwh"] == 4


def test_jour_douteux_recale_sur_facture_garde_sa_part(tmp_path, monkeypatch):
    # Garde-fou : avec une facture qui le couvre, le jour douteux recoit le
    # solde de la facture, comme avant.
    data = _donnees(tmp_path, monkeypatch, RELEVES_TROIS_JOURS, {
        "conso_reseau_douteuse": [
            {"debut": "2026-06-02", "fin": "2026-06-02", "motif": "panne"}],
        "conso_reseau_recalee": [
            {"debut": "2026-06-01", "fin": "2026-06-03", "total_kwh": 15,
             "source": "facture inventee"}],
    })
    assert data.df.loc["2026-06-02", "soutirage_kwh"] > 0
    assert data.df["soutirage_kwh"].sum() == pytest.approx(15)


# -----------------------------------------------------------------------------
# D2 — date en double : dite, au tableau de bord et dans la Saisie
# -----------------------------------------------------------------------------

def test_dates_en_double_reperees(tmp_path):
    p = tmp_path / "Releves-pv.csv"
    p.write_text(
        ";".join(dl.RELEVES_HEADER) + "\n"
        "01/06/2026;20;12;5;2;3\n"
        "02/06/2026;18;10;7;3;4\n"
        "02/06/2026;18;10;9;4;5\n"
        "03/06/2026;19;11;4;2;2\n", encoding="utf-8")
    assert dl.dates_en_double(str(p)) == ["02/06/2026"]


def test_pas_de_date_en_double_rien_a_dire(tmp_path):
    p = tmp_path / "Releves-pv.csv"
    p.write_text(
        ";".join(dl.RELEVES_HEADER) + "\n"
        "01/06/2026;20;12;5;2;3\n02/06/2026;18;10;7;3;4\n", encoding="utf-8")
    assert dl.dates_en_double(str(p)) == []


def test_bandeau_dit_la_date_en_double():
    texte, en_retard = fraicheur_donnees(
        {"production_kwh": date(2026, 6, 3)}, aujourdhui=date(2026, 6, 3),
        dates_en_double=["02/06/2026"])
    assert "02/06/2026" in texte
    assert "deux fois" in texte
    assert "dernière" in texte       # dit laquelle compte
    assert en_retard                 # bandeau en orange


def test_le_tableau_de_bord_recoit_les_dates_en_double(tmp_path, monkeypatch):
    data = _donnees(tmp_path, monkeypatch,
                    "01/06/2026;20;12;5;2;3\n"
                    "02/06/2026;18;10;7;3;4\n"
                    "02/06/2026;18;10;9;4;5\n", {})
    assert data.dates_en_double == ["02/06/2026"]
    # Les calculs gardent la derniere ligne : c'est ce que le bandeau dit.
    assert data.df.loc["2026-06-02", "soutirage_kwh"] == 9


def test_la_saisie_dit_la_date_en_double_et_la_bonne_ligne(tmp_path):
    # Dans la vraie fenetre : le message s'affiche, et la plus haute des
    # deux lignes est bien celle que les calculs gardent (9 kWh).
    from types import SimpleNamespace

    from conftest import detruire
    from PySide6.QtWidgets import QApplication, QLabel

    import gui_theme
    from views.saisie import SaisieView

    QApplication.instance() or QApplication([])
    csv = tmp_path / "Releves-pv.csv"
    csv.write_text(
        ";".join(dl.RELEVES_HEADER) + "\n"
        "01/06/2026;20;12;5;2;3\n"
        "02/06/2026;18;10;7;3;4\n"
        "02/06/2026;18;10;9;4;5\n", encoding="utf-8")
    data = SimpleNamespace(releves_path=str(csv), current_period="all",
                           puissance_kwc=6.0)
    vue = SaisieView(data, gui_theme.LIGHT)
    try:
        vue.populate("all")
        textes = " ".join(lbl.text() for lbl in vue.findChildren(QLabel))
        assert "en double : 02/06/2026" in textes
        col_date = vue.COLS.index("Date")
        col_conso = vue.COLS.index("Conso_réseau_Jour")
        lignes = [r for r in range(vue.table.rowCount())
                  if vue.table.item(r, col_date)
                  and vue.table.item(r, col_date).text() == "02/06/2026"]
        assert len(lignes) == 2
        plus_haute = min(lignes)
        assert vue.table.item(plus_haute, col_conso).text() == "9"
    finally:
        detruire(vue)
