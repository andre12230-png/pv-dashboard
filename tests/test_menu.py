"""Tests du menu de gauche.

Le menu est decrit une seule fois, dans NAV_ITEMS, et trois choses en
dependent : la barre laterale, le titre affiche en haut de la page, et le
smoke test qui ouvre chaque vue. Ces tests verifient qu'aucune des trois ne
peut se desynchroniser des autres.

Ils lisent la constante sans ouvrir de fenetre.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from conftest import detruire  # noqa: E402

import app_desktop  # noqa: E402

SOURCE = Path(app_desktop.__file__).read_text(encoding="utf-8")


def test_chaque_entree_a_un_titre_de_page():
    """Sans titre, _switch_view leve une KeyError et l'onglet ne s'ouvre
    pas du tout."""
    for key, label, _, _ in app_desktop.NAV_ITEMS:
        assert f'"{key}":' in SOURCE, f"l'entree « {label} » n'a pas de titre"


def test_chaque_entree_a_une_vue():
    """Une entree sans vue construite laisserait un onglet vide."""
    for key, label, _, _ in app_desktop.NAV_ITEMS:
        assert f'"{key}"' in SOURCE, f"l'entree « {label} » n'a pas de vue"


def test_les_cles_sont_uniques():
    """Deux entrees de meme cle se partageraient un seul bouton : la seconde
    ecraserait la premiere dans nav_buttons."""
    cles = [key for key, _, _, _ in app_desktop.NAV_ITEMS]

    assert len(cles) == len(set(cles))


def test_chaque_entree_a_un_pictogramme():
    """Un pictogramme absent laisserait l'entree sans icone, decalee par
    rapport aux autres. Ce sont des emojis, comme dans Pecule : Windows les
    dessine en couleur. Un caractere de la zone privee d'Unicode (Segoe MDL2
    Assets), place dans le texte d'un bouton, sortirait en carre vide."""
    for key, _, _, picto in app_desktop.NAV_ITEMS:
        assert picto.strip(), key
        assert not 0xE000 <= ord(picto[0]) <= 0xF8FF, key


def test_la_premiere_entree_ouvre_une_section():
    """Les entrees sans section heritent de la precedente : la premiere doit
    donc en declarer une."""
    assert app_desktop.NAV_ITEMS[0][2]


def test_les_libelles_du_menu_sont_accentues():
    """Le menu se lit en permanence : « Relevés », pas « Releves ». Ce test
    reperait les libelles ou un accent manque a l'evidence."""
    fautes = {
        "Releves": "Relevés", "Repartition": "Répartition",
        "energie": "énergie", "Synthese": "Synthèse",
        "financiere": "financière", "Annees": "Années",
        "Parametres": "Paramètres",
    }
    for _, label, _, _ in app_desktop.NAV_ITEMS:
        for faute, correction in fautes.items():
            assert not re.search(rf"\b{faute}\b", label), \
                f"« {label} » : écrire {correction}"


# ---------- le bandeau construit (29/09/2026) ----------

@pytest.fixture
def fenetre(tmp_path, monkeypatch):
    import yaml
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    import data_loaders as dl
    QApplication.instance() or QApplication([])
    cfg = yaml.safe_load(app_desktop.CONFIG_PATH.read_text(encoding="utf-8"))
    (tmp_path / "config.yaml").write_text(
        yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    monkeypatch.setattr(app_desktop, "BASE_DIR", tmp_path)
    monkeypatch.setattr(app_desktop, "CONFIG_PATH", tmp_path / "config.yaml")
    monkeypatch.setattr(app_desktop, "CONFIG_LOCAL_PATH",
                        tmp_path / "config-local.yaml")
    (tmp_path / "Releves-pv.csv").write_text(
        ";".join(dl.RELEVES_HEADER) + "\n"
        "01/06/2025;20;12;5;2;3\n02/06/2025;18;10;6;3;3\n", encoding="utf-8")
    data = app_desktop.build_dataset(app_desktop.load_config())
    prefs = QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat)
    w = app_desktop.MainWindow(data, prefs)
    yield w
    detruire(w)


