"""Ensoleillement du jour : ce que le soleil a envoye sur les panneaux.

Pourquoi ce module ?
    La production d'une journee ne dit rien seule : 8 kWh un jour de grand
    soleil trahissent un souci (panneaux sales, onduleur en defaut, ombre),
    8 kWh un jour couvert sont une belle journee. Il faut, a cote, ce que le
    ciel a donne. Demande du 27/11/2026.

D'ou viennent les chiffres ?
    D'Open-Meteo (open-meteo.com) : gratuit pour un usage non commercial,
    sans cle ni inscription. Licence des donnees CC BY 4.0 : la source doit
    etre citee partout ou les chiffres s'affichent (voir ATTRIBUTION).

    - L'irradiation du jour (« shortwave_radiation_sum », en MJ/m2,
      convertie en kWh/m2) : l'energie solaire recue au sol. C'est elle qui
      explique la production.
    - La duree d'ensoleillement (« sunshine_duration », en secondes,
      convertie en heures) : plus parlante pour tout le monde.

    Deux adresses : l'archive (des mesures, reanalyse), demandee pour tous
    les jours jusqu'a hier, et l'API de prevision (un modele), seulement en
    secours pour les derniers jours que l'archive n'aurait pas encore.
    Mesure du 27/11/2026 : l'archive avait chaque jour jusqu'a la veille ;
    la prevision ne gardait que 60 jours passes (cases vides avant), et ses
    valeurs s'ecartaient de l'archive (4,1 h de soleil contre 7,0 h un jour
    de septembre). Avant ce jour, les 85 derniers jours etaient demandes a
    la prevision : trou de 25 jours dans le fichier, jamais comble.

La seule connexion de l'application
    L'application ne se connectait a rien. Elle ne le fait toujours qu'a la
    demande : un clic sur « Récupérer l'ensoleillement » (ou « Rechercher »
    dans « Mes réglages »). Seule la position de l'installation part ; ni
    releves, ni nom, ni quoi que ce soit d'autre.

Ou sont rangees les valeurs ?
    Dans un fichier a part, Ensoleillement.csv, a cote des releves : meme
    format francais (« ; », virgule decimale, dates JJ/MM/AAAA). Pas dans
    Releves-pv.csv : une ligne n'y portant que l'ensoleillement serait un
    jour fantome a 0 kWh pour tous les calculs, et la Saisie quotidienne ne
    doit pas changer. Le fichier se recree entier a chaque recuperation.

Ce module ne depend pas de Qt : il se teste seul.
"""
from __future__ import annotations

import csv
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, timedelta

import numpy as np
import pandas as pd

ATTRIBUTION = "Données d'ensoleillement : Open-Meteo.com (CC BY 4.0)"
NOM_FICHIER = "Ensoleillement.csv"
COLONNES = ["Date", "Irradiation_kWh_m2", "Soleil_h"]

URL_GEOCODAGE = "https://geocoding-api.open-meteo.com/v1/search"
URL_ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
URL_PREVISION = "https://api.open-meteo.com/v1/forecast"

# L'API de prevision ne garde que 60 jours passes d'irradiation et de
# soleil (mesure du 27/11/2026) : en secours, on ne lui demande rien avant.
JOURS_API_PREVISION = 60
# Les derniers jours sont redemandes a chaque fois : leurs valeurs, encore
# provisoires, s'affinent pendant quelques jours, et ceux qu'une version
# d'avant le 27/11/2026 a pris a la prevision (un modele) sont remplaces
# par ceux de l'archive (des mesures). 92 jours : une seule demande.
JOURS_A_RAFRAICHIR = 92
DELAI_SECONDES = 20

# 1 kWh = 3,6 MJ.
MJ_PAR_KWH = 3.6


class EnsoleillementIndisponible(RuntimeError):
    """La recuperation a echoue ; le message dit pourquoi, en francais."""


# ----------------------------------------------------------------------
# Reseau
# ----------------------------------------------------------------------

