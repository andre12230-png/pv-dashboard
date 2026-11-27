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


def test_tout_est_demande_a_l_archive():
    """L'archive a tous les jours jusqu'à hier (mesuré le 27/11/2026) : une
    seule demande suffit, la prévision n'est pas appelée."""
    api = FausseApi()
    aujourdhui = date(2026, 11, 27)
    valeurs = ens.telecharger(44.5, 4.4, date(2026, 1, 1), date(2026, 11, 26),
                              aujourdhui=aujourdhui, lire=api)
    assert [u for u, _ in api.appels] == [ens.URL_ARCHIVE]
    # Pas un jour de trop, pas un jour d'oubli.
    assert len(valeurs) == (date(2026, 11, 26) - date(2026, 1, 1)).days + 1


class OpenMeteoRealiste:
    """Comme la vraie, mesurée le 27/11/2026 : l'archive a chaque jour
    jusqu'à `archive_jusqu_a` ; la prévision ne garde que 60 jours passés
    (cases vides avant), et ses valeurs diffèrent de celles de l'archive."""

    def __init__(self, aujourdhui, archive_jusqu_a=None):
        self.aujourdhui = aujourdhui
        self.archive_jusqu_a = archive_jusqu_a or aujourdhui - pd.Timedelta(days=1)
        self.appels = []

    def __call__(self, url, params):
        self.appels.append((url, params))
        jours = pd.date_range(params["start_date"], params["end_date"])
        irr, soleil = [], []
        for d in jours:
            if url == ens.URL_ARCHIVE:
                connu = d.date() <= self.archive_jusqu_a
                valeur = (18.0, 36000.0)          # 5 kWh/m², 10 h
            else:
                connu = (self.aujourdhui - d.date()).days <= 60
                valeur = (9.0, 14400.0)           # 2,5 kWh/m², 4 h
            irr.append(valeur[0] if connu else None)
            soleil.append(valeur[1] if connu else None)
        return _reponse_jours([d.strftime("%Y-%m-%d") for d in jours], irr, soleil)


def test_le_trou_de_septembre_se_comble_en_un_clic(tmp_path):
    """Avant : du 03/09 au 27/09/2026, les jours étaient demandés à la
    prévision, qui n'en a plus rien ; un nouveau clic redemandait la même
    plage et n'ajoutait aucun jour."""
    releves = tmp_path / "Releves-pv.csv"
    releves.write_text("", encoding="utf-8")
    aujourdhui = date(2026, 11, 27)
    tous = {d.strftime("%Y-%m-%d"): (5.0, 10.0)
            for d in pd.date_range("2026-01-01", "2026-11-26")}
    trou = [d.strftime("%Y-%m-%d") for d in pd.date_range("2026-09-03", "2026-09-27")]
    ens.ecrire_fichier(ens.chemin_fichier(str(releves)),
                       {j: v for j, v in tous.items() if j not in trou})
    ens.mettre_a_jour(str(releves), 44.5, 4.4, date(2026, 1, 1), aujourdhui,
                      lire=OpenMeteoRealiste(aujourdhui))
    apres = ens.lire_fichier(ens.chemin_fichier(str(releves)))
    assert [j for j in trou if j not in apres] == []


def test_l_archive_l_emporte_sur_la_prevision(tmp_path):
    """Un jour connu des deux prend la valeur de l'archive (une mesure),
    pas celle de la prévision (un modèle)."""
    valeurs = ens.telecharger(44.5, 4.4, date(2026, 10, 1), date(2026, 11, 26),
                              aujourdhui=date(2026, 11, 27),
                              lire=OpenMeteoRealiste(date(2026, 11, 27)))
    assert valeurs["2026-11-20"] == (5.0, 10.0)


def test_la_prevision_en_secours_des_derniers_jours():
    """Si l'archive a du retard, la prévision donne les jours qui manquent,
    et seulement eux."""
    api = OpenMeteoRealiste(date(2026, 11, 27), archive_jusqu_a=date(2026, 11, 22))
    valeurs = ens.telecharger(44.5, 4.4, date(2026, 11, 1), date(2026, 11, 26),
                              aujourdhui=date(2026, 11, 27), lire=api)
    assert [u for u, _ in api.appels] == [ens.URL_ARCHIVE, ens.URL_PREVISION]
    assert api.appels[1][1]["start_date"] == "2026-11-23"
    assert valeurs["2026-11-22"] == (5.0, 10.0)      # archive
    assert valeurs["2026-11-25"] == (2.5, 4.0)       # prévision, en secours


