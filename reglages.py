"""« Mes reglages » : lire et ecrire les reglages de config.yaml sans Bloc-notes.

Pourquoi ce module ?
    Le seul moyen de decrire son installation etait d'ouvrir config.yaml avec
    le Bloc-notes : un long chemin de fichier, puis un texte technique a
    modifier sans casser son alignement. De quoi decourager un debutant.
    La fenetre « Mes reglages » (fenetre_reglages.py) s'appuie sur ce module.

Deux promesses, tenues ici :
    1. Le fichier garde sa forme ET ses commentaires. On ne reecrit pas le
       fichier entier : on remplace, a leur place, les seules valeurs qui ont
       change. Les config.yaml existants restent donc valables tels quels.
    2. Rien n'est ecrit sans preuve. Le texte modifie est relu, et doit
       donner exactement la configuration attendue -- les valeurs voulues,
       et rien d'autre de change. Au moindre ecart, on n'ecrit rien. Avant
       d'ecrire, une copie datee part dans backups/.

Changer de prix suit la regle de toujours : on n'ecrase pas une periode de
prix, on en ajoute une (sinon les nouveaux prix refactureraient tout
l'historique). Si la date des nouveaux prix est posterieure au debut de la
periode en cours, celle-ci est fermee la veille et une nouvelle commence.
Meme date : on corrige la periode en cours.

Ce module ne depend pas de Qt : il se teste seul.
"""
from __future__ import annotations

import copy
import os
import re
import shutil
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml

import calculations as calc

# La section du contrat porte l'un de ces deux noms (voir normaliser_config
# dans app_desktop.py) : le nouveau d'abord, l'ancien pour les vieux fichiers.
SECTIONS_CONTRAT = ("contrat_hphc", "octopus_hphc")


class ReglagesRefuses(RuntimeError):
    """Les reglages n'ont pas ete enregistres ; le message dit pourquoi."""


# ----------------------------------------------------------------------
# Lecture : les valeurs a proposer dans la fenetre
# ----------------------------------------------------------------------

# Une date ecrite a la francaise : 01/06/2024, 1.6.2024 ou 01-06-2024.
_DATE_FRANCAISE = re.compile(r"^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})\s*$")


def date_francaise_en_iso(texte: str) -> str | None:
    """« 01/06/2024 » -> « 2024-06-01 » (le 1er juin, jour d'abord).

    None si le texte n'a pas cette forme (une date ISO, un nom...). Une date
    impossible (31/02/2024) leve ValueError en francais. Avant (audit du
    08/10/2026), pandas lisait « 01/06/2024 » au format americain : le 6
    janvier, sans un mot."""
    m = _DATE_FRANCAISE.match(str(texte))
    if not m:
        return None
    jour, mois, annee = (int(x) for x in m.groups())
    try:
        return date(annee, mois, jour).isoformat()
    except ValueError:
        raise ValueError(
            f"date impossible : « {str(texte).strip()} ». Écrivez-la "
            "JJ/MM/AAAA (01/06/2024) ou AAAA-MM-JJ (2024-06-01).") from None


def _date(valeur) -> date:
    """Une date de config.yaml ('2025-04-15', '15/04/2025' ou date YAML) en
    objet date."""
    if isinstance(valeur, datetime):
        return valeur.date()
    if isinstance(valeur, date):
        return valeur
    return date.fromisoformat(date_francaise_en_iso(valeur) or str(valeur))


def date_de_config(valeur) -> date | None:
    """Une date de config.yaml, None si elle n'est pas ecrite."""
    return None if valeur in (None, "") else _date(valeur)


def _section_contrat(cfg: dict) -> str | None:
    """Nom de la section du contrat presente dans ce fichier."""
    tarifs = cfg.get("tarifs_reseau") or {}
    for nom in SECTIONS_CONTRAT:
        if isinstance(tarifs.get(nom), dict):
            return nom
    return None


def _contrat(cfg: dict) -> dict:
    section = _section_contrat(cfg)
    return cfg["tarifs_reseau"][section] if section else {}


def _part_hc_estimee(contrat: dict) -> float:
    """La part HC estimee d'apres les plages du fichier (0 si illisibles).

    C'est ce que les calculs appliquent quand le fichier n'ecrit pas de part
    (app_desktop.build_dataset) : la fenetre doit montrer la meme. Depuis
    le 28/09/2026 ; avant, un nombre fixe (20 %, puis 0)."""
    try:
        return calc.estimer_part_hc_autoconso(calc.parse_plages_hc(
            [str(p) for p in contrat.get("plages_hc") or []]))
    except (ValueError, TypeError):
        return 0.0


def _part_hc(contrat: dict) -> float:
    """Part des kWh autoconsommes qu'on aurait payes en heures creuses.

    Un 0 ecrit dans le fichier est une vraie valeur (heures creuses toutes la
    nuit) : on teste l'absence, pas la « faussete », d'ou le `is None`.
    Absente : l'estimation d'apres les plages."""
    valeur = contrat.get("part_hc_autoconso")
    return _part_hc_estimee(contrat) if valeur is None else float(valeur)


# Ce que l'installation avait deja rapporte avant le premier releve (ventes,
# primes, economies) : Enedis ne rend que 36 mois, et des panneaux plus
# anciens paraissaient loin d'etre rembourses (audit du 11/11/2026, N2).
# Ligne facultative de la section installation, ecrite seulement si on la
# remplit : un ancien config.yaml reste lu tel quel.
CLE_GAINS_AVANT = "gains_avant_releves_eur"


def _gains_avant_change(inst: dict, v: dict) -> bool:
    """Faut-il ecrire la ligne ? Jamais pour poser 0 la ou elle manque."""
    if "gains_avant_releves_eur" not in v:
        return False
    nouveau = float(v["gains_avant_releves_eur"] or 0)
    if CLE_GAINS_AVANT not in inst:
        return nouveau != 0
    return float(inst.get(CLE_GAINS_AVANT) or 0) != nouveau