def _lire_json(url: str, params: dict) -> dict:
    adresse = f"{url}?{urllib.parse.urlencode(params)}"
    requete = urllib.request.Request(
        adresse, headers={"User-Agent": "pv-dashboard"})
    try:
        with urllib.request.urlopen(requete, timeout=DELAI_SECONDES) as rep:
            return json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raison = ""
        try:
            raison = json.loads(exc.read().decode("utf-8")).get("reason", "")
        except (ValueError, OSError, AttributeError):
            pass
        raise EnsoleillementIndisponible(
            f"Open-Meteo a refusé la demande (erreur {exc.code})"
            + (f" : {raison}" if raison else ".")) from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise EnsoleillementIndisponible(
            "Open-Meteo ne répond pas. Vérifiez que l'ordinateur est "
            "connecté à Internet, puis réessayez.") from None
    except ValueError:
        raise EnsoleillementIndisponible(
            "La réponse d'Open-Meteo est illisible. Réessayez plus "
            "tard.") from None


def chercher_commune(nom: str, lire=_lire_json) -> list[dict]:
    """Les communes de ce nom : [{libelle, commune, latitude, longitude}].

    Le libelle ajoute le departement et le pays (« Bourg-Exemple (Ardèche,
    France) ») : plusieurs communes portent souvent le meme nom."""
    nom = (nom or "").strip()
    if len(nom) < 2:
        return []
    reponse = lire(URL_GEOCODAGE, {"name": nom, "count": 10,
                                   "language": "fr", "format": "json"})
    resultats = []
    for r in reponse.get("results") or []:
        try:
            lat, lon = float(r["latitude"]), float(r["longitude"])
        except (KeyError, TypeError, ValueError):
            continue
        precisions = [p for p in (r.get("admin2") or r.get("admin1"),
                                  r.get("country")) if p]
        libelle = str(r.get("name") or nom)
        if precisions:
            libelle += f" ({', '.join(precisions)})"
        resultats.append({"libelle": libelle, "commune": str(r.get("name") or nom),
                          "latitude": round(lat, 4), "longitude": round(lon, 4)})
    return resultats


def _demander(url: str, lat: float, lon: float, debut: date, fin: date,
              lire) -> dict[str, tuple[float | None, float | None]]:
    reponse = lire(url, {
        "latitude": lat, "longitude": lon,
        "start_date": debut.isoformat(), "end_date": fin.isoformat(),
        "daily": "shortwave_radiation_sum,sunshine_duration",
        "timezone": "auto",
    })
    jours = reponse.get("daily") or {}
    dates = jours.get("time") or []
    irr = jours.get("shortwave_radiation_sum") or [None] * len(dates)
    soleil = jours.get("sunshine_duration") or [None] * len(dates)
    valeurs = {}
    for d, i, s in zip(dates, irr, soleil, strict=False):
        i = None if i is None else round(float(i) / MJ_PAR_KWH, 2)
        s = None if s is None else round(float(s) / 3600, 1)
        if i is not None or s is not None:
            valeurs[d] = (i, s)
    return valeurs


def telecharger(lat: float, lon: float, debut: date, fin: date,
                aujourdhui: date | None = None,
                lire=_lire_json) -> dict[str, tuple[float | None, float | None]]:
    """{« AAAA-MM-JJ » : (irradiation kWh/m2, soleil en h)} de debut a fin.

    Tout est demande a l'archive. Les jours qu'elle n'a pas encore (les
    tout derniers, si elle a du retard) sont demandes a la prevision, en
    secours, s'ils sont dans ses JOURS_API_PREVISION derniers jours ; un
    jour connu des deux garde la valeur de l'archive. Les jours sans valeur
    nulle part (pas encore publies) sont absents du resultat."""
    aujourdhui = aujourdhui or date.today()
    if fin < debut:
        return {}
    valeurs = _demander(URL_ARCHIVE, lat, lon, debut, fin, lire)
    limite = aujourdhui - timedelta(days=JOURS_API_PREVISION)
    manquants = [jour for jour in (debut + timedelta(days=i)
                                   for i in range((fin - debut).days + 1))
                 if jour >= limite and jour.isoformat() not in valeurs]
    if manquants:
        secours = _demander(URL_PREVISION, lat, lon, manquants[0], fin, lire)
        for jour, valeur in secours.items():
            valeurs.setdefault(jour, valeur)
    return valeurs


