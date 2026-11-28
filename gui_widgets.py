"""
Composants PySide6 reutilisables pour l'appli desktop PV.
"""

from __future__ import annotations

import re
from typing import Iterable

import matplotlib
from PySide6.QtCore import QEvent, QObject, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QSizePolicy,
    QTableWidget,
    QVBoxLayout,
    QWidget,
)

matplotlib.use("QtAgg")
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure

from gui_theme import adoucir

# ----------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------

# Les unites qu'une mise en capitales ne doit pas toucher : « KWH » ne veut
# rien dire, le k de kilo s'ecrit en minuscule.
_UNITES = re.compile(r"(€/kWh|kWh/kWc/an|kWh/kWc|kWh|MWh|kWc|Wh|kW)")


def capitales(texte: str) -> str:
    """Le texte en capitales, unites epargnees (30/09/2026) :
    « Rendement spécifique (kWh / kWc / an) » donne
    « RENDEMENT SPÉCIFIQUE (kWh / kWc / AN) », et non « (KWH / KWC / AN) »."""
    return "".join(morceau if _UNITES.fullmatch(morceau) else morceau.upper()
                   for morceau in _UNITES.split(texte))


def demander_enregistrement(parent, titre: str, message: str):
    """Alerte « saisie non enregistree » : Enregistrer / Ne pas enregistrer /
    Annuler, Annuler par defaut (charte). Rend QMessageBox.Save, Discard ou
    Cancel.

    La traduction de Qt ecrivait « Ne pas tenir compte » sur le bouton du
    milieu, moins clair (30/09/2026) : on le renomme."""
    boite = QMessageBox(QMessageBox.Question, titre, message,
                        QMessageBox.Save | QMessageBox.Discard
                        | QMessageBox.Cancel, parent)
    boite.button(QMessageBox.Discard).setText("Ne pas enregistrer")
    boite.setDefaultButton(QMessageBox.Cancel)
    reponse = boite.exec()
    return QMessageBox.StandardButton(reponse)


def confirmer(parent, titre: str, message: str, action: str, *,
              annuler_par_defaut: bool = True,
              avertissement: bool = False) -> bool:
    """Demande une confirmation avec un bouton qui dit l'action (« Appliquer
    l'import ») et « Annuler », au lieu de « Oui / Non » (charte, 30/09/2026).

    Rend True si l'action est choisie. `annuler_par_defaut` : un Entree
    machinal ne fait rien. `avertissement` : panneau d'avertissement, pour
    ce qui peut faire perdre des donnees."""
    boite = QMessageBox(parent)
    boite.setIcon(QMessageBox.Warning if avertissement
                  else QMessageBox.Question)
    boite.setWindowTitle(titre)
    boite.setText(message)
    bouton_action = boite.addButton(action, QMessageBox.AcceptRole)
    bouton_annuler = boite.addButton("Annuler", QMessageBox.RejectRole)
    boite.setDefaultButton(bouton_annuler if annuler_par_defaut
                           else bouton_action)
    boite.setEscapeButton(bouton_annuler)
    boite.exec()
    return boite.clickedButton() is bouton_action


def choisir(parent, titre: str, message: str, actions: list[str], *,
            defaut: int | None = None,
            avertissement: bool = False) -> int | None:
    """Comme confirmer, avec plusieurs actions nommees, plus « Annuler ».

    Rend le numero (a partir de 0) de l'action choisie, ou None pour
    « Annuler », la touche Echap ou la croix. `defaut` : numero de l'action
    proposee d'office ; None = « Annuler »."""
    boite = QMessageBox(parent)
    boite.setIcon(QMessageBox.Warning if avertissement
                  else QMessageBox.Question)
    boite.setWindowTitle(titre)
    boite.setText(message)
    boutons = [boite.addButton(a, QMessageBox.AcceptRole) for a in actions]
    bouton_annuler = boite.addButton("Annuler", QMessageBox.RejectRole)
    boite.setDefaultButton(bouton_annuler if defaut is None
                           else boutons[defaut])
    boite.setEscapeButton(bouton_annuler)
    boite.exec()
    clique = boite.clickedButton()
    for i, bouton in enumerate(boutons):
        if clique is bouton:
            return i
    return None


