"""Helpers partages par toutes les vues : formattage et selection de periode."""
from __future__ import annotations

from datetime import date as _date

import pandas as pd
from matplotlib.ticker import FuncFormatter

import calculations as calc
from accords import pluriel
from gui_theme import COULEUR_DEFAVORABLE, COULEUR_FAVORABLE

PERIOD_ALL = "all"

# Noms de mois en francais, independants de la locale du systeme. Accentues :
# ils ne servent qu'a l'affichage, jamais a fabriquer une valeur interne (une
# periode s'ecrit toujours "month-2026-09").
MOIS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]


# -----------------------------------------------------------------------------
# Formatage
# -----------------------------------------------------------------------------

def sans_zero_negatif(x: float, decimales: int) -> float:
    """0 pour un nombre qui s'affichera zero : « -0,00 € » ou « -0,0 kWh »
    n'ont pas de sens a l'ecran (audit du 04/10/2026)."""
    return 0.0 if round(float(x), decimales) == 0 else float(x)


# Espace insecable, entre les milliers et devant l'unite : un montant ne se
# coupe jamais en fin de ligne (charte des trois applis, 07/10/2026).
ESPACE = " "


def fmt_kwh_seul(x: float) -> str:
    """Toujours en kWh, milliers separes : « 3 650,0 kWh ». Pour un tableau
    ou des valeurs et leurs ecarts se lisent cote a cote : fmt_kwh passe en
    MWh au-dela de 1 000 kWh et melait « 2,76 MWh » et « -55,0 kWh » sur une
    meme ligne (30/09/2026)."""
    if x is None or pd.isna(x):
        return "—"
    x = sans_zero_negatif(x, 1)
    return f"{x:,.1f}".replace(",", ESPACE).replace(".", ",") + ESPACE + "kWh"


def fmt_kwh(x: float) -> str:
    if x is None or pd.isna(x):
        return "—"
    if abs(x) >= 1000:
        return f"{x/1000:.2f}{ESPACE}MWh".replace(".", ",")
    return f"{sans_zero_negatif(x, 1):.1f}{ESPACE}kWh".replace(".", ",")


def fmt_kwc(x: float) -> str:
    """Puissance crete : '6 kWc', '9,5 kWc'. Vide si elle n'est pas connue.

    Le nombre de config.yaml est un decimal (6.0) : affiche tel quel il
    donnerait "6.0 kWc", avec un point et un zero inutile.
    """
    if not x:
        return ""
    texte = f"{float(x):.1f}".rstrip("0").rstrip(".")
    return f"{texte.replace('.', ',')}{ESPACE}kWc"


def fmt_eur(x: float, signed: bool = False) -> str:
    if x is None or pd.isna(x):
        return "—"
    x = sans_zero_negatif(x, 2)
    s = f"{abs(x):,.2f}".replace(",", ESPACE).replace(".", ",")
    if signed and x > 0:
        return f"+{s}{ESPACE}€"
    if x < 0:
        return f"-{s}{ESPACE}€"
    return f"{s}{ESPACE}€"


def fmt_pct(x: float) -> str:
    if x is None or pd.isna(x):
        return "—"
    return f"{sans_zero_negatif(x, 1):.1f}{ESPACE}%".replace(".", ",")


def fmt_prix_kwh(x) -> str:
    """Prix au kWh a la francaise, quatre decimales : '0,1985 €/kWh'.

    Plusieurs ecrans l'ecrivaient a l'anglaise (0.1985) : Parametres, tableau
    de bord, hypotheses de la comparaison avec EDF (audit du 14/09/2026).
    """
    return f"{float(x):.4f}{ESPACE}€/kWh".replace(".", ",")


def nombre_barre(x, decimales: int = 0) -> str:
    """Chiffre pose sur une barre, a la francaise : '7 812', '25,1'.
    Vide pour zero ou une valeur absente : rien a lire sur une barre nulle."""
    if x is None or pd.isna(x) or round(float(x), decimales) == 0:
        return ""
    return f"{float(x):,.{decimales}f}".replace(",", ESPACE).replace(".", ",")


def poser_texte_court(colonne, texte, largeur: int = 780) -> None:
    """Pose dans une colonne un texte qui passe a la ligne, limite a
    `largeur` pixels (~110 signes : au-dela, l'oeil perd la ligne).

    La limite seule (`setMaximumWidth`) coupait le texte : pose tel quel dans
    une colonne plus large que lui, il recevait la hauteur calculee pour la
    largeur de la colonne, donc pour moins de lignes (Notice, 30/09/2026).
    Dans une ligne, avec un vide a sa droite, Qt calcule sa hauteur pour sa
    largeur reelle."""
    from PySide6.QtWidgets import QHBoxLayout
    texte.setWordWrap(True)
    texte.setMaximumWidth(largeur)
    ligne = QHBoxLayout()
    ligne.setContentsMargins(0, 0, 0, 0)
    ligne.setSpacing(0)
    ligne.addWidget(texte, 1)
    ligne.addStretch(0)
    colonne.addLayout(ligne)


def hauteur_exacte(table) -> None:
    """Donne a un tableau la hauteur de ses lignes, sans bande vide dessous
    (30/09/2026 : a 36 px par ligne comptee d'avance, il en restait une)."""
    table.resizeRowsToContents()
    table.setFixedHeight(
        table.horizontalHeader().sizeHint().height()
        + sum(table.rowHeight(r) for r in range(table.rowCount()))
        + 2 * table.frameWidth())


def du_au(debut, fin) -> str:
    """« du 01/01/2025 au 31/12/2025 » : une periode entre deux dates, sans
    fleche (relecture du 30/09/2026)."""
    return f"du {fmt_date_fr(debut)} au {fmt_date_fr(fin)}"


