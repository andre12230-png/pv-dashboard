"""Classe de base : chaque vue concrete implemente populate(period)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import reglages
from app_data import AppData
from gui_widgets import Card
from views._helpers import journees_de_production

# Ce que voit une page tant qu'aucun releve n'est entre.
# Des releves existent, mais pas sur la periode choisie : on dit quoi faire
# (charte : un etat vide dit pourquoi ET comment continuer ; audit du
# 08/10/2026, ces pages disaient « Aucune donnée. »).
CONSEIL_PERIODE = ("Choisissez une autre période avec les flèches ‹ › en "
                   "haut, ou « Toute la période ».")
MESSAGES_PERIODE_VIDE = {
    "Aucune donnée.", "Aucune donnée disponible.",
    "Aucune donnée sur cette période.", "Aucun relevé sur cette période."}

MESSAGE_SANS_RELEVE = (
    "Aucun relevé pour l'instant.\n\n"
    "Commencez par la page « Saisie quotidienne » : ses boutons "
    "« Importer… » chargent vos fichiers (Enedis, votre onduleur, votre "
    "fournisseur), ou saisissez une journée à la main.")


def message_releves_en_attente(jours) -> str:
    """Ce que voit une page quand seule la production est connue."""
    return (f"Vos relevés sont bien là : {journees_de_production(jours)}.\n\n"
            "Il manque encore la consommation et l'injection de ces journées, "
            "que publie Enedis (ou le rapport de votre onduleur, s'il les "
            "mesure). Importez-les depuis la page « Saisie quotidienne » : "
            "rien de ce qui est déjà saisi ne sera perdu.")


class BaseView(QWidget):
    """Classe de base : chaque vue implemente `populate(period)`."""

    # False dans les vues qui ignorent le selecteur de periode global :
    # MainWindow grise alors le menu deroulant quand la vue est affichee.
    utilise_periode: bool = True
    # True dans les vues ou seule l'annee a un sens : MainWindow y masque le
    # menu des mois et le bouton devient « Cette annee » (Statistiques,
    # 23/09/2026, comme la page du meme nom de Recharges VE).
    selecteur_annuel: bool = False

    def __init__(self, data: AppData, theme: dict, parent=None):
        super().__init__(parent)
        self.data = data
        self.theme = theme
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        # Scroll area pour les vues longues
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.container = QWidget()
        self.layout_inner = QVBoxLayout(self.container)
        self.layout_inner.setContentsMargins(20, 18, 20, 20)
        self.layout_inner.setSpacing(16)
        self.scroll.setWidget(self.container)
        outer.addWidget(self.scroll)

    def _clear(self) -> None:
        while self.layout_inner.count():
            item = self.layout_inner.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())

    def _empty_card(self, message: str = "Aucune donnée sur cette période.") -> QFrame:
        """Carte 'rien a afficher', commune a toutes les vues.

        Sans aucun releve (premier lancement), elle dit quoi faire plutot que
        « Aucune donnée. » : seul le tableau de bord guidait le nouvel
        utilisateur (audit du 04/10/2026)."""
        df = getattr(getattr(self, "data", None), "df", None)
        attente = getattr(getattr(self, "data", None), "jours_en_attente", [])
        if df is not None and df.empty and attente:
            # Production saisie, rien du reseau : dire la meme chose que le
            # Tableau de bord, et non « Aucun relevé » (audit du 11/11/2026,
            # N15 : les ecrans se contredisaient).
            message = message_releves_en_attente(attente)
        elif df is not None and df.empty:
            message = MESSAGE_SANS_RELEVE
        elif (message in MESSAGES_PERIODE_VIDE
              and getattr(self, "utilise_periode", True)):
            # Pas sur une page qui ignore la periode (Annees OA,
            # Statistiques) : l'en changer n'y changerait rien.
            message = "Aucun relevé sur cette période.\n\n" + CONSEIL_PERIODE
        card = Card()
        v = QVBoxLayout(card)
        v.setContentsMargins(20, 30, 20, 30)
        lbl = QLabel(message)
        lbl.setWordWrap(True)
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet(f"color: {self.theme['text_muted']}; padding: 20px;")
        v.addWidget(lbl)
        return card

    # Ouvre la fenetre « Mes reglages » ; branche par MainWindow sur les
    # pages qui montrent le rappel ci-dessous.
    ouvrir_reglages = None

    def _bandeau_reglages_exemple(self) -> QFrame | None:
        """Le rappel « réglages d'exemple », ou None s'il n'y a rien a dire.

        Tant que la puissance, le cout ou les prix sont ceux du modele livre,
        les euros affiches ne sont pas ceux de l'utilisateur. La carte « Pour
        commencer » le disait, mais elle disparait au premier releve : qui
        avait repondu « Plus tard » lisait ensuite des montants inventes sans
        le savoir (audit du 11-11-2026). Bandeau d'alerte orange de la
        charte, avec le bouton qui ouvre « Mes réglages »."""
        restes = reglages.restes_du_modele(getattr(self.data, "cfg", None))
        if not restes:
            return None
        cadre = QFrame()
        cadre.setObjectName("BandeauReglagesExemple")
        cadre.setStyleSheet(
            "QFrame#BandeauReglagesExemple { "
            f"background: {self.theme['warm_bg']}; "
            f"border: 1px solid {self.theme['warm']}; "
            "border-radius: 4px; }")  # 4 px : un bandeau (charte)
        ligne = QHBoxLayout(cadre)
        ligne.setContentsMargins(10, 6, 10, 6)
        ligne.setSpacing(12)
        texte = QLabel(
            "⚠ Les montants en euros de cette page ne sont pas encore les "
            f"vôtres : {' et '.join(restes)} sont ceux de l'installation "
            "d'exemple livrée avec l'application. Remplissez vos réglages "
            "pour obtenir vos vrais chiffres.")
        texte.setObjectName("RappelReglagesExemple")
        texte.setWordWrap(True)
        texte.setStyleSheet(
            f"color: {self.theme['warm_ink']}; background: transparent; "
            "border: none; font-size: 11px;")
        ligne.addWidget(texte, stretch=1)
        if callable(self.ouvrir_reglages):
            bouton = QPushButton("Remplir mes réglages")
            bouton.setObjectName("ActionBtn")  # style des boutons (charte)
            bouton.setCursor(Qt.PointingHandCursor)
            bouton.clicked.connect(self.ouvrir_reglages)
            ligne.addWidget(bouton, alignment=Qt.AlignVCenter)
        return cadre

    def set_theme(self, theme: dict) -> None:
        self.theme = theme

    def a_des_saisies_en_cours(self) -> bool:
        """Des valeurs tapees ici ne sont-elles pas encore enregistrees ?

        Seule la Saisie en porte. MainWindow ne redessine pas une vue qui en a
        (le dessin repart du fichier et les effacerait) et pose la question a
        la fermeture."""
        return False

    def refresh(self, period: str) -> None:
        self._clear()
        self.populate(period)

    def populate(self, period: str) -> None:  # a override
        raise NotImplementedError