def lire_reglages(cfg: dict) -> dict:
    """Les reglages modifiables, tels qu'ils sont aujourd'hui.

    Pour les prix du fournisseur : ceux de la derniere periode, la seule
    qu'on modifie depuis la fenetre.
    """
    inst = cfg.get("installation") or {}
    oa = cfg.get("oa") or {}
    prime = oa.get("prime_autoconsommation") or {}
    contrat = _contrat(cfg)
    periodes = contrat.get("periodes") or []
    derniere = periodes[-1] if periodes else {}
    aujourdhui = date.today()
    return {
        "puissance_kwc": float(inst.get("puissance_kwc") or 0),
        "cout_total_eur": float(inst.get("cout_total_eur") or 0),
        # Facultatif : absent d'un ancien fichier, il vaut 0 (audit du
        # 11/11/2026, N2).
        "gains_avant_releves_eur": float(inst.get(CLE_GAINS_AVANT) or 0),
        "date_mise_en_service": _date(
            inst.get("date_mise_en_service") or aujourdhui),
        "date_debut_contrat_oa": _date(
            inst.get("date_debut_contrat_oa") or aujourdhui),
        "prix_oa": float(oa.get("prix_kwh_eur") or 0),
        "prime_par_kwc": float(prime.get("montant_par_kwc") or 0),
        "prime_duree": int(prime.get("duree_annees") or 1),
        "type_vente": _type_vente(oa),
        "acheteur": _acheteur(oa),
        "nom": str(contrat.get("nom") or ""),
        "offre": str(contrat.get("offre") or ""),
        "abonnement": float(derniere.get("abonnement") or 0),
        "prix_hp": float(derniere.get("prix_hp") or 0),
        "prix_hc": float(derniere.get("prix_hc") or 0),
        "prix_depuis": _date(derniere.get("debut") or aujourdhui),
        "plages_hc": [str(p) for p in (contrat.get("plages_hc") or [])],
        "part_hc_autoconso": _part_hc(contrat),
        # Montree a cote de la case, meme quand une part est ecrite ; et
        # « declaree » dit si la case vient du fichier ou de l'estimation.
        "part_hc_estimee": _part_hc_estimee(contrat),
        "part_hc_declaree": contrat.get("part_hc_autoconso") is not None,
        # Lieu de l'installation, pour l'ensoleillement (ensoleillement.py).
        # Facultatif : sans lui, seul le bouton d'ensoleillement manque.
        "commune": str(inst.get("commune") or ""),
        "latitude": _coordonnee(inst.get("latitude")),
        "longitude": _coordonnee(inst.get("longitude")),
    }


def _coordonnee(valeur) -> float | None:
    """Latitude ou longitude du fichier, None si absente ou illisible."""
    try:
        return None if valeur in (None, "") else float(valeur)
    except (TypeError, ValueError):
        return None


# Les trois cles du lieu, dans l'ordre ou elles s'ecrivent sous
# « installation ». Absentes des anciens fichiers : ajoutees au besoin.
CLES_LIEU = ("commune", "latitude", "longitude")


def _lieu_change(inst: dict, v: dict, cle: str) -> bool:
    if cle not in v:
        return False
    if cle == "commune":
        return str(inst.get("commune") or "") != (v["commune"] or "")
    return _coordonnee(inst.get(cle)) != v[cle]


def _valeur_lieu(v: dict, cle: str):
    if cle == "commune":
        return v["commune"] or ""
    return None if v[cle] is None else round(float(v[cle]), 4)


def _texte_lieu(v: dict, cle: str) -> str:
    valeur = _valeur_lieu(v, cle)
    if cle == "commune":
        return _chaine(valeur)
    return "null" if valeur is None else repr(valeur)


# ----------------------------------------------------------------------
# Ecriture des valeurs, en YAML
# ----------------------------------------------------------------------

def _chaine(texte) -> str:
    """Une chaine YAML entre guillemets doubles."""
    return '"' + str(texte).replace("\\", "\\\\").replace('"', '\\"') + '"'


def _nombre(x) -> str:
    """Un nombre YAML qui se relit a l'identique : 4.5, 11500.0, 0.225."""
    return repr(float(x))


def _nombre_kwh(x) -> str:
    """Un total en kWh : 1250 reste 1250, 500.25 garde ses decimales.

    _nombre() rendrait « 1250.0 » -- juste, mais il salirait un fichier ou
    l'utilisateur a tout ecrit en entiers.
    """
    valeur = float(x)
    return str(int(valeur)) if valeur == int(valeur) else repr(valeur)


def _texte_date(d) -> str:
    return _chaine(_date(d).isoformat())


# ----------------------------------------------------------------------
# Reperage dans le texte : on suit l'indentation, comme YAML
# ----------------------------------------------------------------------

def _indent(ligne: str) -> int:
    return len(ligne) - len(ligne.lstrip(" "))


def _utile(ligne: str) -> bool:
    """Ni vide, ni commentaire."""
    s = ligne.strip()
    return bool(s) and not s.startswith("#")


def _fin_bloc(lignes: list[str], i: int) -> int:
    """Indice (exclu) de la fin du bloc de la cle ecrite a la ligne i."""
    ind = _indent(lignes[i])
    j = i + 1
    while j < len(lignes):
        if _utile(lignes[j]) and _indent(lignes[j]) <= ind:
            break
        j += 1
    return j


def _cle(lignes: list[str], chemin: list[str], debut: int = 0,
         fin: int | None = None) -> int | None:
    """Ligne ou s'ecrit la cle 'a.b.c' (chemin ['a', 'b', 'c']), ou None.

    Seules les cles du niveau courant comptent : celles d'un bloc plus
    indente, ou la suite d'une accolade sur la ligne d'apres, sont ignorees.
    """
    fin = len(lignes) if fin is None else fin
    motif = re.compile(rf"^\s*{re.escape(chemin[0])}:(\s|$)")
    niveau = None
    for k in range(debut, fin):
        if not _utile(lignes[k]):
            continue
        ind = _indent(lignes[k])
        if niveau is None:
            niveau = ind
        if ind != niveau or not motif.match(lignes[k]):
            continue
        if len(chemin) == 1:
            return k
        return _cle(lignes, chemin[1:], k + 1, _fin_bloc(lignes, k))
    return None


# « cle: valeur   # commentaire » : le commentaire est garde tel quel.
_SCALAIRE = re.compile(r"^(\s*[\w.-]+:[ \t]*)(.*?)([ \t]+#.*)?$")