def test_les_valeurs_de_la_prevision_sont_remplacees(tmp_path):
    """Les jours enregistrés depuis la prévision (versions d'avant) sont
    redemandés et remplacés par ceux de l'archive."""
    releves = tmp_path / "Releves-pv.csv"
    releves.write_text("", encoding="utf-8")
    aujourdhui = date(2026, 11, 27)
    existantes = {d.strftime("%Y-%m-%d"): (5.0, 10.0)
                  for d in pd.date_range("2026-01-01", "2026-09-27")}
    existantes.update({d.strftime("%Y-%m-%d"): (2.5, 4.0)       # venus de la prévision
                       for d in pd.date_range("2026-09-28", "2026-11-26")})
    ens.ecrire_fichier(ens.chemin_fichier(str(releves)), existantes)
    ens.mettre_a_jour(str(releves), 44.5, 4.4, date(2026, 1, 1), aujourdhui,
                      lire=OpenMeteoRealiste(aujourdhui))
    apres = ens.lire_fichier(ens.chemin_fichier(str(releves)))
    assert apres["2026-09-28"] == (5.0, 10.0)
    assert apres["2026-11-26"] == (5.0, 10.0)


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
    """Les 92 derniers jours (depuis le 27/11/2026, au lieu de 7) : ceux
    qu'une version d'avant a pu prendre à la prévision sont remplacés."""
    existantes = {d.strftime("%Y-%m-%d"): (1.0, 1.0)
                  for d in pd.date_range("2026-01-01", "2026-11-26")}
    plage = ens.jours_a_demander(existantes, date(2026, 1, 1),
                                 date(2026, 11, 27))
    assert plage == (date(2026, 8, 27), date(2026, 11, 26))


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
    # Commune, departement et coordonnees inventes (depot public).
    def lire(url, params):
        assert url == ens.URL_GEOCODAGE and params["name"] == "Bourg-Exemple"
        return {"results": [
            {"name": "Bourg-Exemple", "latitude": 45.11111,
             "longitude": 5.22222, "admin2": "Département-Test",
             "admin1": "Région-Test", "country": "France"}]}
    assert ens.chercher_commune("Bourg-Exemple", lire=lire) == [{
        "libelle": "Bourg-Exemple (Département-Test, France)",
        "commune": "Bourg-Exemple",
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
    cfg, v = _v(texte, commune="Bourg-Exemple", latitude=45.1111,
                longitude=5.2222)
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
        "temps": ["soleil", "couvert", None],
        "attendu_kwh": [12.5, 2.5, float("nan")],
    }, index=jours)
    return df


def _vue_releves(df):
    from PySide6.QtWidgets import QTableWidget

    from gui_theme import LIGHT
    from views.transactions import TransactionsView
    data = SimpleNamespace(df=df, start_oa=None, a_l_ensoleillement=True,
                           puissance_kwc=3.0)
    vue = TransactionsView(data, LIGHT)
    vue.refresh("all")
    table, totaux = vue.findChildren(QTableWidget)[:2]
    lignes = {table.item(r, 0).text(): [table.item(r, c).text()
                                        for c in (1, 2, 3)]
              for r in range(table.rowCount())}
    return vue, table, totaux, lignes


def test_les_releves_journaliers_parlent_en_clair(qapp):
    """Essai du 27/11/2026 : les kWh/m2 et le % « ne parlent pas ».
    Production attendue en kWh et temps en clair a la place."""
    vue, table, totaux, lignes = _vue_releves(_df_avec_soleil())
    entetes = [table.horizontalHeaderItem(c).text()
               for c in range(table.columnCount())]
    assert entetes[1:4] == ["Production\n(kWh)",
                            "Production\nattendue (kWh)", "Temps"]
    assert not any("kWh/m²" in e or "%" in e for e in entetes)
    assert lignes["01/09/2026"] == ["12,0", "12,5", "☀️ Beau soleil, 10\xa0h"]
    assert lignes["02/09/2026"] == ["3,0", "2,5", "☁️ Couvert, 2\xa0h"]
    assert lignes["03/09/2026"][1:] == ["—", "—"]
    assert [totaux.item(0, c).text() for c in (2, 3)] == [
        "15,0", "12\xa0h de soleil"]
    vue.deleteLater()


