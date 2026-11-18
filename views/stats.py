"""Vue Statistiques : comparaison annuelle, rendement specifique."""
from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolTip

import pannes
from gui_theme import CHART_COLORS as CC
from gui_theme import mpl_style
from gui_widgets import Card, KpiCard, MplCanvas, SectionTitle, grid_row
from views._base import BaseView
from views._helpers import (
    MOIS_FR,
    annee_de_periode,
    chiffres_sur_barres,
    periode_annuelle,
)


def milliers(valeur: float) -> str:
    """« 1 181 » et non « 1181 » : les milliers separes, comme partout
    ailleurs (relecture du 01/10/2026)."""
    return f"{valeur:,.0f}".replace(",", "\xa0")


# Graduations des axes en kWh : « 8 000 » et non « 8000 ».
AXE_MILLIERS = FuncFormatter(lambda valeur, _pos: milliers(valeur))


def bulle_autres_annees(autres: pd.DataFrame, mois: int) -> str:
    """Le texte de la zone grise pour un mois : elle n'a pas de chiffre
    ecrit, l'infobulle les donne (charte, relecture du 16/10/2026). `autres` :
    une colonne par annee, une ligne par mois."""
    valeurs = autres.loc[mois].dropna()
    if valeurs.empty:
        return ""
    nom = MOIS_FR[mois - 1].capitalize()
    if len(valeurs) == 1:
        return f"{nom}, autre année : {milliers(valeurs.iloc[0])}\xa0kWh"
    return (f"{nom}, autres années : plus basse {milliers(valeurs.min())}\xa0kWh"
            f" — moyenne {milliers(valeurs.mean())}\xa0kWh"
            f" — plus haute {milliers(valeurs.max())}\xa0kWh")


def brancher_survol(canvas: MplCanvas, ax, autres: pd.DataFrame) -> None:
    """Au survol du graphique, l'infobulle du mois le plus proche."""
    def survol(event) -> None:
        texte = ""
        if event.inaxes is ax and event.xdata is not None:
            texte = bulle_autres_annees(
                autres, min(12, max(1, round(event.xdata))))
        if texte == canvas.toolTip():
            return
        canvas.setToolTip(texte)
        # setToolTip seul n'attend pas : Qt ne changerait la bulle qu'apres
        # une pause de la souris, sur un autre mois que celui affiche.
        if texte:
            QToolTip.showText(QCursor.pos(), texte, canvas)
        else:
            QToolTip.hideText()
    canvas.mpl_connect("motion_notify_event", survol)