def chiffres_sur_barres(ax, groupes, decimales: int = 0,
                        unite: str = "") -> list[list]:
    """Ecrit la valeur au-dessus de chaque barre d'un graphique matplotlib.

    `groupes` : les series de barres (ce que renvoie chaque ax.bar). Meme
    regle que "Mon fournisseur vs EDF", validee par l'auteur : les chiffres
    a l'horizontale tant qu'ils tiennent entre deux barres voisines, sinon
    debout et un peu plus petits. Demande de l'auteur du 15/09/2026 : les
    chiffres au-dessus de chaque barre, sur tous les graphiques en barres.

    Le choix a plat / debout se refait a chaque changement de taille du
    graphique (29/09/2026) : fait une seule fois, sur la taille theorique de
    la figure, il laissait debout des chiffres qui tenaient a l'ecran.

    `unite` (« € ») s'ecrit apres chaque chiffre, quand l'axe ne la dit pas.

    Renvoie les textes poses, groupe par groupe (pour en mettre un en gras).
    """
    barres = [b for groupe in groupes for b in groupe]
    if not barres:
        return []
    def etiquette(barre) -> str:
        chiffre = nombre_barre(barre.get_height(), decimales)
        return f"{chiffre} {unite}" if chiffre and unite else chiffre

    etiquettes = [[etiquette(b) for b in groupe] for groupe in groupes]
    textes = [ax.bar_label(groupe, labels=libelles, padding=2)
              for groupe, libelles in zip(groupes, etiquettes, strict=True)]
    centres = sorted(b.get_x() + b.get_width() / 2 for b in barres)

    def orienter(_evenement=None) -> None:
        _orienter_chiffres(ax, textes, centres)

    orienter()
    # Qt previent matplotlib a chaque changement de taille de la fenetre.
    ax.figure.canvas.mpl_connect("resize_event", orienter)
    return textes


def _orienter_chiffres(ax, textes: list[list], centres: list[float]) -> None:
    """Pose les chiffres a plat s'ils tiennent entre deux barres voisines, a
    la taille ACTUELLE du graphique, debout (et un peu plus petits) sinon."""
    tous = [t for groupe in textes for t in groupe if t.get_text()]
    if not tous:
        return
    # Largeur reelle du plus long chiffre, mesure a plat en 9 points.
    for t in tous:
        t.set_rotation(0)
        t.set_fontsize(9)
    fig = ax.figure
    get_renderer = getattr(fig.canvas, "get_renderer", None)
    if get_renderer is not None:
        rendu = get_renderer()
        largeur_px = max(t.get_window_extent(renderer=rendu).width
                         for t in tous)
    else:   # sans moteur de rendu : estimation, ~0,6 fois la taille par signe
        largeur_px = (max(len(t.get_text()) for t in tous)
                      * 9 * 0.6 * fig.dpi / 72)
    # Place disponible : le plus petit ecart entre deux centres de barres
    # voisines, en pixels a l'ecran (get_xlim met les limites a jour).
    ax.get_xlim()
    xs = sorted({round(float(ax.transData.transform((c, 0))[0]), 3)
                 for c in centres})
    ecarts = [b - a for a, b in zip(xs, xs[1:], strict=False) if b > a]
    place_px = min(ecarts) if ecarts else float("inf")
    # Deux pixels d'air entre deux chiffres voisins.
    debout = largeur_px + 2 > place_px
    if debout:
        for t in tous:
            t.set_rotation(90)
            t.set_fontsize(8)
    # Marge en haut : les chiffres des plus hautes barres ne sont pas coupes.
    ax.margins(y=0.20 if debout else 0.12)


def fin_du_contrat(data) -> pd.Timestamp | None:
    """Premier jour apres le contrat de vente (debut + duree), ou None."""
    start = getattr(data, "start_oa", None)
    duree = getattr(getattr(data, "oa", None), "duree_contrat", 0)
    if start is None or not duree or not getattr(data, "vend", True):
        return None
    return pd.Timestamp(start) + pd.DateOffset(years=int(duree))


def phrase_apres_contrat(data, fin_projetee: pd.Timestamp) -> str:
    """Ce que suppose une date de remboursement posterieure au contrat.

    La projection prolonge le rythme des gains, vente comprise : au-dela de
    la fin du contrat, elle suppose que la vente continue au meme prix
    (audit du 04/10/2026). Rend "" quand la date tombe avant."""
    fin = fin_du_contrat(data)
    if fin is None or fin_projetee <= fin:
        return ""
    return (" Cette date suppose que la vente continue au même prix après la "
            f"fin du contrat, le {fin:%d/%m/%Y}.")


# Releves necessaires avant d'estimer un rythme annuel et un temps de retour.
JOURS_AVANT_ESTIMATION = 365


def amortissement(data) -> dict | None:
    """Ou en est le remboursement de l'installation, depuis la mise en service.

    Un seul calcul, partage par la Synthese financiere et par la barre
    « Installation remboursee » du tableau de bord : deux copies finiraient
    par diverger. Rend None quand il n'y a aucun releve.

    - recupere : ventes EDF OA + economies + primes deja versees ;
    - gains_an : rythme des gains RECURRENTS (vente OA + economies), les seuls
      qui se repetent chaque annee. La prime, apport unique limite a quelques
      annees, gonflerait ce rythme et raccourcirait l'amortissement de
      plusieurs annees) ;
    - roi_an : annees necessaires depuis la mise en service, la prime totale
      (versee ou non) venant en deduction du capital a rembourser ;
    - jours_avant_estimation : jours de releves qui manquent encore pour
      estimer gains_an et roi_an (tous deux None tant qu'il en manque).
    """
    df = data.df
    if df is None or df.empty:
        return None
    oa = data.oa
    installation = data.cfg["installation"]
    prime_an = calc.prime_annuelle(installation["puissance_kwc"], oa)
    # EDF OA facture la prime APRES la fin de chaque annee OA (facture
    # anniversaire) : regle commune avec la vue Annees OA. Comptee d'apres
    # les dates du contrat, comme la courbe de la Synthese : seules les
    # annees presentes dans les releves comptaient, et des panneaux plus
    # anciens que les 36 mois d'Enedis affichaient « 0/5 versements »
    # (audit du 11/11/2026, N2).
    nb_primes = (sum(1 for n in range(1, oa.prime_duree + 1)
                     if calc.prime_est_versee(data.start_oa, n, oa))
                 if data.start_oa is not None else 0)
    revenu = float(df["revenu_vente_eur"].sum())
    eco = float(df["economie_eur"].sum())
    invest = float(installation["cout_total_eur"])
    # Ventes et economies d'avant le premier releve (« Mes réglages »), sans
    # les primes, comptees a part d'apres le contrat : sans lui, des panneaux
    # plus anciens que les 36 mois d'Enedis paraissaient loin d'etre
    # rembourses (audit du 11/11/2026, N2). Il compte dans ce qui est
    # recupere et dans ce qui reste a rembourser, pas dans le rythme annuel :
    # on ne sait pas sur combien d'annees il s'est forme.
    gains_avant = float(installation.get("gains_avant_releves_eur") or 0)
    # Chaque jour de releve compte : du 1er au 7 juin, c'est 7 jours, pas 6.
    jours = (df.index.max() - df.index.min()).days + 1
    annees = jours / 365.25
    prime_versee = prime_an * nb_primes
    prime_totale = prime_an * oa.prime_duree
    reste = invest - prime_totale - gains_avant
    # Avant un an de releves, pas de rythme annuel ni de temps de retour :
    # quelques semaines d'ete ou d'hiver, multipliees jusqu'a faire un an,
    # donnaient un temps de retour faux de plusieurs annees (audit du
    # 04/10/2026). Un an entier contient toutes les saisons.
    jours_avant_estimation = max(JOURS_AVANT_ESTIMATION - jours, 0)
    if jours_avant_estimation:
        gains_an = None
        roi_an = None
    else:
        gains_an = (revenu + eco) / annees
        roi_an = reste / gains_an if gains_an > 0 else None
    # Au-dela d'un siecle, une echeance ne veut plus rien dire. Elle faisait
    # planter le calcul de la date de remboursement (au-dela de ce que
    # pandas sait dater).
    if roi_an is not None and roi_an > 100:
        roi_an = None
    return {
        "prime_an": prime_an,
        "nb_primes_versees": nb_primes,
        "prime_versee": prime_versee,
        "prime_totale": prime_totale,
        "invest": invest,
        "annees": annees,
        "jours_avant_estimation": jours_avant_estimation,
        "gains_an": gains_an,
        "reste_a_amortir": reste,
        "roi_an": roi_an,
        "gains_avant_releves": gains_avant,
        "recupere": revenu + eco + prime_versee + gains_avant,
    }