def _apply_props(widget: QWidget, **props) -> None:
    for k, v in props.items():
        widget.setProperty(k, v)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def police_tabulaire(taille_pt: int = 10, gras: bool = False) -> QFont:
    """Police dont tous les chiffres ont la meme largeur.

    Sans ca, un "1" est plus etroit qu'un "8" : dans une colonne de nombres
    alignes a droite, les virgules ne tombent pas les unes sous les autres et
    la colonne parait de travers. "tnum" est la fonctionnalite OpenType qui
    force cette largeur fixe (l'equivalent du font-feature-settings du web).
    """
    f = QFont("Segoe UI")
    f.setStyleHint(QFont.SansSerif)
    f.setPointSize(taille_pt)
    f.setBold(gras)
    # setFeature n'existe qu'a partir de Qt 6.7 et attend un QFont.Tag ; sans
    # lui l'affichage reste correct, seulement un peu moins bien aligne.
    if hasattr(f, "setFeature") and hasattr(QFont, "Tag"):
        f.setFeature(QFont.Tag.fromString("tnum"), 1)
    return f


# ----------------------------------------------------------------------
# Cartes
# ----------------------------------------------------------------------

class KpiCard(QFrame):
    """Carte KPI : libelle, grande valeur, sous-texte.
    Variant : credit/debit/primary/warm/info/neutral.

    `aide` : texte d'infobulle, pour ce qu'un sous-titre de trois mots ne peut
    pas dire. Une carte sans infobulle se comporte comme avant.

    `value_color` : couleur du chiffre (un bilan vert ou rouge selon son
    signe) ; sans elle, le chiffre reste a l'encre.
    """

    def __init__(self, label: str, value: str, sub: str = "", variant: str = "neutral",
                 parent: QWidget | None = None, aide: str = "",
                 value_color: str | None = None):
        super().__init__(parent)
        self.setObjectName("KpiCard")
        if aide:
            self.setToolTip(aide)
        _apply_props(self, role="kpi", variant=variant)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(90)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(4)

        self.label = QLabel(capitales(label))
        self.label.setObjectName("KpiLabel")
        self.value = QLabel(value)
        self.value.setObjectName("KpiValue")
        if value_color:
            self.value.setStyleSheet(f"color: {value_color};")
        self.sub = QLabel(sub)
        self.sub.setObjectName("KpiSub")
        self.sub.setVisible(bool(sub))

        layout.addWidget(self.label)
        layout.addWidget(self.value)
        layout.addWidget(self.sub)
        layout.addStretch(1)


class AccountCard(QFrame):
    """Carte d'un poste financier : emoji et nom, precision, montant, detail.

    Allure des tuiles chiffrees de la charte (29/09/2026) : trait de couleur
    de 3 px en haut (`variant` : credit ou debit), titre en petites capitales
    precede de son emoji. La pastille coloree autour de l'emoji est partie :
    ses tons pastel n'etaient pas dans la palette commune.
    """

    def __init__(self, name: str, type_label: str, balance: str, trend: str,
                 trend_color: str, icon_text: str, variant: str = "neutral",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("AccountCard")
        _apply_props(self, role="account", variant=variant)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(140)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(4)

        name_l = QLabel(f"{icon_text} {capitales(name)}")
        name_l.setObjectName("AccountName")
        type_l = QLabel(type_label)
        type_l.setObjectName("AccountType")
        type_l.setWordWrap(True)
        outer.addWidget(name_l)
        outer.addWidget(type_l)

        bal = QLabel(balance)
        bal.setObjectName("AccountBalance")
        bal.setStyleSheet(f"color: {trend_color}; background: transparent;")
        outer.addWidget(bal)

        trend_l = QLabel(trend)
        trend_l.setObjectName("AccountTrend")
        outer.addWidget(trend_l)
        outer.addStretch(1)


class Card(QFrame):
    """Carte conteneur generique.

    Sans titre : posez un layout dedans, comme avant.

    Avec `titre` (29/09/2026) : la carte s'ouvre par le bandeau bleute des
    cartes de Pecule (QLabel#CardHeader, style dans gui_theme.py), bord a
    bord ; le contenu se range dans `carte.corps`, dont on peut regler les
    marges. `sous_titre`, s'il y en a un, est la premiere ligne du corps.
    """

    def __init__(self, parent: QWidget | None = None, titre: str = "",
                 sous_titre: str = ""):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setProperty("class", "Card")
        self.entete: QLabel | None = None
        self.corps: QVBoxLayout | None = None
        if not titre:
            return
        exterieur = QVBoxLayout(self)
        exterieur.setContentsMargins(0, 0, 0, 0)
        exterieur.setSpacing(0)
        self.entete = QLabel(capitales(titre))
        self.entete.setObjectName("CardHeader")
        # Le bandeau garde sa hauteur quand la carte s'etire (comme dans
        # Recharges VE, composants.carte).
        self.entete.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        exterieur.addWidget(self.entete)
        self.corps = QVBoxLayout()
        self.corps.setContentsMargins(16, 12, 16, 14)
        self.corps.setSpacing(6)
        exterieur.addLayout(self.corps, 1)
        if sous_titre:
            sous = QLabel(sous_titre)
            sous.setObjectName("SectionSub")
            sous.setWordWrap(True)
            self.corps.addWidget(sous)


class SectionTitle(QWidget):
    """Petit bandeau 'TITRE' + sous-texte optionnel.

    Sans titre (« ») : la phrase d'explication seule. Sert quand le titre
    redirait celui de la page (relecture du 30/09/2026).
    """

    def __init__(self, title: str, sub: str = "", parent: QWidget | None = None):
        super().__init__(parent)
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 4, 0, 8)
        v.setSpacing(2)
        if title:
            t = QLabel(capitales(title))
            t.setObjectName("SectionTitle")
            v.addWidget(t)
        if sub:
            s = QLabel(sub)
            s.setObjectName("SectionSub")
            # La phrase passe a la ligne : sur une seule, une phrase un peu
            # longue elargissait la page au-dela de la fenetre (30/09/2026).
            s.setWordWrap(True)
            v.addWidget(s)