class StatsView(BaseView):
    # Le selecteur choisit l'annee mise en avant dans « Production mensuelle »
    # (16/10/2026) ; le reste de la page compare toujours toutes les annees.
    utilise_periode = True
    selecteur_annuel = True  # un mois n'a aucun sens ici : menu des mois masque

    def populate(self, period: str) -> None:
        df = self.data.df
        if df.empty:
            self.layout_inner.addWidget(self._empty_card("Aucune donnée."))
            return

        yearly = df.groupby(df.index.year).agg({
            "production_kwh": "sum",
            "autoconsommation_kwh": "sum",
            "injection_kwh": "sum",
            "soutirage_kwh": "sum",
        })

        # Annees partielles (installation en cours d'annee, annee en cours) :
        # signalees partout et exclues de la moyenne de rendement, sinon
        # elles tirent les comparaisons vers le bas.
        debut, fin = df.index.min(), df.index.max()
        partielles = {
            int(y) for y in yearly.index
            if debut > pd.Timestamp(int(y), 1, 1) or fin < pd.Timestamp(int(y), 12, 31)
        }
        # Une journee sans releve de production compte 0 kWh : son annee est
        # partielle elle aussi, et la tuile dit combien de jours manquent
        # (audit du 03/11/2026, reste sur le rendement : 2025 sans le 15/02
        # passait pour complete et tirait la moyenne vers le bas).
        if "production_absente" in df.columns:
            absents = (df["production_absente"] > 0).groupby(df.index.year).sum()
        else:
            absents = pd.Series(dtype=int)
        sans_releve = {int(y): int(n) for y, n in absents.items() if n > 0}
        partielles |= set(sans_releve)

        # L'annee que montre le selecteur, meme venu de « Toute la période » ou
        # d'une annee OA : c'est celle que la page doit mettre en avant.
        choisie = annee_de_periode(periode_annuelle(df, period))

        self.layout_inner.addWidget(SectionTitle("Comparaison annuelle"))

        graphs = QHBoxLayout()
        graphs.setSpacing(14)
        graphs.addWidget(self._yearly_bars(yearly, partielles))
        graphs.addWidget(self._monthly_lines(df, choisie))
        self.layout_inner.addLayout(graphs)

        p_crete = self.data.cfg["installation"]["puissance_kwc"]
        rendement = (yearly["production_kwh"] / p_crete)
        completes = [y for y in rendement.index if int(y) not in partielles]
        if completes:
            moyenne = rendement.loc[completes].mean()
            texte_moyenne = (f"moyenne des années complètes : "
                             f"{milliers(int(moyenne))}\xa0kWh/kWc/an")
        else:
            texte_moyenne = "aucune année complète pour calculer une moyenne"

        self.layout_inner.addWidget(SectionTitle(
            # Une seule ecriture de l'unite sur la page (01/10/2026).
            "Rendement spécifique (kWh/kWc/an)",
            f"Référence France : 900 à 1\xa0200\xa0kWh/kWc/an — {texte_moyenne}",
        ))
        cards = []
        # L'annee du selecteur ressort : trait orange ET mention ecrite, la
        # couleur ne portant jamais seule le sens (relecture du 16/10/2026).
        # L'annee la plus recente en premier (10/10/2026), comme les tableaux.
        for y, v in reversed(list(rendement.items())):
            mention = " — année choisie" if int(y) == choisie else ""
            if int(y) in partielles:
                g = df[df.index.year == int(y)]
                manque = sans_releve.get(int(y), 0)
                jours_manquants = (
                    f" — {manque}\xa0jour{'s' if manque > 1 else ''} sans relevé"
                    if manque else "")
                cards.append(KpiCard(
                    f"Année {int(y)} — partielle", milliers(int(v)),
                    f"kWh/kWc — du {g.index.min().strftime('%d/%m')} "
                    f"au {g.index.max().strftime('%d/%m')}{jours_manquants}"
                    f" — hors moyenne{mention}",
                    "warm" if mention else "neutral"))
            else:
                cards.append(KpiCard(
                    f"Année {int(y)}", milliers(int(v)),
                    f"kWh/kWc/an{mention}",
                    "warm" if mention else "primary"))
        # Toutes les tuiles de la meme largeur : les annees partielles, au
        # sous-titre plus long, prenaient plus de place et attiraient l'oeil
        # (01/10/2026). Leur sous-titre passe a la ligne.
        for carte in cards:
            carte.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            carte.sub.setWordWrap(True)
        # Jusqu'a six annees par ligne : par quatre, la cinquieme restait
        # seule, etiree sur toute la largeur (audit du 14/09/2026).
        for i in range(0, len(cards), 6):
            self.layout_inner.addLayout(grid_row(cards[i:i+6]))
        # Baisse lente des meilleures journees (cahier « pannes et baisses »
        # du 03/11/2026) : une ligne d'information, pas une alerte.
        baisse = getattr(self.data, "baisse_lente", None)
        if baisse:
            note = QLabel(baisse)
            note.setObjectName("SectionSub")
            note.setWordWrap(True)
            self.layout_inner.addWidget(note)
        self.layout_inner.addStretch(1)

    def _yearly_bars(self, yearly: pd.DataFrame, partielles: set[int]) -> QFrame:
        # Titre dans le bandeau de la carte, comme dans Pecule (29/09/2026).
        # « Énergie » : le graphique montre quatre grandeurs, pas la seule
        # production (30/09/2026).
        card = Card(titre="Énergie par année civile")
        v = card.corps
        v.setContentsMargins(16, 10, 16, 14)
        canvas = MplCanvas(width=5, height=3.2, dpi=100)
        canvas.apply_theme(mpl_style(self.theme))
        ax = canvas.fig.add_subplot(111)
        xs = np.arange(len(yearly.index))
        w = 0.2
        # Libelles en clair, comme les en-tetes des Releves journaliers.
        b1 = ax.bar(xs - 1.5*w, yearly["production_kwh"], w,
                    label="Production", color=CC["production"])
        b2 = ax.bar(xs - 0.5*w, yearly["autoconsommation_kwh"], w,
                    label="Autoconsommation", color=CC["autoconso"])
        b3 = ax.bar(xs + 0.5*w, yearly["injection_kwh"], w,
                    label="Injection", color=CC["injection"])
        b4 = ax.bar(xs + 1.5*w, yearly["soutirage_kwh"], w,
                    label="Achat au réseau", color=CC["soutirage"])
        # Annee partielle : tracee mais hachuree, comme dans les Annees OA
        # (charte, audit du 08/10/2026 : seule sa mention le disait).
        for serie in (b1, b2, b3, b4):
            for barre, annee in zip(serie, yearly.index, strict=True):
                if int(annee) in partielles:
                    barre.set_hatch("///")
                    barre.set_alpha(0.55)
        # Le chiffre de chaque barre (demande du 15/09/2026).
        chiffres_sur_barres(ax, [b1, b2, b3, b4])
        ax.set_xticks(xs)
        ax.set_xticklabels([f"{y}\n(partielle)" if int(y) in partielles else str(y)
                            for y in yearly.index])
        ax.set_ylabel("kWh")
        ax.yaxis.set_major_formatter(AXE_MILLIERS)
        # Legende au-dessus du trace : dedans, elle recouvrait le haut des
        # barres de production, les plus hautes.
        # Deux par ligne : en clair, les quatre libelles ne tiennent pas sur
        # une seule (« Achetee » sortait coupe).
        # Carres pleins : pris sur les barres, ils seraient hachures quand la
        # premiere annee est partielle.
        ax.legend(handles=[Patch(color=CC[cle], label=nom) for cle, nom in (
                      ("production", "Production"),
                      ("autoconso", "Autoconsommation"),
                      ("injection", "Injection"),
                      ("soutirage", "Achat au réseau"))],
                  loc="lower center", bbox_to_anchor=(0.5, 1.0),
                  frameon=False, ncol=2)
        canvas.fig.tight_layout()
        v.addWidget(canvas)
        return card

    def _monthly_lines(self, df: pd.DataFrame,
                       annee: int | None = None) -> QFrame:
        """`annee` : l'annee choisie au selecteur ; None (toute la periode,
        annee OA), ou une annee sans releve : la plus recente."""
        # Titre dans le bandeau de la carte, comme dans Pecule (29/09/2026).
        card = Card(titre="Production mensuelle, année par année")
        v = card.corps
        v.setContentsMargins(16, 10, 16, 14)
        df_m = df.copy()
        df_m["mois"] = df_m.index.month
        df_m["annee"] = df_m.index.year
        pivot = df_m.pivot_table(values="production_kwh", index="mois",
                                  columns="annee", aggfunc="sum")
        # Un mois incomplet (mise en service, mois en cours) n'est pas trace :
        # avril 2022, deux jours de releves, tirait la courbe vers zero
        # (01/10/2026). Un mois compte s'il a un releve chaque jour : une
        # journee sans releve de production n'en est pas un, meme si elle a
        # une ligne (audit du 03/11/2026 : fevrier passait pour complet).
        jours = pannes.jours_releves_par_mois(df_m)
        incomplets = False
        for (an, mois), nombre in jours.items():
            if nombre < pd.Period(year=int(an), month=int(mois),
                                  freq="M").days_in_month:
                pivot.loc[mois, an] = np.nan
                incomplets = True
        if pivot.isna().all().all():
            # Aucun mois complet : un graphique vide, sa legende et un axe
            # « 0, 0, −0 » n'apprenaient rien (audit du 04/10/2026).
            note = QLabel("La production mensuelle s'affichera ici dès votre "
                          "premier mois complet de relevés.")
            note.setObjectName("SectionSub")
            note.setWordWrap(True)
            v.addWidget(note)
            return card
        # Les douze mois, meme sans releve : la moyenne et la zone grise
        # s'interrompent la ou il n'y a rien a comparer.
        pivot = pivot.reindex(range(1, 13))
        canvas = MplCanvas(width=5, height=3.2, dpi=100)
        canvas.apply_theme(mpl_style(self.theme))
        ax = canvas.fig.add_subplot(111)
        # Cinq courbes de couleurs superposees faisaient brouillon (avis de
        # l'auteur du 16/10/2026). L'annee la plus recente ressort en jaune,
        # avec son chiffre a chaque mois ; les autres sont resumees par leur
        # moyenne et une zone grise de la plus basse a la plus haute. Le
        # graphique reste lisible quel que soit le nombre d'annees.
        # Annee mise en avant : la plus recente qui a un mois complet (le
        # 5 janvier, la nouvelle annee n'en a pas encore).
        avec_mois = [col for col in pivot.columns if pivot[col].notna().any()]
        if annee not in pivot.columns:
            annee = max(avec_mois)
        # Annee choisie sans aucun mois complet (le 5 janvier) : pas de courbe
        # jaune vide sans un mot, ni une autre annee a sa place ; une phrase
        # le dit, et les autres annees restent tracees.
        sans_mois_complet = annee not in avec_mois
        # Les autres annees qui ont au moins un mois complet (pas l'annee
        # nouvelle, vide, de l'exemple ci-dessus).
        autres = pivot.drop(columns=annee).dropna(axis=1, how="all")
        gris = self.theme["text_muted"]
        if not autres.empty:
            # Zone grise : sans chiffre, elle n'a pas a tenir 3 pour 1 ; la
            # moyenne en tirets, elle, se lit (gris des textes discrets).
            ax.fill_between(pivot.index, autres.min(axis=1),
                            autres.max(axis=1), color=gris, alpha=0.22,
                            lw=0, label="Écart des autres années")
            ax.plot(pivot.index, autres.mean(axis=1), color=gris, lw=1.6,
                    # Sans fourchette d'annees : « Moyenne 2022 a 2026 »,
                    # 2024 choisie, la laissait croire comptee (revue du
                    # 16/10/2026).
                    ls="--", label="Moyenne des autres années")
        serie = pivot[annee]
        if not sans_mois_complet:
            ax.plot(pivot.index, serie, color=CC["production"], lw=3,
                    marker="o", ms=6, label=str(int(annee)), zorder=3)
        # Le chiffre de chaque mois : le jaune seul ne tient pas 3 pour 1 sur
        # l'ivoire (charte : une courbe pale porte sa valeur ecrite).
        for mois, valeur in serie.dropna().items():
            ax.annotate(milliers(valeur), (mois, valeur), xytext=(0, 8),
                        textcoords="offset points", ha="center", fontsize=8,
                        color=self.theme["text_primary"], zorder=4,
                        # Un fond de la couleur de la carte : les tirets de la
                        # moyenne barraient certains chiffres.
                        bbox=dict(boxstyle="square,pad=0.1", lw=0,
                                  facecolor=self.theme["bg_carte"],
                                  alpha=0.85))
        # De la place au-dessus du point le plus haut pour son chiffre.
        haut = np.nanmax(pivot.to_numpy())
        ax.set_ylim(0, haut * 1.15)
        ax.set_xticks(range(1, 13))
        # Les mois comme sur les autres pages (« janv. », « sept. »).
        ax.set_xticklabels(["janv.", "févr.", "mars", "avr.", "mai", "juin",
                            "juil.", "août", "sept.", "oct.", "nov.", "déc."],
                           fontsize=8)
        # « kWh », comme l'axe du graphique voisin ; le titre de la carte dit
        # deja qu'il s'agit de production.
        ax.set_ylabel("kWh")
        ax.yaxis.set_major_formatter(AXE_MILLIERS)
        # Legende au-dessus du trace : en haut a droite, elle recouvrait les
        # points d'aout et de septembre (audit du 14/09/2026).
        # L'annee en premier, puis ce qui la compare. Une seule colonne : sur
        # deux, « Écart des autres années » sortait du graphique a 1 280 px
        # (473 px de large, 16/10/2026).
        poignees, libelles = ax.get_legend_handles_labels()
        ordre = list(reversed(range(len(poignees))))
        ax.legend([poignees[i] for i in ordre], [libelles[i] for i in ordre],
                  loc="lower center", bbox_to_anchor=(0.5, 1.0),
                  frameon=False, ncol=1)
        canvas.fig.tight_layout()
        v.addWidget(canvas)
        if not autres.empty:
            brancher_survol(canvas, ax, autres)
        if sans_mois_complet:
            note = QLabel(f"{int(annee)} n'a pas encore de mois complet : "
                          "seules les autres années sont tracées.")
            note.setObjectName("SectionSub")
            note.setWordWrap(True)
            v.addWidget(note)
        # Ce que montre le graphique, en mots (relecture du 16/10/2026).
        phrases = []
        if not sans_mois_complet:
            phrases.append(f"En jaune : {int(annee)}, l'année choisie en haut "
                           "de la page.")
        if not autres.empty:
            phrases.append("Moyenne et zone grise : les autres années, mois "
                           "complets seulement. Survolez le graphique pour "
                           "lire leurs chiffres.")
        if phrases:
            note = QLabel(" ".join(phrases))
            note.setObjectName("SectionSub")
            note.setWordWrap(True)
            v.addWidget(note)
        if incomplets:
            note = QLabel("Les mois incomplets (mise en service, mois en "
                          "cours, jour sans relevé) ne sont pas tracés.")
            note.setObjectName("SectionSub")
            note.setWordWrap(True)
            v.addWidget(note)
        return card