def _bandeau_lu(fenetre) -> list[str]:
    """Titres de section et libelles des boutons, dans l'ordre du bandeau."""
    from PySide6.QtWidgets import QFrame
    bandeau = fenetre.findChild(QFrame, "Sidebar")
    disposition = bandeau.layout()
    lus = []
    for i in range(disposition.count()):
        w = disposition.itemAt(i).widget()
        if w is None:
            continue
        if w.objectName() == "NavSection":
            lus.append(w.text())
        elif w.objectName() == "NavItem":
            lus.append(w.text().split(" ", 1)[1])      # sans l'emoji
    return lus


def test_fin_du_menu_comme_pecule(fenetre):
    """29/09/2026 : la section « AUTRES » melangeait Notice, Parametres,
    Sauvegarde externe, Mise a jour et Votre avis. La fin du menu suit
    maintenant Pecule : MES DONNÉES, RÉGLAGES, AIDE (Notice, Votre avis,
    Mise a jour)."""
    lus = _bandeau_lu(fenetre)
    fin = lus[lus.index("MES DONNÉES"):]
    assert fin == ["MES DONNÉES", "Sauvegarde externe",
                   "RÉGLAGES", "Paramètres",
                   "AIDE", "Notice", "Votre avis", "Mise à jour"]
    assert "AUTRES" not in lus


def test_seule_la_page_affichee_est_surlignee(fenetre):
    """La page affichée se reconnaît à son bouton coché, et à lui seul
    (11/10/2026 : la propriété « active » qui doublait ce marquage est
    retirée, la feuille de style ne connaît plus que « :checked »)."""
    from gui_theme import LIGHT, qss_for
    fenetre._switch_view("stats")
    coches = [k for k, b in fenetre.nav_buttons.items() if b.isChecked()]
    assert coches == ["stats"]
    fenetre._switch_view("dashboard")
    coches = [k for k, b in fenetre.nav_buttons.items() if b.isChecked()]
    assert coches == ["dashboard"]
    assert "[active" not in qss_for(LIGHT)


def test_les_pages_occasionnelles_sous_un_seul_bouton(fenetre):
    """11/10/2026 (choix de l'auteur) : le bandeau defilait sur un portable
    1366 x 768. Les pages qui servent une fois l'an ou de temps en temps
    passent sous « 🗂️ Bilans et comparaisons… », comme « Mettre au
    propre… » dans Pecule ; la section CONTRATS disparait."""
    lus = _bandeau_lu(fenetre)
    assert "CONTRATS" not in lus
    debut = lus[:lus.index("MES DONNÉES")]
    assert debut == ["PRINCIPAL", "Tableau de bord", "Saisie quotidienne",
                     "Relevés journaliers", "Répartition énergie",
                     "Synthèse financière",
                     "ANALYSE", "Statistiques", "Bilans et comparaisons…"]
    bouton = fenetre.bouton_bilans
    textes = [a.text() for a in bouton.menu().actions()]
    # Le modele livre a un contrat de vente et pas de TVA : la ligne TVA,
    # masquee, n'apparait pas dans le petit menu non plus.
    assert textes[0].startswith("📅 ")
    assert textes[1] == "🔁 Comparer à l'an passé"
    assert textes[2].startswith("⚖️ ")
    assert len(textes) == 3
    assert "tva" not in fenetre.nav_buttons


def test_une_page_du_petit_menu_surligne_son_bouton(fenetre):
    """La page choisie dans le petit menu s'affiche ; son bouton est
    surligne et la ligne cochee. Revenir a une autre page les libere."""
    action = fenetre.nav_buttons["comparaison"]
    action.trigger()
    assert fenetre.current_view == "comparaison"
    assert fenetre.bouton_bilans.isChecked()
    assert action.isChecked()
    fenetre.nav_buttons["stats"].click()
    assert fenetre.current_view == "stats"
    assert not fenetre.bouton_bilans.isChecked()
    assert not action.isChecked()
    assert fenetre.nav_buttons["stats"].isChecked()