def _remplacer_valeur(lignes: list[str], k: int, valeur: str) -> None:
    m = _SCALAIRE.match(lignes[k])
    lignes[k] = f"{m.group(1)}{valeur}{m.group(3) or ''}"


def _poser(lignes: list[str], chemin: list[str], valeur: str) -> None:
    k = _cle(lignes, chemin)
    if k is None:
        raise ReglagesRefuses(
            f"Réglage introuvable dans config.yaml : {'.'.join(chemin)}. "
            "Ajoutez-le avec le Bloc-notes (le modèle livré montre où).")
    _remplacer_valeur(lignes, k, valeur)


def _poser_ou_ajouter(lignes: list[str], chemin_section: list[str],
                      cle: str, valeur: str) -> None:
    """Remplace la cle, ou l'ajoute en tete de sa section si elle manque."""
    k = _cle(lignes, chemin_section + [cle])
    if k is not None:
        _remplacer_valeur(lignes, k, valeur)
        return
    ks = _cle(lignes, chemin_section)
    fin = _fin_bloc(lignes, ks)
    enfants = [j for j in range(ks + 1, fin) if _utile(lignes[j])]
    ind = _indent(lignes[enfants[0]]) if enfants else _indent(lignes[ks]) + 2
    lignes.insert(ks + 1, f"{' ' * ind}{cle}: {valeur}")


def _remplacer_liste(lignes: list[str], k: int, elements: list[str]) -> None:
    """Remplace les elements d'une liste ; ses commentaires restent."""
    m = _SCALAIRE.match(lignes[k])
    if m.group(2).strip():
        # Forme en ligne : plages_hc: ["22:00-06:00"]
        liste = ", ".join(_chaine(e) for e in elements)
        lignes[k] = f"{m.group(1)}[{liste}]{m.group(3) or ''}"
        return
    fin = _fin_bloc(lignes, k)
    items = [j for j in range(k + 1, fin) if lignes[j].lstrip().startswith("- ")]
    if items:
        ind, position = _indent(lignes[items[0]]), items[0]
    else:
        ind, position = _indent(lignes[k]) + 2, fin
    for j in reversed(items):
        del lignes[j]
    for n, e in enumerate(elements):
        lignes.insert(position + n, f"{' ' * ind}- {_chaine(e)}")


def _texte_periode(ind: int, p: dict) -> list[str]:
    """Une periode de prix, sur deux lignes, comme dans le modele livre."""
    fin = "null" if p.get("fin") in (None, "") else _texte_date(p["fin"])
    return [
        f"{' ' * ind}- {{ debut: {_texte_date(p['debut'])}, fin: {fin},",
        f"{' ' * (ind + 4)}abonnement: {_nombre(p['abonnement'])}, "
        f"prix_hp: {_nombre(p['prix_hp'])}, prix_hc: {_nombre(p['prix_hc'])} }}",
    ]


# ----------------------------------------------------------------------
# Ce qui change : une seule fonction, appliquee au dict ET au texte
# ----------------------------------------------------------------------

# La periode de prix d'exemple du modele livre (config.yaml du depot) : la
# meme depuis la premiere publication (15/09/2026). Ses prix sont inventes.
# test_la_reference_du_modele_suit_le_config_livre la garde d'accord.
PERIODE_DU_MODELE = {"debut": "2024-01-01", "abonnement": 20.0,
                     "prix_hp": 0.22, "prix_hc": 0.16}


def est_la_periode_du_modele(p: dict) -> bool:
    """Cette periode est-elle celle, inventee, du modele livre ?

    Jour de debut et trois prix identiques : un utilisateur qui aurait
    vraiment ces prix a cette date n'y perd rien (ses prix restent les
    memes), et c'est le seul moyen sur de reconnaitre le modele."""
    try:
        return (_date(p["debut"]).isoformat() == PERIODE_DU_MODELE["debut"]
                and p.get("fin") in (None, "")
                and all(float(p.get(c) or 0) == PERIODE_DU_MODELE[c]
                        for c in ("abonnement", "prix_hp", "prix_hc")))
    except (KeyError, TypeError, ValueError):
        return False


# L'installation d'exemple du modele livre : puissance, cout et mise en
# service inventes. test_la_reference_de_l_installation_suit_le_config_livre
# la garde d'accord avec config.yaml.
INSTALLATION_DU_MODELE = {"puissance_kwc": 3.0, "cout_total_eur": 9000.0,
                          "date_mise_en_service": "2024-01-01"}


def est_l_installation_du_modele(installation: dict) -> bool:
    """Puissance, cout ET date de mise en service sont-ils encore ceux,
    inventes, du modele livre ? Les trois a la fois : une vraie installation
    de 3 kWc ne les reunit pas par hasard."""
    try:
        return (
            float(installation["puissance_kwc"])
            == INSTALLATION_DU_MODELE["puissance_kwc"]
            and float(installation["cout_total_eur"])
            == INSTALLATION_DU_MODELE["cout_total_eur"]
            and _date(installation["date_mise_en_service"]).isoformat()
            == INSTALLATION_DU_MODELE["date_mise_en_service"])
    except (KeyError, TypeError, ValueError):
        return False


def restes_du_modele(cfg: dict) -> list[str]:
    """Ce qui, dans les reglages, est encore l'exemple livre : de quoi le
    rappeler tant que les euros affiches ne sont pas ceux de l'utilisateur
    (audit du 11-11-2026 : passe le premier releve, plus rien ne le disait).
    Liste vide quand tout a ete rempli, ou quand la configuration est trop
    incomplete pour le dire."""
    if not isinstance(cfg, dict):
        return []
    restes = []
    installation = cfg.get("installation")
    if isinstance(installation, dict) and est_l_installation_du_modele(
            installation):
        restes.append("la puissance et le coût de l'installation")
    try:
        periodes = _contrat(cfg).get("periodes") or []
    except (KeyError, TypeError, AttributeError):
        periodes = []
    if (len(periodes) == 1 and isinstance(periodes[0], dict)
            and est_la_periode_du_modele(periodes[0])):
        restes.append("les prix de votre fournisseur d'électricité")
    return restes