class Tag(QLabel):
    """Petit badge texte coloré."""

    def __init__(self, text: str, variant: str = "info", parent: QWidget | None = None):
        super().__init__(text, parent)
        _apply_props(self, role="tag", variant=variant)
        self.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)


class BarMeter(QWidget):
    """Barre horizontale fine, dessinee a la main.

    Pourquoi pas matplotlib : une barre de proportion n'est pas un graphique.
    Un QWidget qui se peint lui-meme tient en trente lignes, s'affiche
    instantanement et suit la largeur de sa carte, la ou une figure
    matplotlib apporterait des axes, des marges et un temps de rendu pour
    dessiner... un rectangle.

    `ratio` est borne a [0, 1] : un taux superieur a 100 % remplirait la barre
    au-dela de sa propre largeur.
    """

    def __init__(self, ratio: float, color: str, track_color: str,
                 hauteur: int = 8, parent: QWidget | None = None):
        super().__init__(parent)
        self.ratio = max(0.0, min(1.0, float(ratio)))
        self.color = QColor(color)
        self.track_color = QColor(track_color)
        self.setFixedHeight(hauteur)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, event) -> None:  # noqa: N802 (nom impose par Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        h = float(self.height())
        rayon = h / 2.0  # coins entierement arrondis : 4 px si la barre fait 8 px

        # Rail de fond : rappelle l'echelle, donc ce qui reste a atteindre.
        p.setBrush(self.track_color)
        p.drawRoundedRect(QRectF(0, 0, float(self.width()), h), rayon, rayon)

        # Partie remplie. En dessous de la hauteur de la barre, un rectangle
        # arrondi devient une pastille illisible : on impose ce minimum.
        largeur = self.ratio * float(self.width())
        if largeur > 0:
            p.setBrush(self.color)
            p.drawRoundedRect(QRectF(0, 0, max(largeur, h), h), rayon, rayon)
        p.end()