def test_ouvrir_le_petit_menu_sans_choisir_garde_la_page_surlignee(fenetre):
    """Audit du 13/10/2026 : un clic sur « Bilans et comparaisons… » cochait
    ce bouton (groupe exclusif) et decochait la page affichee ; refermer le
    menu sans rien choisir laissait le mauvais bouton surligne."""
    from PySide6.QtCore import QTimer
    fenetre._switch_view("dashboard")
    # Le clic ouvre le menu et attend ; on le referme sans rien choisir.
    QTimer.singleShot(50, fenetre.menu_bilans.hide)
    fenetre.bouton_bilans.click()
    assert fenetre.current_view == "dashboard"
    assert fenetre.nav_buttons["dashboard"].isChecked()
    assert not fenetre.bouton_bilans.isChecked()


MAJ_COMMUNE = ("Voir s'il existe une version plus récente (la page s'ouvre "
               "dans votre navigateur ; rien n'est vérifié automatiquement)")


def test_chaque_entree_du_bandeau_a_son_infobulle(fenetre):
    """11/10/2026, comme Pecule : chaque bouton du bandeau, et chaque ligne
    du petit menu, a son infobulle. Pour une page, c'est le sous-titre
    qu'elle affiche en tete : une seule phrase, qui ne contredit pas
    l'ecran. Les trois boutons communs disent la meme chose dans les trois
    applis."""
    from PySide6.QtWidgets import QFrame, QPushButton
    bandeau = fenetre.findChild(QFrame, "Sidebar")
    for b in bandeau.findChildren(QPushButton):
        assert b.toolTip(), b.text()
    titres = fenetre._titres_des_pages()
    for key, entree in fenetre.nav_buttons.items():
        assert entree.toolTip() == titres[key][1], key
    assert fenetre.maj_btn.toolTip() == MAJ_COMMUNE
    # Une phrase qui dit ce que contient la page (c'etait « Configuration
    # de l'application », 11/10/2026).
    assert titres["settings"][1] == (
        "Votre installation, votre contrat de vente et vos tarifs "
        "d'électricité")
    # Comme les Statistiques de Recharges VE : ce que montrent les cartes
    # (c'etait « Comparaisons annuelles et rendement », 11/10/2026).
    assert titres["stats"][1] == (
        "Énergie année par année, production mois par mois, et rendement")
    assert fenetre.sauvegarde_btn.toolTip() == (
        "Copie vos relevés et vos réglages sur une clé USB ou un disque "
        "externe, dans un dossier daté, et vérifie la copie")


def test_air_avant_les_titres_comme_les_deux_autres_applis(fenetre):
    """6 px d'air avant chaque titre de section, 4 sous le nom de l'appli,
    comme Pecule et Recharges VE (11/10/2026 ; c'etait 11 px)."""
    from PySide6.QtWidgets import QFrame
    disposition = fenetre.findChild(QFrame, "Sidebar").layout()
    airs = []
    for i in range(1, disposition.count()):
        w = disposition.itemAt(i).widget()
        if w is not None and w.objectName() == "NavSection":
            espace = disposition.itemAt(i - 1).spacerItem()
            airs.append(espace.sizeHint().height() if espace else None)
    assert airs[0] == 4
    assert set(airs[1:]) == {6}
    # Et 6 px au-dessus du nom, 4 sous la version, comme les deux autres
    # (c'etait 12 et 10).
    assert disposition.contentsMargins().top() == 6
    assert disposition.contentsMargins().bottom() == 4


def test_le_bandeau_defile_sur_un_petit_ecran(fenetre):
    """Comme Pecule et Recharges VE : le bandeau est dans une zone qui
    defile. Sans elle, la fenetre ne pouvait pas descendre sous la hauteur
    du menu (731 px mesures le 29/09/2026), trop pour un portable 1366 x 768."""
    from PySide6.QtWidgets import QFrame, QScrollArea
    bandeau = fenetre.findChild(QFrame, "Sidebar")
    zones = [z for z in fenetre.findChildren(QScrollArea)
             if z.widget() is bandeau]
    assert len(zones) == 1
    assert fenetre.minimumSizeHint().height() < 690