def test_une_production_sous_l_attendu_s_ecrit_en_rouge(qapp):
    from PySide6.QtGui import QColor

    from gui_theme import LIGHT
    df = _df_avec_soleil()
    df.loc["2026-09-01", "production_kwh"] = 6.0     # 6 pour 12,5 attendus
    vue, table, _, _ = _vue_releves(df)
    rouges = {table.item(r, 0).text() for r in range(table.rowCount())
              if table.item(r, 1).foreground().color() == QColor(LIGHT["debit"])}
    assert rouges == {"01/09/2026"}
    vue.deleteLater()


def test_sans_ensoleillement_les_releves_restent_comme_avant(qapp):
    from PySide6.QtWidgets import QTableWidget

    from gui_theme import LIGHT
    from views.transactions import TransactionsView
    df = _df_avec_soleil().drop(columns=["irradiation_kwh_m2", "soleil_h",
                                         "temps", "attendu_kwh"])
    vue = TransactionsView(SimpleNamespace(df=df, start_oa=None), LIGHT)
    vue.refresh("all")
    table = vue.findChildren(QTableWidget)[0]
    entetes = [table.horizontalHeaderItem(c).text()
               for c in range(table.columnCount())]
    assert not any("attendue" in e or e == "Temps" for e in entetes)
    vue.deleteLater()


def test_sans_production_saisie_l_attendu_est_un_tiret(qapp):
    """Essai du 27/11/2026 : des releves sans production n'ont rien a
    comparer."""
    df = _df_avec_soleil()
    df["production_absente"] = [False, True, False]
    vue, _, totaux, lignes = _vue_releves(df)
    assert lignes["02/09/2026"][1] == "—"
    assert lignes["01/09/2026"][1] == "12,5"
    assert totaux.item(0, 2).text() == "12,5"
    vue.deleteLater()


# ---------- temps et production attendue ----------

def test_le_temps_se_juge_a_la_saison():
    """2 kWh/m2 : beau soleil en decembre ; 1,5 : ciel couvert en juin."""
    jours = pd.date_range("2024-01-01", "2025-12-31")
    plus_beau = pd.Series(
        [2.0 if j.month in (11, 12, 1) else 7.0 for j in jours], index=jours)
    ref = ens.ciel_de_saison(plus_beau)
    assert ens.temps_du_jour(2.0, ref[pd.Timestamp("2025-12-10")]) == "soleil"
    assert ens.temps_du_jour(1.5, ref[pd.Timestamp("2025-06-15")]) == "couvert"
    assert ens.temps_du_jour(3.5, ref[pd.Timestamp("2025-06-15")]) == "nuageux"
    assert ens.temps_du_jour(float("nan"), 2.0) is None


def test_le_temps_suit_les_heures_de_soleil_affichees():
    """« Nuageux, 8 h » en novembre se lisait comme une erreur (essai du
    27/11/2026) : les heures de soleil decident, l'irradiation a defaut."""
    valeurs = {"2026-11-18": (2.07, 8.1), "2026-11-20": (1.62, 7.4),
               "2026-11-23": (2.3, 9.0), "2026-11-16": (1.16, 0.0),
               "2026-11-11": (1.31, 3.2), "2026-11-12": (0.4, None)}
    codes = ens.codes_temps(valeurs)
    assert codes["2026-11-20"] == "soleil"
    assert codes["2026-11-16"] == "couvert"
    assert codes["2026-11-11"] == "nuageux"
    assert codes["2026-11-12"] == "couvert"      # 0,4 / 2,3 : irradiation


def test_texte_du_temps():
    assert ens.texte_temps("soleil", 8.6) == "☀️ Beau soleil, 9\xa0h"
    assert ens.texte_temps("nuageux", None) == "⛅ Nuageux"
    assert ens.texte_temps(None, 5) == "—"


