"""Ensoleillement du jour, recupere chez Open-Meteo (demande du 27/11/2026).

Aucun test ne va sur Internet : les reponses d'Open-Meteo sont simulees.
"""
from __future__ import annotations

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import yaml

import ensoleillement as ens
import reglages as rg

RACINE = Path(__file__).resolve().parent.parent


def _reponse_jours(dates, irr_mj, soleil_s):
    return {"daily": {"time": dates, "shortwave_radiation_sum": irr_mj,
                      "sunshine_duration": soleil_s}}


class FausseApi:
    """Rend, pour chaque demande, une valeur par jour de la plage, et
    retient les adresses appelees."""

    def __init__(self):
        self.appels = []

    def __call__(self, url, params):
        self.appels.append((url, params))
        jours = pd.date_range(params["start_date"], params["end_date"])
        return _reponse_jours([d.strftime("%Y-%m-%d") for d in jours],
                              [18.0] * len(jours), [36000.0] * len(jours))


# ---------- conversions et plages ----------

def test_les_unites_sont_converties():
    """MJ/m2 -> kWh/m2 (÷ 3,6), secondes -> heures. Un jour sans valeur
    (pas encore publie) n'est pas garde."""
    def lire(url, params):
        return _reponse_jours(["2026-06-01", "2026-06-02"],
                              [27.0, None], [43200.0, None])
    valeurs = ens.telecharger(44.5, 4.4, date(2026, 6, 1), date(2026, 6, 2),
                              aujourdhui=date(2026, 6, 10), lire=lire)
    assert valeurs == {"2026-06-01": (7.5, 12.0)}


def test_les_jours_anciens_vont_a_l_archive_les_recents_a_la_prevision():
    api = FausseApi()
    aujourdhui = date(2026, 11, 27)
    valeurs = ens.telecharger(44.5, 4.4, date(2026, 1, 1), date(2026, 11, 26),
                              aujourdhui=aujourdhui, lire=api)
    urls = [u for u, _ in api.appels]
    assert urls == [ens.URL_ARCHIVE, ens.URL_PREVISION]
    # Pas un jour de trop, pas un jour d'oubli, pas de chevauchement.
    assert len(valeurs) == (date(2026, 11, 26) - date(2026, 1, 1)).days + 1
    assert api.appels[0][1]["end_date"] < api.appels[1][1]["start_date"]


def test_seule_la_position_part():
    """Ni releves ni nom : latitude, longitude, dates et grandeurs."""
    api = FausseApi()
    ens.telecharger(44.5, 4.4, date(2026, 11, 1), date(2026, 11, 2),
                    aujourdhui=date(2026, 11, 27), lire=api)
    for _, params in api.appels:
        assert set(params) == {"latitude", "longitude", "start_date",
                               "end_date", "daily", "timezone"}


def test_premiere_recuperation_depuis_la_mise_en_service():
    plage = ens.jours_a_demander({}, date(2026, 1, 1), date(2026, 11, 27))
    assert plage == (date(2026, 1, 1), date(2026, 11, 26))


def test_ensuite_seuls_les_derniers_jours_sont_redemandes():
    existantes = {d.strftime("%Y-%m-%d"): (1.0, 1.0)
                  for d in pd.date_range("2026-01-01", "2026-11-26")}
    plage = ens.jours_a_demander(existantes, date(2026, 1, 1),
                                 date(2026, 11, 27))
    assert plage == (date(2026, 11, 20), date(2026, 11, 26))


def test_un_trou_est_redemande():
    existantes = {d.strftime("%Y-%m-%d"): (1.0, 1.0)
                  for d in pd.date_range("2026-01-01", "2026-11-26")}
    del existantes["2026-03-15"]
    plage = ens.jours_a_demander(existantes, date(2026, 1, 1),
                                 date(2026, 11, 27))
    assert plage == (date(2026, 3, 15), date(2026, 11, 26))


def test_mise_en_service_aujourd_hui_rien_a_demander():
    assert ens.jours_a_demander({}, date(2026, 11, 27),
                                date(2026, 11, 27)) is None


# ---------- le fichier ----------

