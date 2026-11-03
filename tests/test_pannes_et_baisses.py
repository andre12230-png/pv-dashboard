"""« Mon installation produit-elle normalement ? » (cahier des charges du
03/11/2026, seuils valides par l'auteur le meme jour).

Avant : rien ne reperait une panne. Une journee sans releve de production
comptait 0\xa0kWh sans le dire (data_loaders), et un mois troue passait pour
complet dans les Statistiques. Releves inventes et ronds.
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

import pannes


def serie(debut: str, valeurs) -> pd.Series:
    """Une production journaliere inventee a partir de `debut`."""
    jours = pd.date_range(debut, periods=len(valeurs), freq="D")
    return pd.Series(list(valeurs), index=jours, dtype=float)


def annees(mois_valeurs: dict, fin: str) -> pd.Series:
    """Production du 01/01/2024 a `fin` comprise : {(annee, mois):\xa0kWh par
    jour} ; les mois absents valent 10\xa0kWh par jour."""
    jours = pd.date_range("2024-01-01", fin, freq="D")
    return pd.Series([float(mois_valeurs.get((j.year, j.month), 10.0)) for j in jours],
                     index=jours)


# ─── A. Production arrêtée ─────────────────────────────────────────────────

def test_trois_jours_a_zero_apres_des_jours_productifs():
    prod = serie("2026-03-01", [12.0] * 11 + [0.0, 0.0, 0.0] + [11.0] * 3)
    alertes = pannes.alertes_production(prod)
    assert any("Production à 0\xa0kWh du 12/03 au 14/03 (3 jours)" in a for a in alertes)
    assert any("Vérifiez l'onduleur et son disjoncteur" in a for a in alertes)


def test_un_seul_jour_a_zero_ne_suffit_pas():
    prod = serie("2026-03-01", [12.0] * 11 + [0.0] + [11.0] * 5)
    assert pannes.arret_de_production(prod) is None


def test_arret_toujours_en_cours_a_la_fin_des_releves():
    prod = serie("2026-03-01", [12.0] * 10 + [0.0, 0.0])
    assert pannes.arret_de_production(prod) == (date(2026, 3, 11), date(2026, 3, 12), 2)


def test_zeros_du_tout_debut_ne_sont_pas_un_arret():
    """Rien ne produisait avant : pas de comparaison possible."""
    prod = serie("2026-03-01", [0.0, 0.0, 0.0] + [12.0] * 10)
    assert pannes.arret_de_production(prod) is None


def test_arret_ancien_de_plus_de_30_jours_n_alerte_plus():
    prod = serie("2026-01-01", [12.0] * 10 + [0.0] * 3 + [12.0] * 40)
    assert pannes.arret_de_production(prod) is None


def test_jour_sans_releve_n_est_pas_un_zero():
    prod = serie("2026-03-01", [12.0] * 10 + [np.nan, np.nan] + [12.0] * 3)
    assert pannes.arret_de_production(prod) is None


# ─── B. Mois faible ─────────────────────────────────────────────────────────

def test_mois_termine_sous_70_pour_cent_des_autres_annees():
    # Mars 2026 à moitié de mars 2024 et 2025 ; relevés jusqu'au 10/04/2026.
    prod = annees({(2026, 3): 5.0}, "2026-04-10")
    faible = pannes.mois_faible(prod)
    assert faible is not None and faible["mois"] == pd.Period("2026-03", freq="M")
    assert round(faible["rapport"], 2) == 0.50
    assert any("⚠ Mars a produit 50\xa0% de moins que vos mois de mars précédents. "
               "Si la météo ne l'explique pas, vérifiez l'installation." in a
               for a in pannes.alertes_production(prod))


def test_mois_a_75_pour_cent_ne_declenche_rien():
    prod = annees({(2026, 3): 7.5}, "2026-04-10")
    assert pannes.mois_faible(prod) is None


def test_la_premiere_annee_n_a_rien_a_comparer():
    prod = serie("2026-01-01", [10.0] * 59 + [2.0] * 31 + [10.0] * 5)   # mars très faible
    assert pannes.mois_faible(prod) is None
    assert pannes.meilleur_jour_faible(prod) is None


def test_le_mois_en_cours_n_est_jamais_juge():
    # Avril 2026 très faible mais pas terminé ; mars 2026 normal.
    prod = annees({(2026, 4): 1.0}, "2026-04-20")
    assert pannes.mois_faible(prod) is None


def test_un_mois_troue_n_est_pas_juge():
    prod = annees({(2026, 3): 5.0}, "2026-04-10")
    prod[pd.Timestamp("2026-03-15")] = np.nan
    assert pannes.mois_faible(prod) is None


# ─── C. Meilleur jour faible ────────────────────────────────────────────────

def test_meilleur_jour_sous_80_pour_cent():
    prod = annees({(2026, 3): 10.0}, "2026-04-10")
    for annee_ in (2024, 2025):
        prod[pd.Timestamp(f"{annee_}-03-20")] = 30.0     # belle journée de mars
    prod[pd.Timestamp("2026-03-20")] = 21.0              # 70 % des autres
    faible = pannes.meilleur_jour_faible(prod)
    assert faible is not None and round(faible["rapport"], 2) == 0.70
    assert any("⚠ Votre meilleure journée de mars a produit 21,0\xa0kWh, contre 30,0\xa0kWh "
               "en moyenne les autres années. Une partie de l'installation ne "
               "produit peut-être plus (panneau, câble, salissure)." in a
               for a in pannes.alertes_production(prod))


def test_elision_devant_un_mois_qui_commence_par_une_voyelle():
    prod = annees({(2026, 8): 5.0}, "2026-09-10")
    for annee_ in (2024, 2025):
        prod[pd.Timestamp(f"{annee_}-08-20")] = 30.0
    alertes = " ".join(pannes.alertes_production(prod))
    assert "Août a produit" in alertes and "vos mois d'août précédents" in alertes
    assert "Votre meilleure journée d'août" in alertes


def test_meilleur_jour_a_85_pour_cent_ne_declenche_rien():
    prod = annees({}, "2026-04-10")
    for annee_ in (2024, 2025):
        prod[pd.Timestamp(f"{annee_}-03-20")] = 30.0
    prod[pd.Timestamp("2026-03-20")] = 25.5
    assert pannes.meilleur_jour_faible(prod) is None


# ─── D. Journée sans relevé de production ───────────────────────────────────

def test_jour_sans_releve_de_production_est_signale():
    prod = serie("2026-02-10", [10.0] * 5 + [np.nan] + [10.0] * 5)
    assert pannes.jours_sans_production(prod) == [date(2026, 2, 15)]
    assert ("⚠ 1 jour sans relevé de production (15/02/2026) : il compte pour "
            "0\xa0kWh tant qu'il n'est pas saisi." in pannes.alertes_production(prod))


def test_plusieurs_jours_sans_releve():
    prod = serie("2026-02-10", [10.0, np.nan, np.nan, 10.0, np.nan, np.nan, 10.0])
    texte = [a for a in pannes.alertes_production(prod) if "sans relevé" in a][0]
    assert texte.startswith("⚠ 4 jours sans relevé de production (11/02/2026, "
                            "12/02/2026, 14/02/2026 …) : ils comptent")


def test_installation_qui_produit_normalement_ne_dit_rien():
    assert pannes.alertes_production(annees({}, "2026-04-10")) == []


def test_le_chargement_marque_la_production_absente(tmp_path):
    """Une date manquante et une case vide : la production vaut toujours 0
    pour les calculs, mais elle est marquée absente (comme la consommation)."""
    import data_loaders as dl
    chemin = tmp_path / "Releves-pv.csv"
    chemin.write_text(
        "Date;Prod_Jour;Inj_Jour;Conso_réseau_Jour;Conso_HC;Conso_HP\n"
        "01/03/2026;10,0;5,0;8,0;;\n"
        "02/03/2026;;5,0;8,0;;\n"
        "04/03/2026;10,0;5,0;8,0;;\n", encoding="utf-8")
    production, _ = dl.load_releves_pv(str(chemin))
    assert production["production_kwh"].tolist() == [10.0, 0.0, 0.0, 10.0]
    assert production["production_absente"].tolist() == [0.0, 1.0, 1.0, 0.0]
    prod = pannes.serie_de_production(production)
    assert pannes.jours_sans_production(prod) == [date(2026, 3, 2), date(2026, 3, 3)]


def test_les_statistiques_ne_comptent_que_les_jours_releves():
    """Défaut de l'audit du 03/11/2026 : un jour manquant faisait passer le
    mois pour complet (28 lignes en février, dont une remplie de zéros)."""
    jours = pd.date_range("2026-02-01", "2026-02-28", freq="D")
    df = pd.DataFrame({"production_kwh": 10.0, "production_absente": 0.0}, index=jours)
    df.loc["2026-02-15", ["production_kwh", "production_absente"]] = [0.0, 1.0]
    assert pannes.jours_releves_par_mois(df).loc[(2026, 2)] == 27
    # Sans la marque (fichiers d'avant), chaque ligne compte, comme avant.
    assert pannes.jours_releves_par_mois(df[["production_kwh"]]).loc[(2026, 2)] == 28


def test_le_bandeau_affiche_les_alertes():
    from views._helpers import fraicheur_donnees
    texte, en_retard = fraicheur_donnees(
        {"production_kwh": date(2026, 4, 10)}, aujourdhui=date(2026, 4, 11),
        alertes_production=["⚠ Mars a produit 50\xa0% de moins que vos mois de mars "
                            "précédents."])
    assert "Mars a produit 50\xa0% de moins" in texte
    assert en_retard is True


# ─── E. Baisse lente ────────────────────────────────────────────────────────

def test_baisse_lente_des_meilleures_journees():
    prod = annees({}, "2026-10-31")
    for annee_, pic in ((2024, 30.0), (2025, 30.0), (2026, 27.0)):
        for m in range(1, 11):
            prod[pd.Timestamp(f"{annee_}-{m:02d}-15")] = pic
    texte = pannes.phrase_baisse_lente(prod)
    assert texte == ("Vos meilleures journées de 2026 produisent 10\xa0% de moins que "
                     "les années précédentes, mois pour mois. Une baisse lente "
                     "peut venir de salissures, d'une ombre nouvelle ou d'un "
                     "panneau affaibli.")


def test_petite_variation_n_est_pas_une_baisse():
    prod = annees({}, "2026-10-31")
    for annee_, pic in ((2024, 30.0), (2025, 30.0), (2026, 29.0)):
        for m in range(1, 11):
            prod[pd.Timestamp(f"{annee_}-{m:02d}-15")] = pic
    assert pannes.phrase_baisse_lente(prod) is None


def test_baisse_lente_demande_trois_mois_comparables():
    prod = annees({}, "2026-02-28")
    for annee_, pic in ((2025, 30.0), (2026, 20.0)):
        for m in (1, 2):
            prod[pd.Timestamp(f"{annee_}-{m:02d}-15")] = pic
    assert pannes.phrase_baisse_lente(prod) is None