def _periodes_apres(periodes: list[dict], v: dict) -> list[dict] | None:
    """Nouvelle liste de periodes, ou None si les prix n'ont pas change."""
    if not periodes:
        raise ReglagesRefuses(
            "config.yaml ne contient aucune période de prix : complétez-le "
            "avec le Bloc-notes.")
    derniere = periodes[-1]
    prix = {"abonnement": float(v["abonnement"]),
            "prix_hp": float(v["prix_hp"]),
            "prix_hc": float(v["prix_hc"])}
    if all(float(derniere.get(c) or 0) == prix[c] for c in prix):
        return None
    debut = _date(derniere["debut"])
    if any(_date(p["debut"]) > debut for p in periodes):
        raise ReglagesRefuses(
            "Les périodes de prix de config.yaml ne sont pas rangées dans "
            "l'ordre des dates : modifiez-les avec le Bloc-notes.")
    depuis = _date(v["prix_depuis"])
    if len(periodes) == 1 and est_la_periode_du_modele(derniere):
        # Les prix d'exemple n'ont jamais ete les siens : les fermer la veille
        # les laissait sur tous les mois d'avant (reste du 26/09/2026). Les
        # vrais prix les remplacent ; avant leur date, c'est la periode la
        # plus proche -- la sienne -- qui sert.
        return [{"debut": depuis.isoformat(), "fin": None, **prix}]
    if depuis < debut and len(periodes) == 1:
        # Une seule periode (souvent celle du modele livre) : aucun historique
        # a proteger. Un contrat souscrit avant elle la fait simplement
        # commencer plus tot -- il fallait sinon passer par le Bloc-notes.
        return [{**derniere, "debut": depuis.isoformat(),
                 "fin": _fin_texte(derniere), **prix}]
    if depuis < debut:
        raise ReglagesRefuses(
            f"Les nouveaux prix ne peuvent pas commencer avant la période en "
            f"cours (le {debut:%d/%m/%Y}). Pour corriger une ancienne "
            "période, passez par le Bloc-notes.")
    avant = periodes[:-1]
    if depuis == debut:
        # Meme date : on corrige la periode en cours.
        return avant + [{**derniere, "debut": debut.isoformat(),
                         "fin": _fin_texte(derniere), **prix}]
    # Nouvelle periode : l'ancienne se ferme la veille (sauf si elle etait
    # deja close plus tot), et ses prix restent ceux des mois passes.
    fin_ancienne = derniere.get("fin")
    if fin_ancienne in (None, "") or _date(fin_ancienne) >= depuis:
        fin_ancienne = depuis - timedelta(days=1)
    fermee = {**derniere, "debut": debut.isoformat(),
              "fin": _date(fin_ancienne).isoformat()}
    neuve = {"debut": depuis.isoformat(), "fin": None, **prix}
    return avant + [fermee, neuve]


def _fin_texte(p: dict):
    fin = p.get("fin")
    return None if fin in (None, "") else _date(fin).isoformat()


def reglages_attendus(cfg: dict, v: dict) -> dict:
    """La configuration telle qu'elle doit etre apres enregistrement."""
    c = copy.deepcopy(cfg)
    inst = c.setdefault("installation", {})
    oa = c.setdefault("oa", {})
    prime = oa.setdefault("prime_autoconsommation", {})
    ignores = _champs_ignores(oa, v)
    for cle_v, (bloc, cle) in _CHAMPS_SIMPLES.items():
        if cle_v in ignores:
            continue
        cible = {"installation": inst, "oa": oa, "prime": prime}[bloc]
        if _change(cible.get(cle), v[cle_v], cle_v):
            cible[cle] = _valeur_attendue(v[cle_v], cle_v)
    if _gains_avant_change(inst, v):
        inst[CLE_GAINS_AVANT] = float(v["gains_avant_releves_eur"])
    for cle in CLES_LIEU:
        if _lieu_change(inst, v, cle):
            inst[cle] = _valeur_lieu(v, cle)
    if "type_vente" in v and _type_vente(oa) != v["type_vente"]:
        oa["type"] = v["type_vente"]
    if "acheteur" in v and _acheteur(oa) != v["acheteur"]:
        oa["acheteur"] = v["acheteur"]
    section = _section_contrat(c)
    contrat = c["tarifs_reseau"][section]
    for cle in ("nom", "offre"):
        if str(contrat.get(cle) or "") != v[cle]:
            contrat[cle] = v[cle]
    if [str(p) for p in contrat.get("plages_hc") or []] != list(v["plages_hc"]):
        contrat["plages_hc"] = list(v["plages_hc"])
    if (v["part_hc_autoconso"] is not None
            and _part_hc(contrat) != float(v["part_hc_autoconso"])):
        contrat["part_hc_autoconso"] = float(v["part_hc_autoconso"])
    nouvelles = _periodes_apres(contrat.get("periodes") or [], v)
    if nouvelles is not None:
        contrat["periodes"] = nouvelles
    return c


def _type_vente(oa: dict) -> str:
    """oa.type : « surplus » s'il n'est pas dit (les anciens fichiers)."""
    return str(oa.get("type") or "surplus")


def _acheteur(oa: dict) -> str:
    """oa.acheteur : « EDF OA » s'il n'est pas dit."""
    return str(oa.get("acheteur") or ACHETEUR_PAR_DEFAUT)


ACHETEUR_PAR_DEFAUT = "EDF OA"


def _champs_ignores(oa: dict, v: dict) -> set[str]:
    """Les champs grises dans la fenetre, donc laisses tels quels dans le
    fichier : tout le contrat sans vente, la prime en vente totale (elle ne
    va qu'a la vente du surplus)."""
    vente = v.get("type_vente", _type_vente(oa))
    if vente == "aucune":
        return {"date_debut_contrat_oa", "prix_oa", "prime_par_kwc", "prime_duree"}
    if vente == "totale":
        return {"prime_par_kwc", "prime_duree"}
    return set()


# (cle dans la fenetre) -> (bloc, cle dans config.yaml)
_CHAMPS_SIMPLES = {
    "puissance_kwc": ("installation", "puissance_kwc"),
    "cout_total_eur": ("installation", "cout_total_eur"),
    "date_mise_en_service": ("installation", "date_mise_en_service"),
    "date_debut_contrat_oa": ("installation", "date_debut_contrat_oa"),
    "prix_oa": ("oa", "prix_kwh_eur"),
    "prime_par_kwc": ("prime", "montant_par_kwc"),
    "prime_duree": ("prime", "duree_annees"),
}
_CHEMINS = {
    "installation": ["installation"],
    "oa": ["oa"],
    "prime": ["oa", "prime_autoconsommation"],
}
_DATES = ("date_mise_en_service", "date_debut_contrat_oa")