def test_l_attendu_suit_les_beaux_jours_de_l_installation():
    """Des panneaux inclines produisent plus que la formule a plat : le
    rendement vient de leurs propres beaux jours, pas d'une constante."""
    jours = pd.date_range("2026-01-01", "2026-01-31")
    df = pd.DataFrame({"production_kwh": 3.0 * 4.0 * 1.1,     # 110 %
                       "irradiation_kwh_m2": 4.0, "soleil_h": 8.0},
                      index=jours)
    df.loc["2026-01-15", ["production_kwh", "irradiation_kwh_m2",
                          "soleil_h"]] = [1.0, 1.0, 0.5]
    sortie = ens.enrichir(df, None, 3.0)
    assert sortie.loc["2026-01-15", "temps"] == "couvert"
    assert sortie.loc["2026-01-10", "temps"] == "soleil"
    assert sortie.loc["2026-01-10", "attendu_kwh"] == pytest.approx(13.2)
    assert sortie.loc["2026-01-15", "attendu_kwh"] == pytest.approx(3.3)


def test_sans_assez_de_beaux_jours_80_pour_cent():
    jours = pd.date_range("2026-01-01", "2026-01-03")
    df = pd.DataFrame({"production_kwh": 0.0, "irradiation_kwh_m2": 5.0,
                       "soleil_h": 9.0, "production_absente": True},
                      index=jours)
    sortie = ens.enrichir(df, None, 3.0)
    assert sortie["attendu_kwh"].tolist() == pytest.approx([12.0] * 3)


def test_sous_l_attendu():
    assert ens.sous_l_attendu({"production_kwh": 6, "attendu_kwh": 12.5})
    assert not ens.sous_l_attendu({"production_kwh": 10, "attendu_kwh": 12.5})
    # Jour tres sombre : trop incertain pour alerter.
    assert not ens.sous_l_attendu({"production_kwh": 0.1, "attendu_kwh": 0.5})
    assert not ens.sous_l_attendu({"production_kwh": 0, "attendu_kwh": 12,
                                   "production_absente": True})


def test_jours_sans_production(tmp_path):
    import data_loaders as dl
    chemin = tmp_path / "Releves-pv.csv"
    chemin.write_text(
        "Date;Prod_Jour;Inj_Jour;Conso_réseau_Jour;Conso_HC;Conso_HP\n"
        "01/11/2026;5,2;1;10;;\n02/11/2026;;1;10;;\n03/11/2026;0;0;10;;\n",
        encoding="utf-8")
    assert list(dl.jours_sans_production(str(chemin))) == [
        pd.Timestamp("2026-11-02")]


@pytest.mark.parametrize("avec_soleil", [True, False])
def test_la_saisie_dit_ou_voir_un_mois_plus_ancien(qapp, tmp_path,
                                                  avec_soleil):
    """L'auteur cherchait le soleil de septembre dans la Saisie, qui ne
    montre que les 30 derniers jours (27/11/2026) : elle dit ou le trouver."""
    from PySide6.QtWidgets import QLabel

    from gui_theme import LIGHT
    from views.saisie import SaisieView
    chemin = tmp_path / "Releves-pv.csv"
    chemin.write_text(
        "Date;Prod_Jour;Inj_Jour;Conso_réseau_Jour;Conso_HC;Conso_HP\n"
        "01/11/2026;5,2;1;10;;\n", encoding="utf-8")
    if avec_soleil:
        ens.ecrire_fichier(str(tmp_path / ens.NOM_FICHIER),
                           {"2026-11-01": (2.5, 7.0)})
    data = SimpleNamespace(releves_path=str(chemin), df=pd.DataFrame(),
                           current_period="all", puissance_kwc=3.0)
    vue = SaisieView(data, LIGHT)
    vue.refresh("all")
    info = next(lab.text() for lab in vue.findChildren(QLabel)
                if "derniers jours sont affichés" in lab.text())
    assert ("Pour voir un mois plus ancien : onglet « Relevés journaliers »"
            in info)
    assert ("ensoleillement compris" in info) == avec_soleil
    vue.deleteLater()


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
    assert table.horizontalHeaderItem(derniere).text() == "Temps"
    lignes = {table.item(r, 0).text(): table.item(r, derniere)
              for r in range(table.rowCount())}
    case = lignes["01/11/2026"]
    assert case.text() == "☀️ Beau soleil, 7\xa0h"
    assert not case.flags() & Qt.ItemIsEditable
    assert lignes["02/11/2026"].text() == ""
    # Enregistrer ne recopie pas l'ensoleillement dans les releves.
    vue._enregistrer()
    assert "2,5" not in chemin.read_text(encoding="utf-8")
    vue.deleteLater()