def test_le_fichier_est_a_cote_des_releves_et_se_relit(tmp_path):
    releves = tmp_path / "Releves-pv.csv"
    releves.write_text("Date;Prod_Jour\n", encoding="utf-8")
    ajoutes, modifies = ens.mettre_a_jour(
        str(releves), 44.5, 4.4, date(2026, 11, 1),
        aujourdhui=date(2026, 11, 4), lire=FausseApi())
    assert (ajoutes, modifies) == (3, 0)
    fichier = tmp_path / ens.NOM_FICHIER
    texte = fichier.read_text(encoding="utf-8")
    assert texte.splitlines()[0] == "Date;Irradiation_kWh_m2;Soleil_h"
    assert "01/11/2026;5;10" in texte
    # Les releves ne sont pas touches.
    assert releves.read_text(encoding="utf-8") == "Date;Prod_Jour\n"
    assert ens.lire_fichier(str(fichier))["2026-11-03"] == (5.0, 10.0)


def test_une_seconde_recuperation_ne_change_rien(tmp_path):
    releves = tmp_path / "Releves-pv.csv"
    for _ in range(2):
        resultat = ens.mettre_a_jour(
            str(releves), 44.5, 4.4, date(2026, 11, 1),
            aujourdhui=date(2026, 11, 4), lire=FausseApi())
    assert resultat == (0, 0)


def test_un_echec_n_ecrit_rien(tmp_path):
    def panne(url, params):
        raise ens.EnsoleillementIndisponible("Open-Meteo ne répond pas.")
    with pytest.raises(ens.EnsoleillementIndisponible):
        ens.mettre_a_jour(str(tmp_path / "Releves-pv.csv"), 44.5, 4.4,
                          date(2026, 11, 1), aujourdhui=date(2026, 11, 4),
                          lire=panne)
    assert not (tmp_path / ens.NOM_FICHIER).exists()


def test_colonnes_alignees_sur_les_releves(tmp_path):
    releves = tmp_path / "Releves-pv.csv"
    ens.ecrire_fichier(str(tmp_path / ens.NOM_FICHIER),
                       {"2026-11-02": (2.5, 4.0)})
    index = pd.date_range("2026-11-01", "2026-11-03")
    cols = ens.en_colonnes(str(releves), index)
    assert list(cols.index) == list(index)
    assert pd.isna(cols.loc["2026-11-01", "irradiation_kwh_m2"])
    assert cols.loc["2026-11-02", "irradiation_kwh_m2"] == 2.5
    assert cols.loc["2026-11-02", "soleil_h"] == 4.0


def test_sans_fichier_colonnes_vides(tmp_path):
    index = pd.date_range("2026-11-01", "2026-11-03")
    cols = ens.en_colonnes(str(tmp_path / "Releves-pv.csv"), index)
    assert cols["irradiation_kwh_m2"].isna().all()


# ---------- rendement ----------

def test_rendement():
    # 3 kWc, 5 kWh/m2 : 15 kWh au mieux ; 12 kWh produits = 80 %.
    assert ens.rendement(12.0, 5.0, 3.0) == pytest.approx(0.8)


@pytest.mark.parametrize("prod, irr, kwc", [
    (12.0, 0.0, 3.0), (12.0, 5.0, 0.0), (12.0, float("nan"), 3.0),
    (12.0, None, 3.0)])
def test_rendement_impossible(prod, irr, kwc):
    assert ens.rendement(prod, irr, kwc) is None


# ---------- recherche de commune ----------

def test_chercher_une_commune():
    def lire(url, params):
        assert url == ens.URL_GEOCODAGE and params["name"] == "Bourg-Exemple"
        return {"results": [
            {"name": "Bourg-Exemple", "latitude": 45.11111, "longitude": 5.22222,
             "admin2": "Ardèche", "admin1": "Auvergne-Rhône-Alpes",
             "country": "France"}]}
    assert ens.chercher_commune("Bourg-Exemple", lire=lire) == [{
        "libelle": "Bourg-Exemple (Ardèche, France)", "commune": "Bourg-Exemple",
        "latitude": 45.1111, "longitude": 5.2222}]


def test_commune_introuvable():
    assert ens.chercher_commune("Zzzz", lire=lambda u, p: {}) == []


# ---------- « Mes reglages » ----------