def _change(ancienne, nouvelle, cle_v: str) -> bool:
    if ancienne is None:
        return True
    try:
        if cle_v in _DATES:
            return _date(ancienne) != _date(nouvelle)
        return float(ancienne) != float(nouvelle)
    except (TypeError, ValueError):
        return True


def _valeur_attendue(valeur, cle_v: str):
    if cle_v in _DATES:
        return _date(valeur).isoformat()
    if cle_v == "prime_duree":
        return int(valeur)
    return float(valeur)


def _valeur_texte(valeur, cle_v: str) -> str:
    if cle_v in _DATES:
        return _texte_date(valeur)
    if cle_v == "prime_duree":
        return str(int(valeur))
    return _nombre(valeur)


def appliquer_reglages(texte: str, cfg: dict, v: dict) -> str:
    """Le texte de config.yaml, avec les seules valeurs changees remplacees."""
    nl = "\r\n" if "\r\n" in texte else "\n"
    fin_de_ligne = texte.endswith(("\n", "\r"))
    lignes = texte.splitlines()

    inst = cfg.get("installation") or {}
    oa = cfg.get("oa") or {}
    prime = oa.get("prime_autoconsommation") or {}
    blocs = {"installation": inst, "oa": oa, "prime": prime}
    ignores = _champs_ignores(oa, v)
    for cle_v, (bloc, cle) in _CHAMPS_SIMPLES.items():
        if cle_v in ignores:
            continue
        if _change(blocs[bloc].get(cle), v[cle_v], cle_v):
            _poser(lignes, _CHEMINS[bloc] + [cle], _valeur_texte(v[cle_v], cle_v))
    # Gains d'avant les releves : ligne ajoutee a la section installation
    # la premiere fois qu'on la remplit.
    if _gains_avant_change(inst, v):
        _poser_ou_ajouter(lignes, ["installation"], CLE_GAINS_AVANT,
                          _nombre(float(v["gains_avant_releves_eur"])))
    # Lieu : ajoute en tete de la section installation s'il n'y etait pas
    # (a l'envers, pour que « commune » finisse en premier).
    for cle in reversed(CLES_LIEU):
        if _lieu_change(inst, v, cle):
            _poser_ou_ajouter(lignes, ["installation"], cle, _texte_lieu(v, cle))
    # Type de vente et acheteur : ecrits seulement s'ils changent, ajoutes en
    # tete de la section oa s'ils n'y etaient pas.
    if "type_vente" in v and _type_vente(oa) != v["type_vente"]:
        _poser_ou_ajouter(lignes, ["oa"], "type", _chaine(v["type_vente"]))
    if "acheteur" in v and _acheteur(oa) != v["acheteur"]:
        _poser_ou_ajouter(lignes, ["oa"], "acheteur", _chaine(v["acheteur"]))

    section = _section_contrat(cfg)
    if section is None:
        raise ReglagesRefuses(
            "config.yaml ne contient pas la section du contrat "
            "(tarifs_reseau > contrat_hphc) : partez du modèle livré.")
    chemin_contrat = ["tarifs_reseau", section]
    contrat = cfg["tarifs_reseau"][section]
    for cle in ("nom", "offre"):
        if str(contrat.get(cle) or "") != v[cle]:
            _poser_ou_ajouter(lignes, chemin_contrat, cle, _chaine(v[cle]))

    if [str(p) for p in contrat.get("plages_hc") or []] != list(v["plages_hc"]):
        k = _cle(lignes, chemin_contrat + ["plages_hc"])
        if k is None:
            raise ReglagesRefuses("Réglage introuvable : plages_hc.")
        _remplacer_liste(lignes, k, list(v["plages_hc"]))

    if (v["part_hc_autoconso"] is not None
            and _part_hc(contrat) != float(v["part_hc_autoconso"])):
        _poser_ou_ajouter(lignes, chemin_contrat, "part_hc_autoconso",
                          _nombre(v["part_hc_autoconso"]))

    nouvelles = _periodes_apres(contrat.get("periodes") or [], v)
    if nouvelles is not None:
        _reecrire_periodes(lignes, chemin_contrat, contrat["periodes"], nouvelles)

    return nl.join(lignes) + (nl if fin_de_ligne else "")


def _reecrire_periodes(lignes: list[str], chemin_contrat: list[str],
                       anciennes: list[dict], nouvelles: list[dict]) -> None:
    """Reecrit la derniere periode du fichier, et ajoute la nouvelle."""
    kp = _cle(lignes, chemin_contrat + ["periodes"])
    if kp is None:
        raise ReglagesRefuses("Réglage introuvable : periodes.")
    fin = _fin_bloc(lignes, kp)
    items = [j for j in range(kp + 1, fin) if lignes[j].lstrip().startswith("- ")]
    if len(items) != len(anciennes) or "{" not in lignes[items[-1]]:
        raise ReglagesRefuses(
            "Les périodes de prix de config.yaml ont une forme inattendue : "
            "modifiez-les avec le Bloc-notes.")
    s = e = items[-1]
    while "}" not in lignes[e]:
        e += 1
        if e >= fin:
            raise ReglagesRefuses("Période de prix mal fermée dans config.yaml.")
    ind = _indent(lignes[s])
    derniere, modifiees = anciennes[-1], nouvelles[len(anciennes) - 1:]
    # La periode qu'on ferme garde son ecriture d'origine (0.1600 reste
    # 0.1600) : seule sa date de fin change. On ne la reecrit entierement que
    # si ce remplacement n'est pas possible.
    if len(modifiees) == 2 and all(
            modifiees[0].get(c) == derniere.get(c)
            for c in ("abonnement", "prix_hp", "prix_hc")):
        ancien = lignes[s:e + 1]
        if _fin_texte(derniere) == modifiees[0]["fin"]:
            fermee = ancien
        else:
            fermee = _poser_fin(ancien, modifiees[0]["fin"])
        if fermee is not None:
            lignes[s:e + 1] = fermee + _texte_periode(ind, modifiees[1])
            return
    remplacement = []
    for p in modifiees:
        remplacement += _texte_periode(ind, p)
    lignes[s:e + 1] = remplacement