# ---------- le selecteur de periode (08/10/2026) ----------

def test_le_selecteur_porte_le_libelle_periode(fenetre):
    """« Période : » devant le selecteur, comme Pecule et Recharges VE
    (choix de l'auteur du 08/10/2026). Grise avec le selecteur, comme dans
    Pecule, sur un onglet ou la periode n'a pas de sens."""
    from PySide6.QtWidgets import QLabel
    libelle = fenetre.findChild(QLabel, "LibellePeriode")
    assert libelle is not None and libelle.text() == "Période :"
    rangee = fenetre.prev_btn.parentWidget().layout()
    assert rangee.indexOf(libelle) == rangee.indexOf(fenetre.prev_btn) - 1
    fenetre._selecteur_actif = False
    fenetre._maj_etat_selecteur()
    assert not libelle.isEnabled()
    fenetre._selecteur_actif = True
    fenetre._maj_etat_selecteur()
    assert libelle.isEnabled()


# ---------- le choix Clair / Sombre (12/10/2026) ----------

def test_les_parametres_proposent_clair_ou_sombre(fenetre, monkeypatch):
    """Deux boutons, Clair coche par defaut ; choisir Sombre l'enregistre
    dans les preferences (pas dans les donnees) et previent que cela
    s'applique au prochain demarrage."""
    from PySide6.QtWidgets import QMessageBox, QRadioButton

    from gui_theme import CLE_THEME
    messages = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda *a, **k: messages.append(a[2]))
    fenetre._switch_view("settings")
    boutons = {b.text(): b for b in
               fenetre.views["settings"].findChildren(QRadioButton)}
    assert set(boutons) == {"Clair", "Sombre"}
    assert boutons["Clair"].isChecked()

    boutons["Sombre"].click()
    assert fenetre.settings.value(CLE_THEME) == "sombre"
    assert len(messages) == 1 and "prochain démarrage" in messages[0]
    # La fenetre ouverte garde son theme jusqu'au redemarrage.
    assert fenetre.theme["name"] == "light"

    boutons["Clair"].click()
    assert fenetre.settings.value(CLE_THEME) == "clair"


# ---------- le bouton « Quitter » (14/11/2026) ----------

def _bouton_quitter(fenetre):
    from PySide6.QtWidgets import QFrame, QPushButton
    bandeau = fenetre.findChild(QFrame, "Sidebar")
    boutons = [b for b in bandeau.findChildren(QPushButton)
               if "Quitter" in b.text()]
    assert len(boutons) == 1
    return boutons[0]


def test_bouton_quitter_sur_la_ligne_de_la_version(fenetre):
    """Comme Pecule : petit, a droite du numero de version, en bas du
    bandeau. Sur cette ligne, il n'allonge pas le bandeau (portable
    1366 x 768)."""
    from PySide6.QtWidgets import QLabel
    bouton = _bouton_quitter(fenetre)
    version = bouton.parentWidget().findChild(QLabel, "BrandVersion")
    assert version is not None
    assert version.parentWidget() is bouton.parentWidget()
    assert "Ctrl+Q" in bouton.toolTip()


def test_bouton_quitter_et_ctrl_q_ferment_comme_la_croix(fenetre, monkeypatch):
    """Les deux passent par close() : memes protections que la croix
    (saisie non enregistree, taille de la fenetre retenue)."""
    from PySide6.QtGui import QKeySequence, QShortcut
    appels = []
    monkeypatch.setattr(fenetre, "close", lambda: appels.append(1) or True)
    _bouton_quitter(fenetre).click()
    raccourcis = [r for r in fenetre.findChildren(QShortcut)
                  if r.key() == QKeySequence("Ctrl+Q")]
    assert len(raccourcis) == 1
    raccourcis[0].activated.emit()
    assert appels == [1, 1]
