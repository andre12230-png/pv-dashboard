"""« À propos de Gestion Photovoltaïque » : version, licence, auteur, depot.

Meme fenetre que dans Pecule. Ouverte par le bouton « À propos » du pied du
bandeau de gauche (petit : le bandeau ne grandit pas). Rien
n'est envoye nulle part : le lien du depot ne s'ouvre dans le navigateur que
si l'utilisateur clique dessus.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from gui_theme import theme_actif

DEPOT_URL = "https://github.com/andre12230-png/pv-dashboard"
# Le titulaire du copyright est le meme que dans le fichier LICENSE (un test
# les compare) : le pseudo public de l'auteur, jamais son nom civil.
COPYRIGHT_TITULAIRE = "2026 andre12230-png"
# Fenetre « À propos de l'auteur » : pseudo public et departement seulement
# (jamais de nom civil ni de commune dans un depot public).
AUTEUR_PSEUDO = "andre12230-png"
AUTEUR_LIEU = "07 Ardèche, France"


class AProposDialog(QDialog):
    """Petite fenetre d'information, sur le modele de « Mise à jour »."""

    def __init__(self, version: str, parent=None, icone: Path | None = None):
        super().__init__(parent)
        self.setWindowTitle("À propos de Gestion Photovoltaïque")
        self.setMinimumWidth(420)
        v = QVBoxLayout(self)
        v.setSpacing(10)

        # Logo : l'icone de l'application, si le fichier est la.
        if icone is not None and Path(icone).exists():
            logo = QLabel()
            logo.setPixmap(QIcon(str(icone)).pixmap(64, 64))
            logo.setAlignment(Qt.AlignCenter)
            v.addWidget(logo)

        titre = QLabel("<b style='font-size:16pt'>Gestion Photovoltaïque</b>")
        titre.setTextFormat(Qt.RichText)
        titre.setAlignment(Qt.AlignCenter)
        v.addWidget(titre)

        self.version = QLabel(f"Version {version}")
        self.version.setAlignment(Qt.AlignCenter)
        self.version.setStyleSheet(f"color:{theme_actif()['text_muted']}")
        v.addWidget(self.version)

        self.description = QLabel(
            "Gestion Photovoltaïque suit votre production, votre "
            "autoconsommation et votre revente, sur votre ordinateur.<br>"
            "Il est écrit en Python et bâti avec PySide6 (Qt).<br>"
            "Il ne se connecte à Internet que si vous le lui demandez, "
            "pour récupérer l'ensoleillement : vos données restent chez "
            "vous.")
        self.description.setTextFormat(Qt.RichText)
        self.description.setWordWrap(True)
        self.description.setAlignment(Qt.AlignCenter)
        v.addWidget(self.description)

        self.copyright = QLabel(f"<b>Copyright © {COPYRIGHT_TITULAIRE}</b>")
        self.copyright.setTextFormat(Qt.RichText)
        self.copyright.setAlignment(Qt.AlignCenter)
        v.addWidget(self.copyright)

        self.garantie = QLabel(
            "Ce logiciel est fourni sans aucune garantie, dans la mesure "
            "permise par la loi.")
        self.garantie.setWordWrap(True)
        self.garantie.setAlignment(Qt.AlignCenter)
        v.addWidget(self.garantie)

        self.licence = QLabel("Logiciel libre, sous licence MIT.")
        self.licence.setAlignment(Qt.AlignCenter)
        v.addWidget(self.licence)

        boutons = QHBoxLayout()
        boutons.addStretch()
        # Second ecran : qui a ecrit le logiciel.
        self.bouton_auteur = QPushButton("À propos de l'auteur")
        self.bouton_auteur.clicked.connect(
            lambda: AProposAuteurDialog(self).exec())
        boutons.addWidget(self.bouton_auteur)
        # « Page du projet » : un bouton, comme dans Recharges VE ; le
        # navigateur ne s'ouvre qu'au clic.
        self.bouton_depot = QPushButton("🌐 Page du projet sur GitHub")
        self.bouton_depot.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl(DEPOT_URL)))
        boutons.addWidget(self.bouton_depot)
        fermer = QPushButton("Fermer")
        fermer.setDefault(True)
        fermer.clicked.connect(self.accept)
        boutons.addWidget(fermer)
        boutons.addStretch()
        v.addLayout(boutons)

    def texte_complet(self) -> str:
        """Tout le texte affiche (sert aux tests)."""
        return "\n".join(
            e.text() for e in (self.version, self.description,
                               self.copyright, self.garantie, self.licence))


class AProposAuteurDialog(QDialog):
    """« À propos de l'auteur » : pseudo public, departement, copyright."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("À propos de l'auteur")
        self.setMinimumWidth(420)
        v = QVBoxLayout(self)
        v.setSpacing(12)

        # Portrait de l'auteur (auteur.png, livre a cote de l'icone) ; sans
        # le fichier, la fenetre s'affiche quand meme, sans image.
        self.portrait = None
        image = Path(__file__).resolve().parent / "auteur.png"
        if not image.exists() and getattr(sys, "frozen", False):
            image = Path(sys.executable).parent / "auteur.png"
        if image.exists():
            self.portrait = QLabel()
            self.portrait.setPixmap(QPixmap(str(image)))
            self.portrait.setAlignment(Qt.AlignCenter)
            v.addWidget(self.portrait)

        self.auteur = QLabel(
            f"<b style='font-size:16pt'>Auteur : {AUTEUR_PSEUDO}</b>")
        self.auteur.setTextFormat(Qt.RichText)
        self.auteur.setAlignment(Qt.AlignCenter)
        v.addWidget(self.auteur)

        self.lieu = QLabel(AUTEUR_LIEU)
        self.lieu.setAlignment(Qt.AlignCenter)
        self.lieu.setStyleSheet(f"color:{theme_actif()['text_muted']}")
        v.addWidget(self.lieu)

        self.copyright = QLabel(f"<b>Copyright © {COPYRIGHT_TITULAIRE}</b>")
        self.copyright.setTextFormat(Qt.RichText)
        self.copyright.setAlignment(Qt.AlignCenter)
        v.addWidget(self.copyright)

        self.garantie = QLabel(
            "Ce logiciel est fourni sans aucune garantie, dans la mesure "
            "permise par la loi.")
        self.garantie.setWordWrap(True)
        self.garantie.setAlignment(Qt.AlignCenter)
        v.addWidget(self.garantie)

        boutons = QHBoxLayout()
        boutons.addStretch()
        fermer = QPushButton("Fermer")
        fermer.setDefault(True)
        fermer.clicked.connect(self.accept)
        boutons.addWidget(fermer)
        boutons.addStretch()
        v.addLayout(boutons)

    def texte_complet(self) -> str:
        """Tout le texte affiche (sert aux tests)."""
        return "\n".join(
            e.text() for e in (self.auteur, self.lieu, self.copyright,
                               self.garantie))