def _v(texte, **changements):
    cfg = yaml.safe_load(texte)
    v = rg.lire_reglages(cfg)
    v.update(changements)
    return cfg, v


def test_le_lieu_s_ajoute_au_modele_livre():
    texte = (RACINE / "config.yaml").read_text(encoding="utf-8")
    cfg, v = _v(texte, commune="Bourg-Exemple", latitude=45.1111, longitude=5.2222)
    nouveau = rg.appliquer_reglages(texte, cfg, v)
    relu = yaml.safe_load(nouveau)
    assert relu == rg.reglages_attendus(cfg, v)
    assert relu["installation"]["commune"] == "Bourg-Exemple"
    assert relu["installation"]["latitude"] == 45.1111
    # Relu, il redonne la meme chose : rien a reecrire.
    cfg2, v2 = _v(nouveau)
    assert v2["commune"] == "Bourg-Exemple" and v2["longitude"] == 5.2222
    assert rg.appliquer_reglages(nouveau, cfg2, v2) == nouveau


def test_sans_lieu_le_modele_ne_change_pas():
    texte = (RACINE / "config.yaml").read_text(encoding="utf-8")
    cfg, v = _v(texte)
    assert v["commune"] == "" and v["latitude"] is None
    assert rg.appliquer_reglages(texte, cfg, v) == texte


def test_position_de_l_appli():
    from app_data import AppData
    data = SimpleNamespace(cfg={"installation": {"latitude": 44.5,
                                                 "longitude": 4.4}})
    assert AppData.position.fget(data) == (44.5, 4.4)
    assert AppData.position.fget(SimpleNamespace(cfg={})) is None


# ---------- la promesse ----------

def test_seul_ce_module_va_sur_internet():
    """La seule connexion de l'application : la Notice le promet."""
    for fichier in list(RACINE.glob("*.py")) + list(RACINE.glob("views/*.py")):
        if fichier.name == "ensoleillement.py":
            continue
        source = fichier.read_text(encoding="utf-8")
        for interdit in ("import urllib", "import http", "import socket",
                         "import requests", "QtNetwork"):
            assert interdit not in source, f"{fichier.name} : {interdit}"


def test_la_source_est_citee():
    """Licence CC BY 4.0 d'Open-Meteo : attribution obligatoire."""
    from views.aide import NOTICE_HTML
    assert "Open-Meteo" in NOTICE_HTML and "CC BY 4.0" in NOTICE_HTML
    readme = (RACINE / "README.md").read_text(encoding="utf-8")
    assert "Open-Meteo" in readme and "CC BY 4.0" in readme


# ---------- les ecrans ----------

@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


def _df_avec_soleil():
    jours = pd.date_range("2026-09-01", "2026-09-03", freq="D")
    df = pd.DataFrame({
        "production_kwh": [12.0, 3.0, 7.5],
        "autoconsommation_kwh": 4.0, "injection_kwh": 6.0,
        "soutirage_kwh": 8.0, "revenu_vente_eur": 0.6,
        "economie_eur": 0.9, "cout_reseau_eur": 2.0,
        "bilan_jour_eur": -0.5,
        "irradiation_kwh_m2": [5.0, 1.0, float("nan")],
        "soleil_h": [10.0, 1.5, float("nan")],
    }, index=jours)
    return df


def test_les_releves_journaliers_montrent_soleil_et_rendement(qapp):
    from PySide6.QtWidgets import QTableWidget

    from gui_theme import LIGHT
    from views.transactions import TransactionsView
    df = _df_avec_soleil()
    data = SimpleNamespace(df=df, start_oa=None, a_l_ensoleillement=True,
                           puissance_kwc=3.0)
    vue = TransactionsView(data, LIGHT)
    vue.refresh("all")
    table, totaux = vue.findChildren(QTableWidget)[:2]
    entetes = [table.horizontalHeaderItem(c).text()
               for c in range(table.columnCount())]
    assert entetes[2:4] == ["Ensoleillement\n(kWh/m²)", "Rendement\n(%)"]
    lignes = {table.item(r, 0).text(): [table.item(r, c).text()
                                        for c in (2, 3)]
              for r in range(table.rowCount())}
    assert lignes["01/09/2026"] == ["5,0", "80"]     # 12 / (3 x 5)
    assert lignes["03/09/2026"] == ["—", "—"]
    # Total : 6 kWh/m2 sur les jours connus, (12 + 3) / (3 x 6) = 83 %.
    assert [totaux.item(0, c).text() for c in (2, 3)] == ["6", "83"]
    vue.deleteLater()