# ----------------------------------------------------------------------
# Le fichier Ensoleillement.csv
# ----------------------------------------------------------------------

def chemin_fichier(releves_path: str) -> str:
    """Ensoleillement.csv, dans le dossier des releves."""
    return os.path.join(os.path.dirname(os.path.abspath(releves_path)),
                        NOM_FICHIER)


def _nombre_fr(x: float | None) -> str:
    return "" if x is None else f"{x:g}".replace(".", ",")


def _lire_nombre(texte: str) -> float | None:
    texte = (texte or "").strip().replace(",", ".")
    if not texte:
        return None
    try:
        return float(texte)
    except ValueError:
        return None


def lire_fichier(path: str) -> dict[str, tuple[float | None, float | None]]:
    """Le contenu du fichier, cle « AAAA-MM-JJ ». Vide s'il n'existe pas."""
    if not os.path.exists(path):
        return {}
    valeurs = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for ligne in csv.DictReader(f, delimiter=";"):
            try:
                j, m, a = (int(x) for x in (ligne.get("Date") or "").split("/"))
                cle = date(a, m, j).isoformat()
            except ValueError:
                continue
            valeurs[cle] = (_lire_nombre(ligne.get("Irradiation_kWh_m2")),
                            _lire_nombre(ligne.get("Soleil_h")))
    return valeurs


def ecrire_fichier(path: str, valeurs: dict) -> None:
    """Ecrit le fichier entier, dans l'ordre des dates, via un fichier
    temporaire : une coupure ne le laisse jamais a moitie ecrit."""
    temporaire = path + ".tmp"
    with open(temporaire, "w", encoding="utf-8", newline="") as f:
        ecrivain = csv.writer(f, delimiter=";")
        ecrivain.writerow(COLONNES)
        for cle in sorted(valeurs):
            irr, soleil = valeurs[cle]
            ecrivain.writerow([date.fromisoformat(cle).strftime("%d/%m/%Y"),
                               _nombre_fr(irr), _nombre_fr(soleil)])
    os.replace(temporaire, path)


def jours_a_demander(existantes: dict, debut: date,
                     aujourdhui: date | None = None) -> tuple[date, date] | None:
    """La plage a demander : du premier jour manquant a hier.

    Les JOURS_A_RAFRAICHIR derniers jours sont toujours redemandes. Hier
    est le dernier jour : celui d'aujourd'hui n'est pas fini. None si
    tout est deja la."""
    aujourdhui = aujourdhui or date.today()
    fin = aujourdhui - timedelta(days=1)
    if debut > fin:
        return None
    rafraichir = max(debut, fin - timedelta(days=JOURS_A_RAFRAICHIR - 1))
    jour = debut
    while jour < rafraichir:
        if jour.isoformat() not in existantes:
            return jour, fin
        jour += timedelta(days=1)
    return rafraichir, fin


def mettre_a_jour(releves_path: str, lat: float, lon: float, debut: date,
                  aujourdhui: date | None = None,
                  lire=_lire_json) -> tuple[int, int]:
    """Complete Ensoleillement.csv depuis Open-Meteo.

    Rend (jours ajoutes, jours mis a jour). Rien n'est ecrit en cas
    d'echec : l'exception EnsoleillementIndisponible le dit."""
    path = chemin_fichier(releves_path)
    existantes = lire_fichier(path)
    plage = jours_a_demander(existantes, debut, aujourdhui)
    if plage is None:
        return 0, 0
    nouvelles = telecharger(lat, lon, plage[0], plage[1], aujourdhui, lire)
    ajoutes = sum(1 for d in nouvelles if d not in existantes)
    modifies = sum(1 for d, v in nouvelles.items()
                   if d in existantes and existantes[d] != v)
    if ajoutes or modifies:
        ecrire_fichier(path, {**existantes, **nouvelles})
    return ajoutes, modifies


# ----------------------------------------------------------------------
# Pour les vues
# ----------------------------------------------------------------------