def fmt_date_fr(value) -> str:
    """Convertit une date (str ISO, datetime, Timestamp...) en DD/MM/YYYY."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "—"
    try:
        ts = pd.Timestamp(value)
    except (ValueError, TypeError):
        return str(value)
    if pd.isna(ts):
        return "—"
    return ts.strftime("%d/%m/%Y")


# -----------------------------------------------------------------------------
# Periodes
# -----------------------------------------------------------------------------

def label_mois_fr(periode_mensuelle) -> str:
    """Ex: 2026-04 -> 'Avril 2026'."""
    return f"{MOIS_FR[periode_mensuelle.month - 1].capitalize()} {periode_mensuelle.year}"


# Libelles courts des colonnes du CSV, pour parler de fraicheur.
LIBELLES_GRANDEURS = {
    "Prod_Jour": "Production",
    "Inj_Jour": "Injection",
    "Conso_réseau_Jour": "Achat au réseau",
    "Conso_HC": "Heures creuses",
    "Conso_HP": "Heures pleines",
}


def nombre_de_jours(n: int) -> str:
    """« 1 jour », « 1 614 jours » : accorde, milliers separes par une
    espace comme les montants (barre d'etat ; c'etait « 1614 jour(s) »)."""
    return pluriel(n, "jour")    # la regle commune, dans accords.py


def _age_en_clair(jours: int) -> str:
    if jours <= 0:
        return "aujourd'hui"
    if jours == 1:
        return "hier"
    return f"il y a {jours} jours"


def fraicheur_donnees(dernieres: dict, aujourdhui=None,
                      illisibles: list[str] | None = None,
                      valeurs_illisibles: list[str] | None = None,
                      valeurs_negatives: list[str] | None = None,
                      alertes_production: list[str] | None = None,
                      dates_en_double: list[str] | None = None,
                      ) -> tuple[str, bool]:
    """
    Resume l'age des donnees, grandeur par grandeur.

    Les sources n'avancent pas au meme rythme : la production vient d'Enphase
    (disponible le jour meme), l'injection et la consommation d'Enedis (deux
    jours de retard environ), le detail HC/HP plus tard encore. Une seule date
    pour tout le fichier ne dirait donc pas ce qu'il reste a importer.

    `illisibles` : dates que pandas n'a pas su lire. Ces journees sont
    absentes de tous les calculs alors qu'elles restent visibles dans
    l'onglet Saisie ; le bandeau est l'endroit ou le dire.

    `alertes_production` : phrases de pannes.alertes_production (arret,
    mois faible, meilleur jour faible, jours sans releve), deja ouvertes
    par « ⚠ ».

    Retourne (texte a afficher, en_retard) ; en_retard vaut True des qu'une
    grandeur depasse 3 jours — au-dela, c'est qu'un import a ete oublie.
    """
    alerte = (_alerte_dates_illisibles(illisibles)
              + _alerte_valeurs_illisibles(valeurs_illisibles)
              + _alerte_valeurs_negatives(valeurs_negatives)
              + _alerte_dates_en_double(dates_en_double)
              # Une alerte de production par ligne : quatre a la suite
              # faisaient un bloc illisible (captures du 03/11/2026).
              + "".join("\n" + a for a in (alertes_production or [])))

    if not dernieres:
        return ("Aucun relevé dans le fichier." + alerte), True
    if aujourdhui is None:
        aujourdhui = _date.today()

    ages = []
    retard_max = 0
    for colonne, libelle in LIBELLES_GRANDEURS.items():
        quand = dernieres.get(colonne)
        if quand is None:
            continue
        jours = (aujourdhui - quand).days
        retard_max = max(retard_max, jours)
        ages.append(f"{libelle} {_age_en_clair(jours)}")

    if not ages:
        return ("Aucun relevé dans le fichier." + alerte), True
    if retard_max <= 3:
        return ("Données à jour — " + " · ".join(ages) + alerte), bool(alerte)
    return (
        "Données incomplètes — " + " · ".join(ages)
        + ". Pensez à importer vos derniers relevés (boutons « Importer » "
        "dans Saisie quotidienne)." + alerte
    ), True


def _alerte_dates_illisibles(illisibles: list[str] | None) -> str:
    """Phrase a accoler au bandeau quand des journees sont hors des calculs."""
    if not illisibles:
        return ""
    apercu = ", ".join(illisibles[:3]) + (" …" if len(illisibles) > 3 else "")
    accord = "s" if len(illisibles) > 1 else ""
    return (
        f" ⚠ {len(illisibles)} date{accord} illisible{accord} dans le "
        f"fichier ({apercu}) : ce{'s' if len(illisibles) > 1 else 'tte'} "
        f"journée{accord} n'entre{'nt' if len(illisibles) > 1 else ''} dans "
        "aucun calcul, alors qu'elle" + accord + " reste" +
        ("nt" if len(illisibles) > 1 else "") +
        " visible" + accord + " dans Saisie quotidienne."
    )


def _alerte_dates_en_double(dates: list[str] | None) -> str:
    """Phrase a accoler au bandeau quand une date est ecrite sur plusieurs
    lignes : les calculs ne gardent que la derniere (audit du 03-11, D2)."""
    if not dates:
        return ""
    n = len(dates)
    apercu = ", ".join(dates[:3]) + (" …" if n > 3 else "")
    # La Saisie montre le plus recent en haut : la derniere ligne du fichier
    # y est la plus haute des deux. Elle n'a pas de bouton pour supprimer une
    # ligne : on dit donc laquelle corriger.
    if n == 1:
        return (f" ⚠ La date {apercu} figure deux fois dans le fichier : "
                "seule la dernière de ses lignes compte dans les calculs. "
                "Dans Saisie quotidienne, c'est la plus haute des deux : "
                "corrigez celle-là.")
    return (f" ⚠ {n} dates figurent deux fois dans le fichier ({apercu}) : "
            "pour chacune, seule la dernière ligne compte dans les calculs. "
            "Dans Saisie quotidienne, c'est la plus haute : corrigez celle-là.")


def _alerte_valeurs_illisibles(valeurs: list[str] | None) -> str:
    """Phrase a accoler au bandeau quand des cases de chiffres sont lues
    comme 0 kWh (audit du 08/10/2026 : elles l'etaient sans un mot)."""
    if not valeurs:
        return ""
    n = len(valeurs)
    apercu = ", ".join(valeurs[:3]) + (" …" if n > 3 else "")
    if n == 1:
        return (f" ⚠ 1 valeur illisible dans le fichier ({apercu}) : elle "
                "compte pour 0 kWh. Corrigez-la dans Saisie quotidienne.")
    return (f" ⚠ {n} valeurs illisibles dans le fichier ({apercu}) : elles "
            "comptent pour 0 kWh. Corrigez-les dans Saisie quotidienne.")


def _alerte_valeurs_negatives(valeurs: list[str] | None) -> str:
    """Phrase a accoler au bandeau quand le fichier contient des valeurs
    negatives (contre-audit du 13/10/2026). Un compteur ne recule pas :
    elles sont ecartees des calculs comme une case vide."""
    if not valeurs:
        return ""
    n = len(valeurs)
    apercu = ", ".join(valeurs[:3]) + (" …" if n > 3 else "")
    if n == 1:
        return (f" ⚠ 1 valeur négative dans le fichier ({apercu}) : un "
                "compteur ne recule pas, elle est comptée comme une case "
                "vide. Corrigez-la dans Saisie quotidienne.")
    return (f" ⚠ {n} valeurs négatives dans le fichier ({apercu}) : un "
            "compteur ne recule pas, elles sont comptées comme des cases "
            "vides. Corrigez-les dans Saisie quotidienne.")


def milliers(valeur: float) -> str:
    """« 1 181 » et non « 1181 » : les milliers separes, comme partout
    ailleurs (relecture du 01/10/2026 ; deplace ici le 08/10/2026 pour
    servir aussi la page Annees OA)."""
    return f"{valeur:,.0f}".replace(",", " ")


# Graduations des axes en kWh : « 8 000 » et non « 8000 ».
AXE_MILLIERS = FuncFormatter(lambda valeur, _pos: milliers(valeur))


def period_options(df: pd.DataFrame, start_oa) -> list[tuple[str, str]]:
    """Toutes les periodes valides, a plat : [(label, value), ...].

    Ne remplit plus aucun menu depuis que le selecteur est coupe en deux
    (voir options_annees et options_mois), mais reste la liste de reference
    de ce qui est selectionnable — c'est elle qui dit si une periode existe.
    """
    opts = [("Toute la période", PERIOD_ALL)]
    if df.empty:
        return opts
    for y in sorted(df.index.year.unique().tolist(), reverse=True):
        opts.append((f"Année {y}", f"year-{y}"))
    for m in sorted(df.index.to_period("M").unique().tolist(), reverse=True):
        opts.append((label_mois_fr(m), f"month-{m.strftime('%Y-%m')}"))
    for n in sorted([int(a) for a in df["annee_oa"].unique() if a > 0], reverse=True):
        opts.append((label_annee_oa(start_oa, n), f"oa-{n}"))
    return opts


# -----------------------------------------------------------------------------
# Selecteur de periode en deux menus (annee, puis mois)
# -----------------------------------------------------------------------------
# Une seule liste deroulante finissait par compter 65 lignes, et une de plus
# chaque mois. Coupee en deux, elle tient en 6 et 13 entrees qui ne
# s'allongeront plus. Les valeurs internes ("all", "year-2026",
# "month-2026-09", "oa-3") sont inchangees : seule la facon de les choisir
# change, les vues ne voient aucune difference.

MOIS_TOUS = "*"       # entree « Toute l'annee » du menu des mois


# Le nom de l'annee de contrat. « Année OA » chez EDF OA ; « Année de
# contrat » chez un autre acheteur, a qui « OA » ne dit rien (audit du
# 04/10/2026). Reglage du module, pose une fois par MainWindow, comme la
# date de bascule HP/HC de calculations.
_MOTS_EDF_OA = {"pluriel": "Années OA", "singulier": "Année OA",
                "minuscule": "année OA", "colonne": "Année OA",
                "long": "Année OA n° {n}", "court": "OA n° {n}",
                "numero": "n° {n}"}
_MOTS_AUTRE = {"pluriel": "Années de contrat", "singulier": "Année de contrat",
               "minuscule": "année de contrat", "colonne": "Année",
               "long": "Année de contrat n° {n}", "court": "Année n° {n}",
               "numero": "n° {n}"}
_mots_annee = dict(_MOTS_EDF_OA)


def definir_acheteur(acheteur: str | None) -> None:
    """Pose le vocabulaire de l'annee de contrat selon l'acheteur."""
    _mots_annee.clear()
    _mots_annee.update(_MOTS_EDF_OA if not acheteur or acheteur == "EDF OA"
                       else _MOTS_AUTRE)


def mot_annee(forme: str, n: int | None = None) -> str:
    """« Années OA », « année OA », « OA #3 »… ou leur equivalent chez un
    autre acheteur. `forme` : pluriel, singulier, minuscule, colonne, long,
    court, numero (ces trois-la avec le numero n)."""
    return _mots_annee[forme].format(n=n)


def label_annee_oa(start_oa, n: int) -> str:
    """Ex: 'Année OA #3'.

    Volontairement court : les dates de debut et de fin obligeraient le menu
    a rester deux fois plus large pour un libelle qu'on lit rarement. Elles
    sont dans l'infobulle (voir bornes_annee_oa) et dans l'onglet OA.
    """
    return mot_annee("long", n)


def bornes_annee_oa(start_oa, n: int) -> str:
    """Ex: 'du 12/05/2024 au 11/05/2025' — pour l'infobulle du menu."""
    d, f = calc.oa_year_bounds(start_oa, n)
    return f"du {d.strftime('%d/%m/%Y')} au {f.strftime('%d/%m/%Y')}"


def options_annees(df: pd.DataFrame, start_oa) -> list[tuple[str, str]]:
    """Contenu du menu de gauche : « Toute la période », les annees civiles
    de la plus recente a la plus ancienne, puis les annees OA."""
    opts = [("Toute la période", PERIOD_ALL)]
    if df.empty:
        return opts
    for y in sorted(df.index.year.unique().tolist(), reverse=True):
        opts.append((str(y), f"year-{y}"))
    for n in sorted([int(a) for a in df["annee_oa"].unique() if a > 0], reverse=True):
        opts.append((label_annee_oa(start_oa, n), f"oa-{n}"))
    return opts


def options_mois(df: pd.DataFrame, annee: int) -> list[tuple[str, str]]:
    """Contenu du menu de droite pour une annee civile donnee.

    Seuls les mois qui portent des releves y figurent : proposer un mois vide
    ouvrirait un ecran sans rien, sans dire pourquoi.
    """
    opts = [("Toute l'année", MOIS_TOUS)]
    if df.empty:
        return opts
    mois = sorted({m for m in df.index.to_period("M").unique().tolist()
                   if m.year == annee}, reverse=True)
    for m in mois:
        opts.append((MOIS_FR[m.month - 1].capitalize(), f"month-{m.strftime('%Y-%m')}"))
    return opts


def annee_de_periode(period: str) -> int | None:
    """Annee civile portee par une periode, ou None (« toute la periode »,
    annee OA — qui est a cheval sur deux annees civiles)."""
    if period.startswith("year-"):
        return int(period.split("-")[1])
    if period.startswith("month-"):
        return int(period.split("-")[1])
    return None


def _echelle_de_navigation(df: pd.DataFrame, start_oa, period: str) -> list[str]:
    """Suite ordonnee, du plus ancien au plus recent, dans laquelle les deux
    fleches se deplacent — mois entre mois, annees entre annees."""
    if df.empty:
        return []
    if period.startswith("month-"):
        return [f"month-{m.strftime('%Y-%m')}"
                for m in sorted(df.index.to_period("M").unique().tolist())]
    if period.startswith("year-"):
        return [f"year-{y}" for y in sorted(df.index.year.unique().tolist())]
    if period.startswith("oa-"):
        return [f"oa-{n}"
                for n in sorted([int(a) for a in df["annee_oa"].unique() if a > 0])]
    return []   # « toute la periode » n'a ni precedent ni suivant


def mois_de_reference(df: pd.DataFrame, aujourdhui=None) -> str | None:
    """Mois vise par le bouton « Ce mois-ci » (et Ctrl+Origine).

    Le mois en cours s'il porte des releves ; sinon le dernier mois qui en
    porte — avant l'import mensuel, le mois en cours n'est pas encore dans
    les menus (options_mois ne propose que des mois avec releves). None s'il
    n'y a aucun releve.
    """
    if df.empty:
        return None
    aujourdhui = aujourdhui if aujourdhui is not None else pd.Timestamp.now()
    mois = sorted(df.index.to_period("M").unique().tolist())
    courant = pd.Timestamp(aujourdhui).to_period("M")
    cible = courant if courant in mois else mois[-1]
    return f"month-{cible.strftime('%Y-%m')}"


# Pages ou seule l'annee civile a un sens (Statistiques, 16/10/2026) : le
# selecteur y choisit l'annee mise en avant. Ni « Toute la periode » ni annee
# OA, et les fleches avancent d'une annee.

def options_annees_seules(df: pd.DataFrame) -> list[tuple[str, str]]:
    """Menu des annees d'une page annuelle : les annees civiles, de la plus
    recente a la plus ancienne."""
    if df.empty:
        return []
    return [(str(y), f"year-{y}")
            for y in sorted(df.index.year.unique().tolist(), reverse=True)]


def periode_annuelle(df: pd.DataFrame, period: str) -> str | None:
    """L'annee qu'une page annuelle affiche pour la periode choisie ailleurs :
    l'annee du mois ou de l'annee choisie, sinon (toute la periode, annee OA,
    annee sans releve) la plus recente. None sans aucun releve."""
    valeurs = [v for _, v in options_annees_seules(df)]
    if not valeurs:
        return None
    annee = annee_de_periode(period)
    cible = f"year-{annee}" if annee is not None else None
    return cible if cible in valeurs else valeurs[0]


def periode_pour_annee(df: pd.DataFrame, period: str, annee: str) -> str:
    """La periode a appliquer quand une page annuelle passe a `annee`
    (« year-2024 »). Le mois affiche est garde s'il a des releves dans cette
    annee (fevrier 2026 -> fevrier 2024) : les autres pages restent sur un
    mois au lieu de passer a l'annee entiere (revue du 16/10/2026). Sinon,
    ou s'il n'y avait pas de mois, l'annee entiere."""
    if period.startswith("month-"):
        candidat = f"month-{annee.split('-')[1]}-{period[-2:]}"
        mois = {f"month-{m.strftime('%Y-%m')}"
                for m in df.index.to_period("M").unique().tolist()}
        if candidat in mois:
            return candidat
    return annee


def annee_de_reference(df: pd.DataFrame, aujourdhui=None) -> str | None:
    """Annee visee par « Cette année » : celle du mois de reference (l'annee
    en cours, ou la derniere relevee avant le premier releve de janvier)."""
    mois = mois_de_reference(df, aujourdhui)
    return f"year-{annee_de_periode(mois)}" if mois is not None else None


def periode_voisine(df: pd.DataFrame, start_oa, period: str, sens: int) -> str | None:
    """Periode d'un cran plus ancienne (sens=-1) ou plus recente (sens=+1).

    None quand il n'y a plus rien de ce cote : c'est ce qui grise la fleche,
    plutot que de la laisser cliquable sans effet.
    """
    echelle = _echelle_de_navigation(df, start_oa, period)
    if period not in echelle:
        return None
    i = echelle.index(period) + sens
    return echelle[i] if 0 <= i < len(echelle) else None


def filter_period(df: pd.DataFrame, period: str, start_oa) -> pd.DataFrame:
    if df.empty or period == PERIOD_ALL or not period:
        return df
    if period.startswith("year-"):
        y = int(period.split("-")[1])
        return df[df.index.year == y]
    if period.startswith("month-"):
        ym = period.split("-", 1)[1]
        start = pd.Timestamp(ym + "-01")
        end = start + pd.offsets.MonthEnd(0)
        return df[(df.index >= start) & (df.index <= end)]
    if period.startswith("oa-"):
        n = int(period.split("-")[1])
        d, f = calc.oa_year_bounds(start_oa, n)
        return df[(df.index.date >= d) & (df.index.date <= f)]
    return df


def recharge_ve_non_relevee(data, period: str) -> tuple[float, _date | None]:
    """Part des recharges du vehicule tombee APRES le dernier jour releve.

    Recharges VE compte une recharge de nuit jour par jour (coupee a minuit),
    mais les releves d'Enedis s'arretent a un jour donne : la part des jours
    suivants n'entre pas dans le tableau de bord, qui parait alors ne pas
    concorder avec Recharges VE (diagnostic du 03/11/2026). Rend (kWh de la
    periode concernes, dernier jour releve) ; (0.0, None) quand il n'y a rien a
    dire : pas de recharges, pas de releve, ou tout est deja releve.
    """
    jours = getattr(data, "recharges_ve_jours", None)
    dernier = (getattr(data, "dernieres_saisies", None) or {}).get(
        "Conso_réseau_Jour")
    if jours is None or len(jours) == 0 or dernier is None:
        return 0.0, None
    apres = jours[jours.index > pd.Timestamp(dernier)]
    if apres.empty:
        return 0.0, None
    # filter_period travaille sur des tables : on lui en prete une, d'une colonne.
    table = filter_period(pd.DataFrame({"kwh": apres}), period,
                          getattr(data, "start_oa", None))
    kwh = float(table["kwh"].sum()) if not table.empty else 0.0
    return (kwh, dernier) if kwh > 0 else (0.0, None)


# -----------------------------------------------------------------------------
# Comparaison avec la periode precedente
# -----------------------------------------------------------------------------
# Ces trois fonctions etaient des methodes privees de ComparaisonView. Elles
# sont remontees ici parce que la vue "Repartition energie" affiche desormais
# le meme genre de comparaison : deux copies du meme calcul finiraient tot ou
# tard par diverger.

# (cle de colonne, libelle, unite, sens) - sens=+1 si une hausse est une
# bonne nouvelle (produire plus), -1 sinon (soutirer plus).
METRIQUES = [
    ("production_kwh",       "Production",          "kwh", +1),
    ("autoconsommation_kwh", "Autoconsommation",    "kwh", +1),
    ("injection_kwh",        "Injection",           "kwh", +1),
    # Libelles en clair (30/09/2026 : « Soutirage réseau », « Économies
    # autoconso ») ; « Consommation du réseau » comme la ligne de fraicheur.
    ("soutirage_kwh",        "Achat au réseau",     "kwh", -1),
    ("revenu_vente_eur",     "Vente",               "eur", +1),
    ("economie_eur",         "Économies",           "eur", +1),
    # « (€) » : la ligne des kWh porte le meme nom (relecture du 05/10/2026).
    ("cout_reseau_eur",      "Achat au réseau (€)", "eur", -1),
    ("bilan_jour_eur",       "Bilan électricité",   "eur", +1),
]
METRIQUES_ENERGIE = {"production_kwh", "autoconsommation_kwh",
                     "injection_kwh", "soutirage_kwh"}


def agreger(df_sub: pd.DataFrame, cles=None) -> dict | None:
    """Somme les colonnes demandees. None si la periode n'a aucun releve."""
    if df_sub is None or df_sub.empty:
        return None
    if cles is None:
        cles = [cle for cle, *_ in METRIQUES]
    return {cle: float(df_sub[cle].sum()) for cle in cles
            if cle in df_sub.columns}


def variation(delta: float, base: float | None, fmt, sens: int,
              theme: dict) -> tuple[str, str]:
    """Retourne (texte de la variation, couleur) pour un ecart N - N-1.

    Le texte donne l'ecart en valeur ET en pourcentage, parce que l'un sans
    l'autre trompe : "+50 %" sur une base minuscule n'est rien, "+40 kWh" sans
    reference ne dit pas si c'est beaucoup.
    """
    # Un ecart qui s'ecrirait « -0,00 € » ou « -0,0 kWh » est un ecart nul.
    if abs(delta) < 1e-9 or fmt(abs(delta)) == fmt(0.0):
        return "stable", theme["text_muted"]
    favorable = (delta > 0) == (sens > 0)
    couleur = COULEUR_FAVORABLE if favorable else COULEUR_DEFAVORABLE
    signe = "+" if delta > 0 else "-"
    abs_str = fmt(abs(delta))
    # Pas de pourcentage sur une base negative (30/09/2026) : « -73,3 % »
    # pour un bilan passe de -9,86 € a -17,08 € ne se comprend pas.
    if base is not None and base > 1e-9:
        pct = abs(delta) / abs(base) * 100
        # « (+0,0 %) » n'apprend rien : pas de pourcentage arrondi a zero
        # (30/09/2026).
        if round(pct, 1) > 0:
            pct_str = f"{pct:.1f}".replace(".", ",")
            return f"{signe}{abs_str}  ({signe}{pct_str}\xa0%)", couleur
    return f"{signe}{abs_str}", couleur


def periode_precedente(period: str) -> str | None:
    """Cle de la meme periode un cran plus tot (meme mois l'an dernier...).

    Retourne None quand la comparaison n'a pas de sens : "Toute la periode"
    n'a pas d'annee precedente, et l'annee OA #1 n'a pas de #0.
    """
    if not period or period == PERIOD_ALL:
        return None
    if period.startswith("year-"):
        return f"year-{int(period.split('-')[1]) - 1}"
    if period.startswith("month-"):
        p = pd.Period(period.split("-", 1)[1], freq="M") - 12
        return f"month-{p.strftime('%Y-%m')}"
    if period.startswith("oa-"):
        n = int(period.split("-")[1])
        return f"oa-{n - 1}" if n > 1 else None
    return None


def libelle_periode(period: str) -> str:
    """Nom lisible d'une cle de periode : 'Fevrier 2026', 'Annee 2025'..."""
    if not period or period == PERIOD_ALL:
        return "Toute la période"
    if period.startswith("year-"):
        return f"Année {period.split('-')[1]}"
    if period.startswith("month-"):
        return label_mois_fr(pd.Period(period.split("-", 1)[1], freq="M"))
    if period.startswith("oa-"):
        return mot_annee("long", int(period.split("-")[1]))
    return period

def _pluriel(n: int, mot: str) -> str:
    """« 1 journée », « 1 062 valeurs » -- milliers separes comme fmt_eur."""
    return pluriel(n, mot)       # la regle commune, dans accords.py


# -----------------------------------------------------------------------------
# Les remarques sous le bilan financier
# -----------------------------------------------------------------------------
#
# Elles disaient chacune la verite, mais empilees elles formaient un pave de
# cinq lignes grises de meme poids, toutes commencant par un nombre de jours.
# Un utilisateur y a pris « 2 jour(s) sans releve de consommation » pour des
# jours sans injection (19/09/2026), et en a tire une conclusion fausse.
#
# Chaque remarque dit desormais DE QUOI elle parle avant de donner son
# chiffre, en deux ou trois mots ; le detail, lui, passe en infobulle. Fonction
# pure : elle se teste sans ouvrir de fenetre.

def _contrat_de_vente(acheteur: str) -> str:
    """« contrat EDF OA », « contrat avec Solaire Coop »."""
    return ("contrat EDF OA" if acheteur == "EDF OA"
            else f"contrat avec {acheteur}")


def _factures_de_vente(acheteur: str) -> str:
    """« factures EDF OA », « factures d'Energie Locale »."""
    if acheteur == "EDF OA":
        return "factures EDF OA"
    de = (f"d'{acheteur}" if acheteur[:1].upper() in "AEIOUYÉÈÊH"
          else f"de {acheteur}")
    return f"factures {de}"


def notes_donnees(df, jours_en_attente=(), start_oa=None,
                  acheteur: str = "EDF OA") -> list[tuple[str, str, str]]:
    """Les remarques a afficher sous le bilan : (titre, resume, infobulle).

    `acheteur` : a qui l'electricite est vendue. Les resumes le nomment ;
    ils disaient « EDF OA » a tous, meme a qui vend a un autre acheteur.

    start_oa sert a dire POURQUOI des journees ont une injection estimee : le
    plus souvent parce qu'elles precedent le contrat EDF OA, donc la mise en
    service du compteur de production. Sans cette precision, l'utilisateur
    voit un nombre de jours « sans releve » et le prend pour un defaut
    (19/09/2026) -- il demandait meme de ne plus les compter.
    """
    notes: list[tuple[str, str, str]] = []

    # La seule qui parle du present : elle passe devant.
    texte = phrase_en_attente(jours_en_attente)
    if texte:
        jours = list(jours_en_attente)
        resume = (f"la journée du {jours[0]:%d/%m/%Y} n'est pas encore comptée"
                  if len(jours) == 1
                  else f"{_pluriel(len(jours), 'journée')} pas encore comptées")
        notes.append(("Journée en attente" if len(jours) == 1
                      else "Journées en attente", resume, texte))

    def _compte(colonne: str) -> int:
        if colonne not in df.columns:
            return 0
        return int((df[colonne] > 0).sum())

    # Les journees dont l'injection est vraiment estimee : production connue
    # ET pas de releve. Une journee a production NULLE n'a rien a estimer --
    # estime_injection_manquante ne la touche pas -- et la compter gonflait le
    # nombre annonce. Un utilisateur a recompte a la main et trouve 23 jours
    # la ou l'application en annoncait 27 (19/09/2026).
    if "releve_incomplet" in df.columns:
        estimes = df["releve_incomplet"] > 0
        if "production_kwh" in df.columns:
            estimes = estimes & (df["production_kwh"] > 0)
        n = int(estimes.sum())
    else:
        estimes, n = None, 0
    # Injection jamais relevee nulle part : rien n'a pu etre estime, toute la
    # production compte en autoconsommation (estime_injection_manquante).
    sans_reference = (n and "injection_sans_reference" in df.columns
                      and bool((df.loc[estimes, "injection_sans_reference"]
                                > 0).all()))
    if sans_reference:
        notes.append((
            "Injection non relevée",
            f"{_pluriel(n, 'jour')} sans relevé d'injection",
            "Aucune de vos journées n'a de relevé d'injection : l'application "
            "ne peut pas savoir quelle part de votre production est partie "
            "au réseau. Elle la compte entière comme consommée chez vous : "
            "l'autoconsommation et les économies affichées sont donc un "
            "maximum.\n\n"
            "Importez l'injection relevée par Enedis pour des chiffres "
            "justes.",
        ))
    elif n:
        # Combien de ces journees precedent le contrat OA : c'est la cause la
        # plus frequente, et la seule qui ne se comblera jamais.
        avant = 0
        if start_oa is not None:
            avant = int((df.index[estimes] < pd.Timestamp(start_oa)).sum())
        if avant == n:
            resume = (f"{_pluriel(n, 'jour')} avant votre "
                      f"{_contrat_de_vente(acheteur)}")
        elif avant:
            resume = (f"{_pluriel(n, 'jour')} sans relevé Enedis, "
                      f"dont {avant} avant votre contrat")
        else:
            resume = f"{_pluriel(n, 'jour')} sans relevé Enedis"
        notes.append((
            "Injection estimée",
            resume,
            "Ces journées n'ont pas de relevé d'injection : elles sont "
            "antérieures à la mise en service de votre compteur de "
            "production, ou tombent pendant une panne.\n\n"
            "Leur injection et leur autoconsommation sont estimées d'après "
            "vos ratios mensuels observés.",
        ))

    n = _compte("injection_recalee")
    if n:
        notes.append((
            "Vente recalée",
            f"{_pluriel(n, 'jour')} ajustés sur vos "
            f"{_factures_de_vente(acheteur)}",
            "Le total vendu de chaque année OA est celui qui a été payé, au "
            "kWh près : c'est l'index du compteur qui fait foi.\n\n"
            "Le détail quotidien, lui, reste approché.",
        ))

    n = _compte("conso_recalee")
    if n:
        notes.append((
            "Achat au réseau arrondi",
            f"{_pluriel(n, 'jour')} saisis au kWh entier",
            "Ces journées ont été saisies sans décimales. Elles sont recalées "
            "sur le total de vos factures, qui est exact.\n\n"
            "Le total de la période est donc juste, le détail quotidien "
            "approché à environ 1\xa0kWh près.",
        ))

    n = _compte("conso_absente")
    if n:
        kwh = df.loc[df["conso_absente"] > 0, "soutirage_kwh"].sum()
        notes.append((
            "Achat au réseau manquant",
            f"{_pluriel(n, 'jour')} sans relevé exploitable ({fmt_kwh(kwh)})",
            "Données absentes chez Enedis, qui ne conserve que 36 mois "
            "glissants, ou valeurs interpolées pendant une panne du "
            "compteur.\n\n"
            "Si vous avez déclaré le total de la facture correspondante "
            "(Mes réglages, « Recalages sur mes factures »), il est réparti "
            "sur ces jours : le total de la période est juste, pas le détail "
            "quotidien. Sinon, ces jours comptent 0\xa0kWh acheté.",
        ))

    return notes


def phrase_en_attente(jours) -> str:
    """Ce que deviennent les journees mises de cote faute de releves reseau.

    L'onduleur donne la production du jour meme, Enedis publie conso et
    injection le lendemain : la derniere journee d'un fichier n'a souvent que
    sa production. Elle sort des calculs (voir calculations.jours_en_attente),
    donc il faut dire ou elle est passee -- sinon on la croit perdue, ce qui
    a ete la premiere reaction d'un utilisateur (19/09/2026).
    """
    jours = list(jours or [])
    if not jours:
        return ""
    dates = ", ".join(d.strftime("%d/%m/%Y") for d in jours)
    if len(jours) == 1:
        debut = f"La journée du {dates} n'est pas encore comptée"
        suite = "Elle s'ajoutera d'elle-même"
    else:
        debut = f"Les journées du {dates} ne sont pas encore comptées"
        suite = "Elles s'ajouteront d'elles-mêmes"
    return (f"{debut} : une journée n'est complète que le lendemain — le "
            "soleil doit avoir fini la sienne, et Enedis publie la "
            f"consommation et l'injection avec un jour de retard. {suite} au "
            "prochain import — rien n'est perdu.")


def journees_de_production(jours) -> str:
    """« 2 journées de production (du 01/05/2026 au 02/05/2026) », ou
    « 1 journée de production (le 01/05/2026) ».

    Une seule ecriture pour le Tableau de bord, la barre du bas et les autres
    pages : elles se contredisaient quand seule la production etait saisie
    (audit « nouvel utilisateur » du 11/11/2026, N15)."""
    jours = sorted(jours)
    if len(jours) == 1:
        return f"1 journée de production (le {jours[0]:%d/%m/%Y})"
    return (f"{_pluriel(len(jours), 'journée')} de production "
            f"(du {jours[0]:%d/%m/%Y} au {jours[-1]:%d/%m/%Y})")


def resume_import(valeurs: dict[str, str]) -> str:
    """Les kWh d'une colonne importee, a comparer a sa facture : « total
    20,6 kWh, soit 6,9 kWh par jour en moyenne (de 5,2 a 8,1 kWh) ».

    Audit « nouvel utilisateur » du 11/11/2026 (N19) : « 3 jours lus,
    3 nouveaux » ne donnait aucun chiffre ; des euros pris pour des kWh, ou
    des Wh, passaient sans se voir avant « Appliquer l'import ».
    Vide si aucune valeur ne se lit comme un nombre."""
    nombres = []
    for texte in valeurs.values():
        try:
            nombres.append(float(str(texte).replace(",", ".")))
        except ValueError:
            continue    # case illisible : elle ne compte pas dans le resume
    if not nombres:
        return ""
    total = f"total {fmt_kwh_seul(sum(nombres))}"
    if len(nombres) == 1:
        return total

    def un_chiffre(x: float) -> str:
        return f"{x:,.1f}".replace(",", ESPACE).replace(".", ",")

    return (f"{total}, soit {un_chiffre(sum(nombres) / len(nombres))}{ESPACE}"
            f"kWh par jour en moyenne (de {un_chiffre(min(nombres))} à "
            f"{un_chiffre(max(nombres))}{ESPACE}kWh)")


def phrase_import(nouveaux: int, remplaces: int, jours: int) -> str:
    """Ce que l'import va changer, en une phrase, avant le detail chiffre.

    Un utilisateur a lu « 0 nouveau(x) » dans le detail et conclu que son
    import ne faisait rien, alors qu'il corrigeait plus de mille valeurs
    (18/09/2026). Le detail par colonne reste ; cette phrase le precede et
    dit lequel des quatre nombres compte.
    """
    if not nouveaux and not remplaces:
        return (f"Rien à changer : les {jours} jours de ce fichier sont "
                "déjà dans vos relevés, avec les mêmes valeurs.")
    if not remplaces:
        return f"{_pluriel(nouveaux, 'journée')} va être ajoutée." if nouveaux == 1 \
            else f"{_pluriel(nouveaux, 'journée')} vont être ajoutées."
    if not nouveaux:
        debut = (f"{_pluriel(remplaces, 'valeur')} va être corrigée."
                 if remplaces == 1
                 else f"{_pluriel(remplaces, 'valeur')} vont être corrigées.")
        return (debut + " Aucune journée nouvelle : ces dates sont déjà dans "
                "vos relevés.")
    return (f"{_pluriel(nouveaux, 'journée')} vont être ajoutées, et "
            f"{_pluriel(remplaces, 'valeur')} corrigées.")