def _luminance(couleur: QColor) -> float:
    """Luminance relative d'une couleur (formule WCAG), de 0 (noir) a 1."""
    canaux = []
    for c in (couleur.redF(), couleur.greenF(), couleur.blueF()):
        canaux.append(c / 12.92 if c <= 0.03928
                      else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = canaux
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _texte_lisible_sur(fond: QColor) -> QColor:
    """Noir ou blanc : celui des deux qui contraste le plus avec le fond.

    On compare le vrai rapport de contraste (29/09/2026). L'ancienne regle
    estimait seulement si le fond etait « clair » et ecrivait en blanc sur le
    vert, le bleu et l'orange des graphiques : 3,4 a 3,9 pour 1, sous le
    minimum de 4,5. Le noir y fait plus de 5.
    """
    l_fond = _luminance(fond)
    contraste_noir = (l_fond + 0.05) / 0.05          # noir : luminance 0
    contraste_blanc = 1.05 / (l_fond + 0.05)         # blanc : luminance 1
    return QColor("#000000") if contraste_noir >= contraste_blanc \
        else QColor("#ffffff")


class Jauge(QWidget):
    """Jauge ronde : un anneau rempli selon `ratio`, le pourcentage au centre.

    Dessinee a la main, comme BarMeter : un anneau n'est pas un graphique, et
    matplotlib apporterait axes et marges pour un simple arc de cercle.
    """

    def __init__(self, ratio: float, color: str, track_color: str,
                 text_color: str, legende: str = "", cote: int = 124,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.ratio = max(0.0, min(1.0, float(ratio)))
        self.color = QColor(color)
        self.track_color = QColor(track_color)
        self.text_color = QColor(text_color)
        self.legende = legende
        self.setFixedSize(cote, cote)

    def paintEvent(self, event) -> None:  # noqa: N802 (nom impose par Qt)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        epaisseur = 12.0
        marge = epaisseur / 2 + 1
        zone = QRectF(marge, marge, self.width() - 2 * marge,
                      self.height() - 2 * marge)
        stylo = QPen(self.track_color, epaisseur)
        p.setPen(stylo)
        p.drawArc(zone, 0, 360 * 16)
        if self.ratio > 0:
            stylo = QPen(self.color, epaisseur)
            stylo.setCapStyle(Qt.RoundCap)
            p.setPen(stylo)
            # Qt compte les angles en seiziemes de degre, depuis 3 h, dans le
            # sens inverse des aiguilles : on part de midi et on tourne a droite.
            p.drawArc(zone, 90 * 16, int(-self.ratio * 360 * 16))
        # Le pourcentage, puis sa legende juste dessous.
        p.setPen(self.text_color)
        f = police_tabulaire(gras=True)
        f.setPixelSize(26)
        p.setFont(f)
        haut = QRectF(0, self.height() / 2 - 22, self.width(), 30)
        p.drawText(haut, Qt.AlignCenter, f"{round(self.ratio * 100)}\xa0%")
        if self.legende:
            f = QFont()
            f.setPixelSize(11)
            p.setFont(f)
            bas = QRectF(0, self.height() / 2 + 8, self.width(), 18)
            p.drawText(bas, Qt.AlignCenter, self.legende)
        p.end()


class BarreRepartition(QWidget):
    """Barre horizontale en plusieurs segments proportionnels, chacun portant
    son libelle. `segments` : liste de (libelle, valeur, couleur).

    Le libelle peut etre un texte, ou une liste de textes du plus long au plus
    court : la barre ecrit le plus long qui tient dans le segment (fenetre en
    moitie d'ecran, petit segment). Si aucun ne tient, le segment se tait : le
    detail reste lisible dans la ligne de legende que la vue place dessous.
    """

    ECART = 2  # pixels entre deux segments, couleur du fond
    MARGE = 10  # pixels de marge a gauche et a droite du texte

    def __init__(self, segments: list[tuple[str | list[str], float, str]],
                 hauteur: int = 28, parent: QWidget | None = None):
        super().__init__(parent)
        # Chaque libelle devient un tuple de variantes, meme s'il n'y en a qu'une
        self.segments = [
            ((lib,) if isinstance(lib, str) else tuple(lib),
             max(0.0, float(v)), QColor(c))
            for lib, v, c in segments]
        self.setFixedHeight(hauteur)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    @staticmethod
    def _police() -> QFont:
        f = QFont()
        f.setPixelSize(12)
        f.setBold(True)
        return f

    def _geometrie(self) -> list[tuple[float, float, str, QColor]]:
        """Pour chaque segment non vide : position, largeur, texte choisi
        (vide si rien ne tient) et couleur."""
        total = sum(v for _, v, _ in self.segments)
        if total <= 0:
            return []
        mesure = QFontMetrics(self._police())
        visibles = [s for s in self.segments if s[1] > 0]
        utile = float(self.width()) - self.ECART * (len(visibles) - 1)
        x = 0.0
        resultat = []
        for libelles, v, couleur in visibles:
            largeur = utile * v / total
            place = largeur - 2 * self.MARGE
            # Le plus long des libelles qui tient, sinon rien
            texte = next((lib for lib in libelles
                          if mesure.horizontalAdvance(lib) <= place), "")
            resultat.append((x, largeur, texte, couleur))
            x += largeur + self.ECART
        return resultat

    def libelles_affiches(self) -> list[str]:
        """Les textes ecrits dans la barre a sa largeur actuelle (pour les
        tests)."""
        return [texte for _, _, texte, _ in self._geometrie()]

    def paintEvent(self, event) -> None:  # noqa: N802 (nom impose par Qt)
        geometrie = self._geometrie()
        if not geometrie:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setFont(self._police())
        h = float(self.height())
        for x, largeur, texte, couleur in geometrie:
            p.setPen(Qt.NoPen)
            p.setBrush(couleur)
            p.drawRoundedRect(QRectF(x, 0, largeur, h), 5, 5)
            if texte:
                zone = QRectF(x + self.MARGE, 0,
                              largeur - 2 * self.MARGE, h)
                p.setPen(_texte_lisible_sur(couleur))
                p.drawText(zone, Qt.AlignVCenter | Qt.AlignLeft, texte)
        p.end()


class MiniBarres(QWidget):
    """Petits batons, sans axes : l'allure de la production sur la periode.
    Le plus haut est en couleur pleine, les autres adoucis."""

    def __init__(self, valeurs: list[float], color: str, hauteur: int = 56,
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.valeurs = [max(0.0, float(v)) for v in valeurs]
        self.color = QColor(color)
        self.setFixedHeight(hauteur)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, event) -> None:  # noqa: N802 (nom impose par Qt)
        if not self.valeurs or max(self.valeurs) <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        n = len(self.valeurs)
        pas = float(self.width()) / n
        largeur = max(1.0, pas * 0.7)
        maxi = max(self.valeurs)
        # La teinte pale du theme (gui_theme.adoucir), opaque : un jaune
        # transparent pose sur le fond sombre virait au brun olive.
        adouci = QColor(adoucir(self.color.name()))
        for i, v in enumerate(self.valeurs):
            h = (float(self.height()) - 2) * v / maxi
            p.setBrush(self.color if v == maxi else adouci)
            p.drawRoundedRect(QRectF(i * pas + (pas - largeur) / 2,
                                     self.height() - h, largeur, h),
                              min(3.0, largeur / 2), min(3.0, largeur / 2))
        p.end()


class KpiTile(QFrame):
    """Tuile de la rangee du haut : libelle, grand chiffre, barre, sous-titre.

    Difference avec KpiCard : le chiffre est nettement plus gros (c'est le
    seul contenu de la tuile) et une barre de proportion peut se glisser
    juste dessous. Hauteur fixe pour que les trois tuiles d'une rangee
    s'alignent quelle que soit la longueur de leurs textes.
    """

    def __init__(self, label: str, value: str, sub: str = "",
                 value_color: str | None = None,
                 ratio: float | None = None,
                 bar_color: str | None = None,
                 track_color: str = "#1f2937",
                 hauteur: int = 140,
                 variant: str = "neutral",
                 parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("KpiTile")
        # variant : couleur du trait de 3 px en haut (charte, 30/09/2026).
        _apply_props(self, role="tile", variant=variant)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(hauteur)

        v = QVBoxLayout(self)
        v.setContentsMargins(20, 16, 20, 16)
        v.setSpacing(8)

        lab = QLabel(capitales(label))
        lab.setObjectName("TileLabel")
        v.addWidget(lab)

        val = QLabel(value)
        val.setObjectName("TileValue")
        # Taille posee ici (et pas dans le QSS) en pixels : c'est la seule
        # facon de garantir les 32 px demandes quel que soit le zoom Windows.
        f = police_tabulaire(gras=True)
        f.setPixelSize(34)
        val.setFont(f)
        if value_color:
            val.setStyleSheet(f"color: {value_color}; background: transparent;")
        v.addWidget(val)

        if ratio is not None:
            v.addWidget(BarMeter(ratio, bar_color or "#199e70", track_color))
        else:
            # Sans barre, le sous-titre remonterait et les tuiles d'une meme
            # rangee ne s'aligneraient plus : on reserve la hauteur perdue.
            v.addSpacing(8)

        s = QLabel(sub)
        s.setObjectName("TileSub")
        s.setWordWrap(True)
        s.setVisible(bool(sub))
        v.addWidget(s)
        v.addStretch(1)


# ----------------------------------------------------------------------
# Canvas matplotlib
# ----------------------------------------------------------------------

class MplCanvas(FigureCanvas):
    """Canvas matplotlib avec methode `draw_plot(callback)` pour redessiner."""

    def __init__(self, width: float = 5, height: float = 3.2, dpi: int = 100,
                 parent: QWidget | None = None):
        self.fig = Figure(figsize=(width, height), dpi=dpi, tight_layout=True)
        super().__init__(self.fig)
        self.setParent(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def clear(self) -> None:
        self.fig.clf()

    def apply_theme(self, rc_params: dict) -> None:
        # On met a jour les rcParams globaux ET les couleurs de la figure
        for k, v in rc_params.items():
            matplotlib.rcParams[k] = v
        self.fig.set_facecolor(rc_params.get("figure.facecolor", "white"))


# ----------------------------------------------------------------------
# Layouts en grille
# ----------------------------------------------------------------------

def grid_row(widgets: Iterable[QWidget], spacing: int = 14) -> QHBoxLayout:
    """Layout horizontal a colonnes egales."""
    h = QHBoxLayout()
    h.setSpacing(spacing)
    for w in widgets:
        h.addWidget(w, stretch=1)
    return h


# -----------------------------------------------------------------------------
# Colonnes de tableau : jamais un en-tete coupe (audit du 04/10/2026)
# -----------------------------------------------------------------------------

# Marge autour du texte d'un en-tete : le retrait de 10 px de chaque cote
# (feuille de style), plus la place de la fleche de tri.
MARGE_ENTETE = 28


def largeurs_colonnes(besoins: list[int], disponible: int) -> list[int]:
    """Chaque colonne recoit sa largeur minimale, puis le reste de la place
    a parts egales. Sans place en trop, chacune garde son minimum (le
    tableau defile alors en largeur plutot que de couper un en-tete)."""
    reste = disponible - sum(besoins)
    if reste <= 0 or not besoins:
        return list(besoins)
    part, surplus = divmod(reste, len(besoins))
    return [b + part + (1 if i < surplus else 0)
            for i, b in enumerate(besoins)]


class _RepartiteurColonnes(QObject):
    """Recalcule les largeurs a chaque changement de taille du tableau."""

    def __init__(self, table: QTableWidget, suiveuses: list[QTableWidget]):
        super().__init__(table)
        self.table = table
        self.suiveuses = list(suiveuses)
        table.viewport().installEventFilter(self)

    def besoins(self) -> list[int]:
        h = self.table.horizontalHeader()
        fm = QFontMetrics(h.font())
        resultat = []
        for c in range(self.table.columnCount()):
            item = self.table.horizontalHeaderItem(c)
            texte = item.text() if item is not None else ""
            entete = max((fm.horizontalAdvance(ligne)
                          for ligne in texte.splitlines()), default=0)
            resultat.append(max(entete + MARGE_ENTETE,
                                self.table.sizeHintForColumn(c)))
        return resultat

    def appliquer(self) -> None:
        largeurs = largeurs_colonnes(self.besoins(),
                                     self.table.viewport().width())
        for tableau in [self.table, *self.suiveuses]:
            h = tableau.horizontalHeader()
            for c, largeur in enumerate(largeurs):
                if c < tableau.columnCount():
                    h.resizeSection(c, largeur)

    def eventFilter(self, objet, evenement) -> bool:
        if evenement.type() == QEvent.Resize:
            self.appliquer()
        return False


def repartir_colonnes(table: QTableWidget,
                      suiveuses: Iterable[QTableWidget] = ()) -> None:
    """Repartit la largeur d'un tableau sans couper aucun en-tete.

    A parts egales (mode Stretch), une colonne a l'en-tete long devenait
    plus etroite que lui et Qt en coupait le debut (« utoconsommation »).
    `suiveuses` : tableaux qui prennent les memes largeurs (la ligne de
    totaux sous les Releves). A appeler une fois le tableau rempli."""
    suiveuses = list(suiveuses)
    for tableau in [table, *suiveuses]:
        tableau.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        tableau.horizontalHeader().setStretchLastSection(False)
    _RepartiteurColonnes(table, suiveuses).appliquer()