def en_colonnes(releves_path: str | None, index: pd.Index) -> pd.DataFrame:
    """Les colonnes « irradiation_kwh_m2 » et « soleil_h », alignees sur
    les jours des releves (NaN la ou rien n'est connu)."""
    vide = pd.DataFrame({"irradiation_kwh_m2": float("nan"),
                         "soleil_h": float("nan")}, index=index)
    if not releves_path:
        return vide
    try:
        valeurs = lire_fichier(chemin_fichier(releves_path))
    except (OSError, UnicodeDecodeError, csv.Error):
        return vide
    if not valeurs:
        return vide
    serie = pd.DataFrame.from_dict(
        valeurs, orient="index", columns=["irradiation_kwh_m2", "soleil_h"])
    serie.index = pd.to_datetime(serie.index)
    serie = serie.astype(float)
    return serie.reindex(pd.DatetimeIndex(index).normalize()).set_axis(index)


# ----------------------------------------------------------------------
# En clair : le temps qu'il a fait, et ce que les panneaux devaient produire
# ----------------------------------------------------------------------
#
# Les kWh/m2 et le rendement en % ne parlaient pas (essai du 27/11/2026,
# « les donnees sont abstraites »). On montre donc :
#   - le temps : beau soleil, nuageux ou couvert, et les heures de soleil ;
#   - la production attendue, en kWh, a cote de la production reelle.

# Un jour est compare au plus beau jour connu de la meme saison (a 15 jours
# pres, toutes annees confondues) : 2 kWh/m2 sont un grand soleil en
# decembre, un ciel couvert en juin.
DEMI_FENETRE_SAISON = 15
SEUIL_BEAU = 0.70
SEUIL_NUAGEUX = 0.25

TEMPS = {
    "soleil": ("☀️", "Beau soleil"),
    "nuageux": ("⛅", "Nuageux"),
    "couvert": ("☁️", "Couvert"),
}

# Rendement par defaut tant que l'installation n'a pas assez de beaux jours
# pour etre jugee sur pieces : la valeur courante d'une installation saine.
RENDEMENT_PAR_DEFAUT = 0.80
JOURS_MINI_PAR_MOIS = 5
JOURS_MINI_EN_TOUT = 10


def ciel_de_saison(irradiation: pd.Series) -> pd.Series:
    """Pour chaque jour, l'irradiation du plus beau jour de la meme saison
    (jour de l'annee a DEMI_FENETRE_SAISON jours pres, toutes annees)."""
    irr = irradiation.dropna()
    if irr.empty:
        return pd.Series(dtype=float, index=irradiation.index)
    jours = np.asarray(pd.DatetimeIndex(irr.index).dayofyear)
    valeurs = irr.to_numpy(dtype=float)
    plus_beau = {}
    for j in range(1, 367):
        ecart = np.abs(jours - j)
        ecart = np.minimum(ecart, 366 - ecart)   # le 31/12 touche le 01/01
        voisins = valeurs[ecart <= DEMI_FENETRE_SAISON]
        plus_beau[j] = float(voisins.max()) if len(voisins) else float("nan")
    index = pd.DatetimeIndex(irradiation.index)
    return pd.Series([plus_beau[d] for d in index.dayofyear],
                     index=irradiation.index, dtype=float)


def temps_du_jour(irr, reference) -> str | None:
    """« soleil », « nuageux » ou « couvert » ; None si inconnu."""
    try:
        irr, reference = float(irr), float(reference)
    except (TypeError, ValueError):
        return None
    if pd.isna(irr) or pd.isna(reference) or reference <= 0:
        return None
    rapport = irr / reference
    if rapport >= SEUIL_BEAU:
        return "soleil"
    if rapport >= SEUIL_NUAGEUX:
        return "nuageux"
    return "couvert"


def codes_temps(valeurs: dict) -> dict[str, str | None]:
    """{« AAAA-MM-JJ » : code du temps} pour les valeurs d'Ensoleillement.csv.

    Le temps se juge d'abord sur les HEURES de soleil, celles qu'on affiche
    a cote : « Nuageux, 8 h » en novembre se lisait comme une erreur (essai
    du 27/11/2026). A defaut d'heures, sur l'irradiation."""
    if not valeurs:
        return {}
    jours = sorted(valeurs)
    index = pd.DatetimeIndex(jours)
    irr = pd.Series([valeurs[j][0] for j in jours], index=index, dtype=float)
    heures = pd.Series([valeurs[j][1] for j in jours], index=index,
                       dtype=float)
    ref_h = ciel_de_saison(heures)
    ref_i = ciel_de_saison(irr)
    codes = {}
    for j, d in zip(jours, index, strict=True):
        code = temps_du_jour(heures[d], ref_h.get(d))
        if code is None:
            code = temps_du_jour(irr[d], ref_i.get(d))
        codes[j] = code
    return codes