_FIN_OUVERTE = re.compile(r"(\bfin:\s*)(null|~)?(?=\s*[,}])")


def _poser_fin(lignes_periode: list[str], fin: str) -> list[str] | None:
    """Les lignes d'une periode avec « fin: null » remplace par la date, ou
    None si ce « fin » ouvert n'y est pas ecrit tel quel."""
    for n, ligne in enumerate(lignes_periode):
        nouvelle, compte = _FIN_OUVERTE.subn(
            lambda m: m.group(1) + _texte_date(fin), ligne, count=1)
        if compte:
            return lignes_periode[:n] + [nouvelle] + lignes_periode[n + 1:]
    return None


# ----------------------------------------------------------------------
# La prime a l'autoconsommation, dite en euros
# ----------------------------------------------------------------------
#
# Le champ attend un montant PAR kWc. Un utilisateur y a saisi le total de sa
# prime (1440 EUR) : son installation s'est retrouvee amortie au bout d'un an,
# sans qu'aucun message ne l'avertisse (18/09/2026). Il a fini par trouver la
# bonne valeur par tatonnement, en croyant que c'etait un montant mensuel.
# D'ou cette phrase, affichee sous les cases et recalculee a chaque frappe.

def _euros(x: float) -> str:
    """1440 -> « 1 440 », 456.5 -> « 456,50 » (milliers comme fmt_eur)."""
    entier = abs(x - round(x)) < 0.005
    texte = f"{x:,.0f}" if entier else f"{x:,.2f}"
    return texte.replace(",", "\xa0").replace(".", ",")


def _kwc(x: float) -> str:
    """6.0 -> « 6 », 3.5 -> « 3,5 » : on ne montre pas de zero inutile."""
    return f"{x:g}".replace(".", ",")


def prime_totale(par_kwc: float, kwc: float) -> float:
    """Le total en euros, a partir du montant par kWc."""
    return float(par_kwc) * float(kwc)


def prime_par_kwc_depuis_total(total: float, kwc: float) -> float:
    """L'inverse. Sans puissance saisie, la conversion n'a pas de sens : on
    rend zero plutot que de diviser par zero."""
    if float(kwc) <= 0:
        return 0.0
    return float(total) / float(kwc)


def phrase_prime(par_kwc: float, kwc: float, duree: int,
                 saisie: str = "kwc") -> str:
    """Ce que la prime represente vraiment, dans l'unite que l'utilisateur
    n'a pas sous les yeux : le total quand il saisit par kWc, le montant par
    kWc quand il saisit son total."""
    total = prime_totale(par_kwc, kwc)
    if total <= 0:
        return "Pas de prime."

    if saisie == "total":
        debut = (f"{_euros(total)}\xa0€ au total pour {_kwc(kwc)}\xa0kWc, "
                 f"soit {_euros(par_kwc)}\xa0€/kWc")
        if duree <= 1:
            return debut + ", versés en une seule fois."
        return (f"{debut}, étalés sur {duree} ans "
                f"({_euros(total / duree)}\xa0€ par an).")

    debut = (f"{_euros(par_kwc)}\xa0€/kWc × {_kwc(kwc)}\xa0kWc = "
             f"{_euros(total)}\xa0€ au total")
    if duree <= 1:
        return debut + ", versés en une seule fois."
    return (f"{debut}, soit {_euros(total / duree)}\xa0€ par an pendant "
            f"{duree} ans.")


# ----------------------------------------------------------------------
# Controle des valeurs saisies
# ----------------------------------------------------------------------

def controler(v: dict) -> None:
    """Refuse ce qui ne peut pas etre juste, avec un message clair."""
    if float(v["puissance_kwc"]) <= 0:
        raise ReglagesRefuses("La puissance de l'installation doit être "
                              "supérieure à zéro.")
    if not v["plages_hc"]:
        raise ReglagesRefuses(
            "Indiquez au moins une plage d'heures creuses. En option Base "
            "(prix unique), gardez celle du modèle et mettez le même prix en "
            "heures pleines et en heures creuses.")
    try:
        plages = calc.parse_plages_hc(list(v["plages_hc"]))
    except Exception as exc:
        raise ReglagesRefuses(
            "Heures creuses : écrivez chaque plage sous la forme "
            "22:00-06:00, et séparez-les par un point-virgule.") from exc
    # Deux plages qui se chevauchent compteraient deux fois leurs heures
    # communes dans les estimations (audit du 04-11-2026, D6).
    if calc.plages_se_chevauchent(plages):
        raise ReglagesRefuses(
            "Heures creuses : deux plages se chevauchent. Chaque heure ne "
            "doit apparaître que dans une seule plage ; par exemple "
            "22:00-06:00 et 00:00-08:00 s'écrivent 22:00-08:00.")
    if (v["part_hc_autoconso"] is not None
            and not 0 <= float(v["part_hc_autoconso"]) <= 1):
        raise ReglagesRefuses(
            "La part de votre autoconsommation en heures creuses doit être "
            "comprise entre 0 et 100\xa0%.")


# ----------------------------------------------------------------------
# Recalages sur factures (config-local.yaml)
# ----------------------------------------------------------------------
#
# Ces quatre sections REECRIVENT les releves journaliers pour retomber sur le
# total d'une facture. Elles vivent dans config-local.yaml, qui n'est jamais
# livre avec le programme : les factures d'un foyer fausseraient les chiffres
# d'un autre, en silence. Un utilisateur a demande le 18/09/2026 de pouvoir
# les saisir sans ouvrir le Bloc-notes -- d'ou ce qui suit.
#
# Meme prudence que pour config.yaml : on remplace les seules lignes
# concernees, on relit le resultat avant d'ecrire, on garde une copie datee.

# cle YAML -> (libelle, champ chiffre). Le champ vaut None quand la section
# ne porte pas de total : les jours douteux n'ont qu'un motif.
SORTES_RECALAGE = {
    "conso_reseau_douteuse": ("Jours douteux", None),
    "conso_reseau_recalee": ("Consommation recalée sur facture", "total_kwh"),
    "conso_reseau_facturee": ("Consommation connue par la facture", "total_kwh"),
    "injection_facturee": ("Injection payée par {acheteur}", "total_kwh"),
}