def test_sans_ensoleillement_les_releves_restent_comme_avant(qapp):
    from PySide6.QtWidgets import QTableWidget

    from gui_theme import LIGHT
    from views.transactions import TransactionsView
    df = _df_avec_soleil().drop(columns=["irradiation_kwh_m2", "soleil_h"])
    vue = TransactionsView(SimpleNamespace(df=df, start_oa=None), LIGHT)
    vue.refresh("all")
    table = vue.findChildren(QTableWidget)[0]
    entetes = [table.horizontalHeaderItem(c).text()
               for c in range(table.columnCount())]
    assert not any("Ensoleillement" in e for e in entetes)
    vue.deleteLater()


def test_sans_production_saisie_le_rendement_est_un_tiret(qapp):
    """Essai du 27/11/2026 : des releves sans production affichaient 0 %,
    comme une panne."""
    from PySide6.QtWidgets import QTableWidget

    from gui_theme import LIGHT
    from views.transactions import TransactionsView
    df = _df_avec_soleil()
    df["production_absente"] = [False, True, False]
    data = SimpleNamespace(df=df, start_oa=None, a_l_ensoleillement=True,
                           puissance_kwc=3.0)
    vue = TransactionsView(data, LIGHT)
    vue.refresh("all")
    table, totaux = vue.findChildren(QTableWidget)[:2]
    lignes = {table.item(r, 0).text(): table.item(r, 3).text()
              for r in range(table.rowCount())}
    assert lignes["02/09/2026"] == "—"
    assert lignes["01/09/2026"] == "80"
    # Total : sur le seul jour qui a production et soleil.
    assert totaux.item(0, 3).text() == "80"
    vue.deleteLater()


def test_jours_sans_production(tmp_path):
    import data_loaders as dl
    chemin = tmp_path / "Releves-pv.csv"
    chemin.write_text(
        "Date;Prod_Jour;Inj_Jour;Conso_réseau_Jour;Conso_HC;Conso_HP\n"
        "01/11/2026;5,2;1;10;;\n02/11/2026;;1;10;;\n03/11/2026;0;0;10;;\n",
        encoding="utf-8")
    assert list(dl.jours_sans_production(str(chemin))) == [
        pd.Timestamp("2026-11-02")]


def test_la_saisie_montre_l_ensoleillement_sans_l_enregistrer(qapp, tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QTableWidget

    from gui_theme import LIGHT
    from views.saisie import SaisieView
    chemin = tmp_path / "Releves-pv.csv"
    chemin.write_text(
        "Date;Prod_Jour;Inj_Jour;Conso_réseau_Jour;Conso_HC;Conso_HP\n"
        "01/11/2026;5,2;1;10;;\n02/11/2026;;1;10;;\n", encoding="utf-8")
    ens.ecrire_fichier(str(tmp_path / ens.NOM_FICHIER),
                       {"2026-11-01": (2.5, 7.0)})
    data = SimpleNamespace(releves_path=str(chemin), df=pd.DataFrame(),
                           current_period="all", puissance_kwc=3.0)
    vue = SaisieView(data, LIGHT)
    vue.refresh("all")
    table = vue.findChildren(QTableWidget)[0]
    derniere = table.columnCount() - 1
    assert table.horizontalHeaderItem(derniere).text() == \
        "Ensoleillement\n(kWh/m²)"
    lignes = {table.item(r, 0).text(): table.item(r, derniere)
              for r in range(table.rowCount())}
    case = lignes["01/11/2026"]
    assert case.text() == "2,5"
    assert not case.flags() & Qt.ItemIsEditable
    assert lignes["02/11/2026"].text() == ""
    # Enregistrer ne recopie pas l'ensoleillement dans les releves.
    vue._enregistrer()
    assert "2,5" not in chemin.read_text(encoding="utf-8")
    vue.deleteLater()