def texte_temps(code: str | None, heures=None) -> str:
    """« ☀️ Beau soleil, 9 h » ; « — » si le temps est inconnu."""
    if code not in TEMPS:
        return "—"
    icone, nom = TEMPS[code]
    texte = f"{icone} {nom}"
    try:
        h = float(heures)
    except (TypeError, ValueError):
        return texte
    if pd.isna(h):
        return texte
    return f"{texte}, {round(h)}\xa0h"


def rendements_par_mois(production: pd.Series, irradiation: pd.Series,
                        temps: pd.Series, puissance_kwc: float,
                        absente: pd.Series | None = None) -> dict[int, float]:
    """Le rendement de l'installation, mois par mois, d'apres ses propres
    beaux jours (mediane). Il absorbe ce qu'aucune formule ne connait :
    inclinaison et orientation des panneaux, ombres, onduleur. Un mois sans
    assez de beaux jours prend la valeur de l'annee, puis la valeur
    courante (RENDEMENT_PAR_DEFAUT)."""
    if not puissance_kwc or puissance_kwc <= 0:
        return {m: RENDEMENT_PAR_DEFAUT for m in range(1, 13)}
    garde = (temps == "soleil") & (irradiation > 0.3) & (production > 0)
    if absente is not None:
        garde &= ~absente.astype(bool)
    taux = (production[garde] / (puissance_kwc * irradiation[garde])).dropna()
    general = (float(taux.median()) if len(taux) >= JOURS_MINI_EN_TOUT
               else RENDEMENT_PAR_DEFAUT)
    resultat = {}
    mois = pd.DatetimeIndex(taux.index).month
    for m in range(1, 13):
        du_mois = taux[mois == m]
        resultat[m] = (float(du_mois.median())
                       if len(du_mois) >= JOURS_MINI_PAR_MOIS else general)
    return resultat


def enrichir(df: pd.DataFrame, releves_path: str | None,
             puissance_kwc: float) -> pd.DataFrame:
    """Ajoute a df (une ligne par jour, deja munie de « irradiation_kwh_m2 »
    et « soleil_h ») les colonnes « temps » et « attendu_kwh »."""
    df = df.copy()
    df["temps"] = None
    df["attendu_kwh"] = float("nan")
    if df.empty or "irradiation_kwh_m2" not in df.columns:
        return df
    # La saison se juge sur TOUT le fichier d'ensoleillement (depuis la mise
    # en service), pas seulement sur les jours releves.
    valeurs = {}
    if releves_path:
        try:
            valeurs = lire_fichier(chemin_fichier(releves_path))
        except (OSError, UnicodeDecodeError, csv.Error):
            valeurs = {}
    if not valeurs:
        valeurs = {d.strftime("%Y-%m-%d"): (i, h) for d, i, h in zip(
            pd.DatetimeIndex(df.index), df["irradiation_kwh_m2"],
            df["soleil_h"] if "soleil_h" in df.columns
            else [None] * len(df), strict=True)
            if not pd.isna(i)}
    codes = codes_temps(valeurs)
    jours = pd.DatetimeIndex(df.index).normalize()
    df["temps"] = [codes.get(d.strftime("%Y-%m-%d")) for d in jours]
    absente = (df["production_absente"] if "production_absente" in df.columns
               else None)
    par_mois = rendements_par_mois(
        df["production_kwh"], df["irradiation_kwh_m2"], df["temps"],
        puissance_kwc, absente)
    taux = pd.Series(jours.month, index=df.index).map(par_mois)
    df["attendu_kwh"] = (float(puissance_kwc or 0) * df["irradiation_kwh_m2"]
                         * taux)
    if not puissance_kwc or puissance_kwc <= 0:
        df["attendu_kwh"] = float("nan")
    return df