# Copies « avant-reglages » gardees par sorte, les plus recentes : autant
# que les copies quotidiennes de config-local.yaml (app_desktop).
COPIES_AVANT_REGLAGES = 30


def _copie_avant_reglages(chemin: Path, dossier, prefixe: str) -> None:
    """Copie datee de `chemin` avant de le reecrire, puis menage : seules
    les COPIES_AVANT_REGLAGES plus recentes de ce prefixe restent. Il s'en
    ajoutait une a chaque enregistrement, sans limite."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    shutil.copy2(chemin, dossier / f"{prefixe}{datetime.now():%Y%m%d-%H%M%S}.yaml")
    copies = sorted(dossier.glob(f"{prefixe}*.yaml"),
                    key=lambda f: f.stat().st_mtime, reverse=True)
    for vieille in copies[COPIES_AVANT_REGLAGES:]:
        vieille.unlink(missing_ok=True)


def libelle_recalage(cle: str, acheteur: str | None = None) -> str:
    """Le libelle affiche d'une sorte de recalage. « Injection payee par »
    nomme l'acheteur declare : il disait « EDF OA » a tout le monde."""
    return SORTES_RECALAGE[cle][0].format(acheteur=acheteur or "EDF OA")


def recalages_vides() -> dict:
    """Le dictionnaire des quatre sortes, toutes vides."""
    return {cle: [] for cle in SORTES_RECALAGE}


def lire_recalages(cfg: dict) -> dict:
    """Les recalages de config-local.yaml, dates normalisees en date()."""
    sources = (cfg or {}).get("sources") or {}
    lus = recalages_vides()
    for cle, (_libelle, champ) in SORTES_RECALAGE.items():
        for p in sources.get(cle) or []:
            periode = {"debut": _date(p["debut"]), "fin": _date(p["fin"])}
            if champ:
                periode[champ] = float(p.get(champ) or 0)
                periode["source"] = str(p.get("source") or "")
            else:
                periode["motif"] = str(p.get("motif") or "")
            lus[cle].append(periode)
    return lus


def _texte_recalage(ind: int, cle: str, p: dict) -> list:
    """Une periode de recalage, a la forme du modele livre."""
    debut, fin = _texte_date(p["debut"]), _texte_date(p["fin"])
    champ = SORTES_RECALAGE[cle][1]
    if champ is None:
        return [f"{' ' * ind}- {{ debut: {debut}, fin: {fin}, "
                f"motif: {_chaine(p.get('motif', ''))} }}"]
    return [
        f"{' ' * ind}- {{ debut: {debut}, fin: {fin}, "
        f"{champ}: {_nombre_kwh(p[champ])},",
        f"{' ' * (ind + 4)}source: {_chaine(p.get('source', ''))} }}",
    ]


def _remplacer_periodes(lignes: list, k: int, textes: list) -> None:
    """Remplace les elements d'une liste ecrite sur plusieurs lignes.

    Les commentaires du bloc restent ou ils sont ; seules les lignes de
    donnees sont refaites. Une liste videe s'ecrit « cle: [] ».
    """
    fin = _fin_bloc(lignes, k)
    utiles = [j for j in range(k + 1, fin) if _utile(lignes[j])]
    position = utiles[0] if utiles else fin
    for j in reversed(utiles):
        del lignes[j]
    m = _SCALAIRE.match(lignes[k])
    # m.group(1) va jusqu'aux espaces qui suivent le « : » -- il n'y en a
    # aucun quand la cle finit la ligne, d'ou l'espace remis a la main :
    # « injection_facturee:[] » ne serait pas du YAML.
    debut_ligne = m.group(1).rstrip()
    if not textes:
        lignes[k] = f"{debut_ligne} []{m.group(3) or ''}"
        return
    lignes[k] = f"{debut_ligne}{m.group(3) or ''}".rstrip()
    for n, ligne in enumerate(textes):
        lignes.insert(position + n, ligne)


def appliquer_recalages(texte: str, recalages: dict) -> str:
    """Le texte de config-local.yaml, avec les seuls recalages remplaces."""
    nl = "\r\n" if "\r\n" in texte else "\n"
    fin_de_ligne = texte.endswith(("\n", "\r"))
    lignes = texte.splitlines()

    anciens = lire_recalages(yaml.safe_load(texte) or {})

    if _cle(lignes, ["sources"]) is None:
        raise ReglagesRefuses(
            "config-local.yaml ne contient pas de section « sources » : "
            "partez du modèle livré, config-local.exemple.yaml.")

    for cle in SORTES_RECALAGE:
        if anciens[cle] == recalages[cle]:
            continue
        ks = _cle(lignes, ["sources"])   # les indices bougent a chaque passe
        ind = _indent(lignes[ks]) + 4
        textes = []
        for periode in recalages[cle]:
            textes.extend(_texte_recalage(ind, cle, periode))
        k = _cle(lignes, ["sources", cle])
        if k is None:
            # Cette sorte n'est pas encore dans le fichier : on l'ajoute a la
            # fin de la section, avec ses periodes.
            fin = _fin_bloc(lignes, ks)
            nouvelles = [f"{' ' * (ind - 2)}{cle}:"] + textes
            for n, ligne in enumerate(nouvelles):
                lignes.insert(fin + n, ligne)
        elif recalages[cle][:len(anciens[cle])] == anciens[cle]:
            # Cas courant : on ajoute une periode a la suite. Les anciennes ne
            # sont PAS reecrites -- elles portent la mise en forme de celui
            # qui les a saisies (source sur plusieurs lignes, commentaires),
            # et rien ne justifie d'y toucher.
            ajoutees = []
            for periode in recalages[cle][len(anciens[cle]):]:
                ajoutees.extend(_texte_recalage(ind, cle, periode))
            fin = _fin_bloc(lignes, k)
            for n, ligne in enumerate(ajoutees):
                lignes.insert(fin + n, ligne)
        else:
            _remplacer_periodes(lignes, k, textes)

    return nl.join(lignes) + (nl if fin_de_ligne else "")


