"""Fenetre « À propos de Gestion Photovoltaïque » (18/11/2026).

Ouverte par un clic sur le numero de version, en bas du bandeau de gauche :
un lien discret, qui ne change pas la taille du bandeau. Meme fenetre que dans
Pecule.
"""
# ruff: noqa: F811  (la fixture « fenetre » vient de test_menu)
from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402
from test_menu import fenetre  # noqa: E402,F401  (la fenetre de test du menu)

import a_propos  # noqa: E402
import app_desktop  # noqa: E402

RACINE = Path(a_propos.__file__).resolve().parent


def _dialogue():
    QApplication.instance() or QApplication([])
    return a_propos.AProposDialog("9.9.9")


def test_le_dialogue_donne_version_licence_et_depot():
    texte = _dialogue().texte_complet()
    assert "9.9.9" in texte
    assert "MIT" in texte
    assert "aucune garantie" in texte
    # L'application ne va sur Internet qu'a la demande, pour l'ensoleillement
    # (Open-Meteo) : la fenetre le dit, comme la Notice, sans promettre
    # « aucun serveur » (texte faux corrige le 03/12/2026).
    assert "ne se connecte à Internet que" in texte
    assert "ensoleillement" in texte
    assert "aucun serveur" not in texte


def test_le_copyright_reprend_le_fichier_licence():
    """Une seule source : le nom affiche est celui du fichier LICENSE."""
    licence = (RACINE / "LICENSE").read_text(encoding="utf-8")
    ligne = next(ligne_ for ligne_ in licence.splitlines() if ligne_.startswith("Copyright"))
    titulaire = ligne.replace("Copyright (c)", "").strip()  # « 2026 pseudo »
    assert titulaire == a_propos.COPYRIGHT_TITULAIRE
    assert titulaire in _dialogue().texte_complet()


def _etiquette_version(fenetre):
    from PySide6.QtWidgets import QFrame
    bandeau = fenetre.findChild(QFrame, "Sidebar")
    return bandeau.findChild(QLabel, "BrandVersion")


def test_le_bouton_a_propos_du_bandeau_ouvre_la_fenetre(fenetre, monkeypatch):
    """Un vrai bouton en pied de bandeau (plus lisible qu'un clic sur le
    numero de version, qui reste un simple texte)."""
    from PySide6.QtWidgets import QPushButton

    ouvertures = []
    monkeypatch.setattr(a_propos.AProposDialog, "exec",
                        lambda self: ouvertures.append(self) or 0)
    boutons = [b for b in fenetre.findChildren(QPushButton)
               if b.objectName() == "BoutonAPropos"]
    assert len(boutons) == 1
    assert "propos" in boutons[0].text()
    boutons[0].click()
    assert len(ouvertures) == 1
    assert app_desktop.APP_VERSION in ouvertures[0].texte_complet()


def test_la_version_reste_affichee_sans_etre_un_lien(fenetre):
    etiquette = _etiquette_version(fenetre)
    assert etiquette.text() == f"v{app_desktop.APP_VERSION}"
    assert etiquette.cursor().shape() != Qt.PointingHandCursor


def test_l_infobulle_du_numero_reste_lisible(fenetre):
    """Une infobulle recoit les regles de style du widget qui la montre : sans
    la regle QToolTip du bandeau, elle heritait du gris du numero (defaut vu
    dans Pecule). On rend l'infobulle et on mesure son texte le plus fonce."""
    from collections import Counter

    from PySide6.QtWidgets import QToolTip

    etiquette = _etiquette_version(fenetre)
    fenetre.show()
    bulle = None
    for _ in range(20):
        QToolTip.showText(etiquette.mapToGlobal(QPoint(5, 5)),
                          etiquette.toolTip(), etiquette)
        QApplication.processEvents()
        bulle = next((w for w in QApplication.topLevelWidgets()
                      if w.metaObject().className() == "QTipLabel"
                      and w.isVisible()), None)
        if bulle is not None:
            break
    assert bulle is not None, "infobulle jamais affichee"
    image = bulle.grab().toImage()
    QToolTip.hideText()
    pixels = [image.pixelColor(x, y) for x in range(image.width())
              for y in range(image.height())]
    fond = Counter(c.name() for c in pixels).most_common(1)[0][0]
    assert fond == "#ffffdc", fond
    plus_fonce = min(max(c.red(), c.green(), c.blue()) for c in pixels)
    assert plus_fonce <= 60, plus_fonce


# --- Fenetre « À propos de l'auteur » (18/11/2026) ---------------------

def test_fenetre_auteur_donne_pseudo_departement_et_garantie():
    QApplication.instance() or QApplication([])
    texte = a_propos.AProposAuteurDialog().texte_complet()
    assert a_propos.AUTEUR_PSEUDO in texte
    assert "07 Ardèche" in texte       # numero et departement, pas la commune
    assert a_propos.COPYRIGHT_TITULAIRE in texte
    assert "aucune garantie" in texte


def test_le_bouton_auteur_ouvre_la_fenetre_auteur(monkeypatch):
    ouvertures = []
    monkeypatch.setattr(a_propos.AProposAuteurDialog, "exec",
                        lambda self: ouvertures.append(self) or 0)
    _dialogue().bouton_auteur.click()
    assert len(ouvertures) == 1


def test_la_fenetre_auteur_montre_le_portrait():
    QApplication.instance() or QApplication([])
    fenetre = a_propos.AProposAuteurDialog()
    assert fenetre.portrait is not None
    assert not fenetre.portrait.pixmap().isNull()


def test_le_bouton_du_depot_ouvre_la_page_du_projet(monkeypatch):
    """Comme dans Recharges VE : un bouton « 🌐 Page du projet sur GitHub »
    a cote de « À propos de l'auteur » et « Fermer » (plus de lien ecrit)."""
    ouvertes = []
    monkeypatch.setattr(a_propos.QDesktopServices, "openUrl",
                        lambda url: ouvertes.append(url.toString()) or True)
    dialogue = _dialogue()
    assert "Page du projet" in dialogue.bouton_depot.text()
    dialogue.bouton_depot.click()
    assert ouvertes == [a_propos.DEPOT_URL]
    assert a_propos.DEPOT_URL not in dialogue.texte_complet()