def bilan_soleil(df: pd.DataFrame) -> dict | None:
    """Le soleil d'une periode, pour le tableau de bord (demande du
    27/11/2026 : « l'ensoleillement maxi ce mois-ci »).

    None tant que l'ensoleillement n'est pas recupere. Sinon :
      - jour_max, heures_max, irr_max, prod_max (None si non saisie) : le
        jour le plus ensoleille (le plus d'heures, puis le plus de soleil
        recu) ;
      - heures : total des heures de soleil ;
      - jours : {« soleil » : n, « nuageux » : n, « couvert » : n} ;
      - production, attendu : sur les jours qui ont l'une ET l'autre
        (None s'il n'y en a aucun)."""
    if ("irradiation_kwh_m2" not in df.columns
            or not df["irradiation_kwh_m2"].notna().any()):
        return None
    connus = df[df["irradiation_kwh_m2"].notna()]
    heures = connus["soleil_h"] if "soleil_h" in connus.columns else None
    cle = pd.DataFrame({
        "h": heures.fillna(-1) if heures is not None else -1,
        "i": connus["irradiation_kwh_m2"]}, index=connus.index)
    jour = cle.sort_values(["h", "i"], ascending=False).index[0]
    ligne = connus.loc[jour]
    absente = (connus["production_absente"].astype(bool)
               if "production_absente" in connus.columns
               else pd.Series(False, index=connus.index))
    prod_max = (None if bool(absente.loc[jour])
                else float(ligne["production_kwh"]))
    comptes = {code: 0 for code in TEMPS}
    if "temps" in connus.columns:
        for code in connus["temps"]:
            if code in comptes:
                comptes[code] += 1
    production = attendu = None
    if "attendu_kwh" in connus.columns:
        avec = connus["attendu_kwh"].notna() & ~absente
        if avec.any():
            production = float(connus.loc[avec, "production_kwh"].sum())
            attendu = float(connus.loc[avec, "attendu_kwh"].sum())
    h = ligne.get("soleil_h") if "soleil_h" in connus.columns else None
    return {
        "jour_max": pd.Timestamp(jour),
        "heures_max": None if h is None or pd.isna(h) else float(h),
        "irr_max": float(ligne["irradiation_kwh_m2"]),
        "prod_max": prod_max,
        "heures": (float(heures.sum()) if heures is not None
                   and heures.notna().any() else None),
        "jours": comptes,
        "production": production,
        "attendu": attendu,
    }


# En dessous de 70 % de l'attendu, et pour au moins 1 kWh attendu (les
# jours tres sombres sont trop incertains), la production est signalee.
SEUIL_ALERTE = 0.70


def sous_l_attendu(ligne: dict) -> bool:
    """La production du jour est-elle nettement sous l'attendu ?"""
    if bool(ligne.get("production_absente", False)):
        return False
    try:
        prod = float(ligne.get("production_kwh"))
        attendu = float(ligne.get("attendu_kwh"))
    except (TypeError, ValueError):
        return False
    if pd.isna(prod) or pd.isna(attendu) or attendu < 1.0:
        return False
    return prod < SEUIL_ALERTE * attendu


def rendement(production_kwh: float, irradiation_kwh_m2: float,
              puissance_kwc: float) -> float | None:
    """Production / (puissance crete x irradiation) : la part de ce que le
    soleil a envoye que l'installation a su transformer, compte tenu de sa
    taille. 75 a 85 % pour une installation saine ; nettement moins
    trahit un souci (ou une irradiation mesuree trop loin des panneaux).

    L'irradiation d'Open-Meteo est mesuree a plat. Des panneaux inclines
    plein sud recoivent davantage, surtout l'hiver (soleil bas) : le
    rendement peut alors depasser 100 %. On compare donc un jour a ses
    voisins, pas a une valeur absolue.

    None quand il manque de quoi le calculer."""
    try:
        p, i, k = float(production_kwh), float(irradiation_kwh_m2), float(puissance_kwc)
    except (TypeError, ValueError):
        return None
    if not (k > 0 and i > 0) or pd.isna(p) or pd.isna(i):
        return None
    return p / (k * i)