def controler_recalages(recalages: dict) -> None:
    """Refuse une periode impossible, avec un message clair."""
    for cle, (_libelle, champ) in SORTES_RECALAGE.items():
        libelle = libelle_recalage(cle)
        for p in recalages.get(cle) or []:
            if _date(p["fin"]) < _date(p["debut"]):
                raise ReglagesRefuses(
                    f"{libelle} : la date de fin doit être après celle de "
                    "début.")
            if champ and float(p.get(champ) or 0) < 0:
                raise ReglagesRefuses(
                    f"{libelle} : un total en kWh ne peut pas être négatif.")
        # Deux totaux de factures sur les memes jours : ces jours seraient
        # recales deux fois, et le total compte serait faux (analyse critique
        # du 16-10-2026). Les « Jours douteux » ne portent pas de total : les
        # marquer deux fois ne change rien, on les laisse passer.
        if not champ:
            continue
        periodes = sorted(recalages.get(cle) or [],
                          key=lambda p: _date(p["debut"]))
        for avant, apres in zip(periodes, periodes[1:], strict=False):
            if _date(apres["debut"]) <= _date(avant["fin"]):
                fin_commune = min(_date(avant["fin"]), _date(apres["fin"]))
                raise ReglagesRefuses(
                    f"{libelle} : deux périodes se chevauchent, du "
                    f"{_date(apres['debut']):%d/%m/%Y} au "
                    f"{fin_commune:%d/%m/%Y}. Ces jours seraient comptés "
                    "deux fois. Faites commencer la seconde le lendemain de "
                    "la fin de la première.")


def defaut_des_recalages(cfg: dict) -> str:
    """Le premier defaut des recalages lus au demarrage, "" s'il n'y en a pas.

    Le meme controle que la fenetre « Mes réglages », pour un fichier modifie
    a la main (analyse critique du 16-10-2026). Ne leve jamais d'exception :
    un defaut se signale, il n'empeche pas d'ouvrir l'application."""
    try:
        controler_recalages(lire_recalages(cfg))
    except ReglagesRefuses as exc:
        return str(exc)
    except (ValueError, TypeError, KeyError, AttributeError):
        return ("Une période de recalage est illisible : vérifiez ses dates "
                "et son total.")
    return ""


# Fichier cree quand il n'existe pas encore : le strict necessaire, le modele
# livre restant la reference commentee.
_LOCAL_NEUF = (
    "# Ce fichier complète config.yaml. Il n'appartient qu'à CETTE\n"
    "# installation : ne le recopiez jamais ailleurs, ses totaux de factures\n"
    "# réécrivent les relevés journaliers.\n"
    "#\n"
    "# Écrit par la fenêtre « Mes réglages ». Le modèle commenté livré à côté,\n"
    "# config-local.exemple.yaml, montre tout ce qu'on peut y mettre.\n"
    "sources:\n"
)


def enregistrer_recalages(chemin, recalages: dict, dossier_sauvegardes) -> bool:
    """Ecrit les recalages dans config-local.yaml, qu'il existe ou non.

    Rend False s'il n'y avait rien a changer. Leve ReglagesRefuses sans avoir
    rien ecrit si le resultat ne se relit pas comme attendu.
    """
    controler_recalages(recalages)
    chemin = Path(chemin)
    existait = chemin.exists()
    texte = chemin.read_text(encoding="utf-8") if existait else _LOCAL_NEUF
    nouveau = appliquer_recalages(texte, recalages)
    if nouveau == texte:
        return False

    # La preuve : relu, le texte doit rendre exactement ce qu'on voulait.
    try:
        relu = yaml.safe_load(nouveau)
    except yaml.YAMLError:
        relu = None
    if relu is None or lire_recalages(relu) != recalages:
        raise ReglagesRefuses(
            "Les recalages n'ont pas été enregistrés : config-local.yaml a "
            "une forme que la fenêtre ne sait pas modifier sans risque. Rien "
            "n'a été changé. Modifiez-le avec le Bloc-notes.")

    if existait:
        _copie_avant_reglages(chemin, dossier_sauvegardes,
                              "config-local_avant-reglages_")
    temporaire = chemin.with_name(chemin.name + ".tmp")
    with open(temporaire, "w", encoding="utf-8", newline="") as fh:
        fh.write(nouveau)
    os.replace(temporaire, chemin)
    return True


# ----------------------------------------------------------------------
# Enregistrement
# ----------------------------------------------------------------------

def enregistrer_reglages(chemin: Path, v: dict, dossier_sauvegardes: Path,
                         verifier=None) -> bool:
    """Ecrit les reglages dans config.yaml. Rend False s'il n'y avait rien a
    changer. Leve ReglagesRefuses sans avoir rien ecrit si quelque chose ne
    va pas.

    verifier : controle de la configuration complete (verifier_config de
    app_desktop), appele sur le resultat avant toute ecriture.
    """
    controler(v)
    chemin = Path(chemin)
    with open(chemin, encoding="utf-8", newline="") as fh:
        texte = fh.read()
    cfg = yaml.safe_load(texte) or {}
    nouveau = appliquer_reglages(texte, cfg, v)
    if nouveau == texte:
        return False

    # La preuve : relu, le texte doit donner exactement ce qui est attendu.
    attendu = reglages_attendus(cfg, v)
    try:
        relu = yaml.safe_load(nouveau)
    except yaml.YAMLError:
        relu = None
    if relu != attendu:
        raise ReglagesRefuses(
            "Les réglages n'ont pas été enregistrés : config.yaml a une forme "
            "que la fenêtre ne sait pas modifier sans risque. Rien n'a été "
            "changé. Modifiez-le avec le Bloc-notes.")
    if verifier is not None:
        try:
            verifier(copy.deepcopy(relu))
        except RuntimeError as exc:
            raise ReglagesRefuses(str(exc)) from exc

    # Copie datee, puis ecriture par un fichier temporaire : une coupure en
    # plein enregistrement ne laisse jamais un config.yaml a moitie ecrit.
    _copie_avant_reglages(chemin, dossier_sauvegardes, "config_avant-reglages_")
    temporaire = chemin.with_name(chemin.name + ".tmp")
    with open(temporaire, "w", encoding="utf-8", newline="") as fh:
        fh.write(nouveau)
    os.replace(temporaire, chemin)
    return True
