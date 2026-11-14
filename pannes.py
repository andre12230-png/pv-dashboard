"""« Mon installation produit-elle normalement ? » : reperer les arrets et
les baisses de production (cahier des charges du 03/11/2026).

Avant, rien ne les reperait : une panne d'onduleur pouvait couter des
semaines de vente sans un signe. Les regles ne lisent que la production
journaliere deja importee, sans Internet ni meteo :

  A. arret : au moins 2 jours de suite a 0 kWh parmi les 30 derniers jours,
     alors que les jours d'avant produisaient ;
  B. mois faible : le dernier mois termine sous 70 % de la moyenne du meme
     mois des autres annees ;
  C. meilleur jour faible : la meilleure journee de ce mois sous 80 % de la
     moyenne des meilleures journees du meme mois les autres annees. Meme un
     mois gris a presque toujours une belle journee : une baisse de cette
     journee-la trahit plutot une panne partielle (panneau, cable,
     salissure) que la meteo ;
  D. journee sans releve de production : elle compte 0 kWh dans les calculs,
     le bandeau le dit ;
  E. baisse lente (ligne des Statistiques, pas une alerte) : les meilleures
     journees de l'annee, mois pour mois, face aux annees precedentes.

Seuils etalonnes sur un historique reel de 54 mois : aucune fausse alerte.
Les phrases disent « a verifier », jamais « panne » : la neige peut couvrir
des panneaux plusieurs jours. Module sans Qt, pour etre teste seul.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

SEUIL_MOIS = 0.70
SEUIL_MEILLEUR_JOUR = 0.80
SEUIL_BAISSE_LENTE = 0.95
JOURS_ARRET = 2
FENETRE_ARRET = 30

MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre")


def serie_de_production(production: pd.DataFrame) -> pd.Series:
    """La production journaliere, avec un vide (NaN) la ou aucun releve
    n'existe. Le chargement met 0 dans ces cases pour les calculs, et les
    marque dans la colonne « production_absente »."""
    prod = production["production_kwh"].astype(float)
    if "production_absente" in production.columns:
        prod = prod.mask(production["production_absente"] > 0)
    return prod


def jours_releves_par_mois(df: pd.DataFrame) -> pd.Series:
    """Nombre de jours ayant un releve de production, par (annee, mois).
    Sans la marque (donnees d'avant), chaque ligne compte, comme avant."""
    if "production_absente" in df.columns:
        releve = df["production_absente"] == 0
    else:
        releve = pd.Series(True, index=df.index)
    return releve.groupby([df.index.year, df.index.month]).sum()


def _de(nom_du_mois: str) -> str:
    """« de mars », mais « d'avril », « d'août », « d'octobre »."""
    return "d'" if nom_du_mois[0] in "aeiouéèâ" else "de "


def _kwh(valeur: float) -> str:
    return f"{valeur:.1f}".replace(".", ",")


def _date(jour) -> str:
    return f"{jour:%d/%m/%Y}"


def _mois_complets(prod: pd.Series) -> dict:
    """Les mois termines dont chaque jour a un releve : {Period: serie}."""
    fin = prod.index.max()
    complets = {}
    for periode, jours in prod.groupby(prod.index.to_period("M")):
        if periode.end_time.normalize() > fin:
            continue        # mois en cours : jamais juge
        if len(jours) == periode.days_in_month and jours.notna().all():
            complets[periode] = jours
    return complets


def _dernier_mois_compare(prod: pd.Series, mesure) -> dict | None:
    """Le dernier mois termine, mesure (total, meilleur jour...) et rapporte
    a la moyenne du meme mois des autres annees. None si ce mois a un trou
    ou s'il n'existe pas encore d'autre annee pour comparer."""
    if prod.dropna().empty:
        return None
    fin = prod.index.max()
    dernier = (fin + pd.Timedelta(days=1)).to_period("M") - 1
    complets = _mois_complets(prod)
    if dernier not in complets:
        return None
    autres = [mesure(jours) for periode, jours in complets.items()
              if periode.month == dernier.month and periode.year != dernier.year]
    if not autres:
        return None
    reference = sum(autres) / len(autres)
    if reference <= 0:
        return None
    valeur = mesure(complets[dernier])
    return {"mois": dernier, "valeur": valeur, "reference": reference,
            "rapport": valeur / reference}


def arret_de_production(prod: pd.Series, fenetre: int = FENETRE_ARRET,
                        min_jours: int = JOURS_ARRET):
    """(premier jour, dernier jour, nombre de jours) du plus recent arret
    parmi les `fenetre` derniers jours, ou None. Un jour sans releve n'est
    pas un zero : c'est la regle D qui le signale."""
    if prod.dropna().empty:
        return None
    debut_fenetre = prod.index.max() - pd.Timedelta(days=fenetre - 1)
    series, debut, veille = [], None, None
    for jour, est_zero in (prod == 0).items():
        if est_zero and debut is None:
            debut = jour
        elif not est_zero and debut is not None:
            series.append((debut, veille))
            debut = None
        veille = jour
    if debut is not None:
        series.append((debut, veille))
    for debut, fin in reversed(series):
        nombre = (fin - debut).days + 1
        if nombre < min_jours or fin < debut_fenetre:
            continue
        avant = prod[debut - pd.Timedelta(days=7):debut - pd.Timedelta(days=1)]
        if (avant > 0).any():       # les jours d'avant produisaient
            return debut.date(), fin.date(), nombre
    return None


def mois_faible(prod: pd.Series, seuil: float = SEUIL_MOIS) -> dict | None:
    resultat = _dernier_mois_compare(prod, lambda jours: jours.sum())
    return resultat if resultat and resultat["rapport"] < seuil else None


def meilleur_jour_faible(prod: pd.Series,
                         seuil: float = SEUIL_MEILLEUR_JOUR) -> dict | None:
    resultat = _dernier_mois_compare(prod, lambda jours: jours.max())
    return resultat if resultat and resultat["rapport"] < seuil else None


def jours_sans_production(prod: pd.Series) -> list[date]:
    return [jour.date() for jour in prod.index[prod.isna()]]


def alertes_production(prod: pd.Series) -> list[str]:
    """Les phrases A a D du bandeau du Tableau de bord, chacune ouverte par
    « ⚠ », dans l'ordre du cahier des charges."""
    alertes = []
    arret = arret_de_production(prod)
    if arret:
        debut, fin, nombre = arret
        alertes.append(
            f"⚠ Production à 0\xa0kWh du {debut:%d/%m} au {fin:%d/%m} "
            f"({nombre} jours), alors que les jours d'avant produisaient. "
            "Vérifiez l'onduleur et son disjoncteur.")
    faible = mois_faible(prod)
    if faible:
        nom = MOIS[faible["mois"].month - 1]
        ecart = round((1 - faible["rapport"]) * 100)
        alertes.append(
            f"⚠ {nom.capitalize()} a produit {ecart}\xa0% de moins que vos mois "
            f"{_de(nom)}{nom} précédents. Si la météo ne l'explique pas, "
            "vérifiez l'installation.")
    pic = meilleur_jour_faible(prod)
    if pic:
        nom = MOIS[pic["mois"].month - 1]
        alertes.append(
            f"⚠ Votre meilleure journée {_de(nom)}{nom} a produit "
            f"{_kwh(pic['valeur'])}\xa0kWh, contre {_kwh(pic['reference'])}\xa0kWh "
            "en moyenne les autres années. Une partie de l'installation ne "
            "produit peut-être plus (panneau, câble, salissure).")
    manquants = jours_sans_production(prod)
    if manquants:
        n = len(manquants)
        apercu = ", ".join(_date(j) for j in manquants[:3]) + (" …" if n > 3 else "")
        if n == 1:
            alertes.append(f"⚠ 1 jour sans relevé de production ({apercu}) : il "
                           "compte pour 0\xa0kWh tant qu'il n'est pas saisi.")
        else:
            alertes.append(f"⚠ {n} jours sans relevé de production ({apercu}) : "
                           "ils comptent pour 0\xa0kWh tant qu'ils ne sont pas saisis.")
    return alertes


def baisse_lente(prod: pd.Series, seuil: float = SEUIL_BAISSE_LENTE,
                 mois_min: int = 3) -> dict | None:
    """Les meilleures journees de l'annee la plus recente qui compte au
    moins `mois_min` mois comparables, face a celles des memes mois les
    annees precedentes. None sans baisse d'au moins 5 %."""
    complets = _mois_complets(prod)
    for annee in sorted({periode.year for periode in complets}, reverse=True):
        rapports = []
        for periode, jours in complets.items():
            if periode.year != annee:
                continue
            avant = [h.max() for p, h in complets.items()
                     if p.month == periode.month and p.year < annee]
            if avant and sum(avant) > 0:
                rapports.append(jours.max() / (sum(avant) / len(avant)))
        if len(rapports) >= mois_min:
            rapport = sum(rapports) / len(rapports)
            return ({"annee": annee, "rapport": rapport, "mois": len(rapports)}
                    if rapport < seuil else None)
    return None


def phrase_baisse_lente(prod: pd.Series) -> str | None:
    baisse = baisse_lente(prod)
    if baisse is None:
        return None
    ecart = round((1 - baisse["rapport"]) * 100)
    return (f"Vos meilleures journées de {baisse['annee']} produisent {ecart}\xa0% "
            "de moins que les années précédentes, mois pour mois. Une baisse "
            "lente peut venir de salissures, d'une ombre nouvelle ou d'un "
            "panneau affaibli.")