# ---------- tableau de bord : le soleil du mois (27/11/2026) ----------

def test_bilan_soleil_du_mois():
    df = _df_avec_soleil()
    bilan = ens.bilan_soleil(df)
    assert bilan["jour_max"] == pd.Timestamp("2026-09-01")
    assert bilan["heures_max"] == 10.0 and bilan["prod_max"] == 12.0
    assert bilan["heures"] == 11.5
    assert bilan["jours"] == {"soleil": 1, "nuageux": 0, "couvert": 1}
    assert bilan["production"] == 15.0 and bilan["attendu"] == 15.0


def test_bilan_soleil_sans_production_saisie():
    df = _df_avec_soleil()
    df["production_absente"] = True
    bilan = ens.bilan_soleil(df)
    assert bilan["prod_max"] is None
    assert bilan["production"] is None and bilan["attendu"] is None


def test_bilan_soleil_sans_ensoleillement():
    df = _df_avec_soleil().drop(columns=["irradiation_kwh_m2"])
    assert ens.bilan_soleil(df) is None


@pytest.mark.parametrize("part, pourcentage, verdict", [
    # 89,8 % s'affichait « 90 % » suivi de « un peu en dessous » (vu sur
    # septembre 2026 chez l'auteur, 27/11/2026) : le verdict suit le chiffre
    # affiche.
    (0.898, "90\xa0%", "vos panneaux ont bien travaillé"),
    (0.894, "89\xa0%", "un peu en dessous"),
    (0.748, "75\xa0%", "un peu en dessous"),
    (0.744, "74\xa0%", "nettement moins"),
])
def test_le_verdict_du_soleil_suit_le_pourcentage_affiche(
        qapp, part, pourcentage, verdict):
    from PySide6.QtWidgets import QLabel

    from gui_theme import LIGHT
    from views.dashboard import DashboardView
    df = _df_avec_soleil()
    # Attendu 12,5 + 2,5 = 15 kWh sur les deux jours qui en ont un.
    df["production_kwh"] = [12.5 * part, 2.5 * part, 7.5]
    vue = DashboardView.__new__(DashboardView)
    vue.theme = LIGHT
    carte = vue._carte_soleil(df, "month-2026-09")
    phrase = next(lab.text() for lab in carte.findChildren(QLabel)
                  if "attendus avec ce soleil" in lab.text())
    assert f"<b>{pourcentage}</b>" in phrase
    assert verdict in phrase
    carte.deleteLater()


def test_le_tableau_de_bord_montre_le_soleil_du_mois(qapp, tmp_path):
    import shutil

    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QLabel

    import app_desktop
    from demo_releves import ecrire_releves_demo
    shutil.copy2(RACINE / "config.yaml", tmp_path / "config.yaml")
    ecrire_releves_demo(tmp_path / "Releves-pv.csv",
                        fin=date(2026, 11, 26))
    ens.ecrire_fichier(str(tmp_path / ens.NOM_FICHIER), {
        d.strftime("%Y-%m-%d"): (2.0, 9.0 if d.day == 12 else 4.0)
        for d in pd.date_range("2024-01-01", "2026-11-26")})
    avant = (app_desktop.BASE_DIR, app_desktop.CONFIG_PATH,
             app_desktop.CONFIG_LOCAL_PATH)
    app_desktop.BASE_DIR = tmp_path
    app_desktop.CONFIG_PATH = tmp_path / "config.yaml"
    app_desktop.CONFIG_LOCAL_PATH = tmp_path / "config-local.yaml"
    try:
        data = app_desktop.build_dataset(app_desktop.load_config())
        win = app_desktop.MainWindow(
            data, settings=QSettings(str(tmp_path / "s.ini"),
                                     QSettings.Format.IniFormat))
        win._appliquer_periode("month-2026-11")
        win._switch_view("dashboard")
        textes = [lab.text() for lab in
                  win.views["dashboard"].findChildren(QLabel)]
        assert "SOLEIL DU MOIS" in [t.upper() for t in textes]
        assert any("Jour le plus ensoleillé" in t and "12/11" in t
                   for t in textes)
        assert any("attendus avec ce soleil" in t for t in textes)
        from conftest import detruire
        detruire(win)
    finally:
        (app_desktop.BASE_DIR, app_desktop.CONFIG_PATH,
         app_desktop.CONFIG_LOCAL_PATH) = avant
