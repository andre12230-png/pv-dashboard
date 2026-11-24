"""
Lanceur de l'application avec ecran de chargement.

Pourquoi ce fichier ?
    pandas et matplotlib mettent ~1.5 s a se charger. Lance directement,
    app_desktop.py laisse donc un ecran vide pendant tout ce temps. Ce lanceur
    cree d'abord une petite fenetre "Chargement..." (instantanee : elle ne
    depend que de PySide6), PUIS importe le reste et construit la fenetre
    derriere cet ecran. Le temps total est identique, mais l'application
    parait immediate au lieu de ne rien afficher.

Lancer :
    py run.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QDir, QLockFile, QSettings, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMessageBox, QSplashScreen

import premier_theme
from erreurs import erreur_en_clair
from gui_theme import appliquer_style, choisir_theme, installer_traduction_qt, nom_du_theme

WIN_APP_ID = "pvdashboard.gestion.6kwc"


def _base_dir() -> Path:
    """Le dossier du projet, en .py comme en .exe.

    Meme regle que resolve_base_dir() dans app_desktop.py, recopiee ici a
    dessein : ce lanceur doit pouvoir ecrire le journal AVANT d'importer
    app_desktop, qui met une seconde et demie a se charger (pandas,
    matplotlib). L'importer des maintenant retarderait l'ecran d'attente,
    qui est toute la raison d'etre de ce fichier.
    """
    if not getattr(sys, "frozen", False):
        return Path(__file__).parent
    # Dossier d'usage : les donnees un cran au-dessus de l'exe.
    # Exe construit dans le projet : deux crans au-dessus.
    # Exe installe par le Setup : dossier personnel dans %LOCALAPPDATA%.
    programme = Path(sys.executable).parent
    for dossier in (programme.parent, programme.parent.parent):
        if (dossier / "config.yaml").exists():
            return dossier
    racine = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    return (Path(racine) if racine else Path.home()) / "pv-dashboard"


LOG_PATH = _base_dir() / "pv-dashboard.log"


def _set_windows_app_id() -> None:
    """Barre des taches : icone de l'app et non celle de Python. Avant QApplication."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WIN_APP_ID)
    except (OSError, AttributeError):
        pass


def _make_splash(t: dict) -> QSplashScreen:
    """Ecran de chargement simple : panneau creme, barre d'accent et titre,
    aux couleurs de Pecule (25/09/2026), ou du theme sombre s'il est choisi
    (12/10/2026)."""
    w, h = 460, 250
    pix = QPixmap(w, h)
    pix.fill(QColor(t["bg_app"]))

    painter = QPainter(pix)
    painter.setRenderHint(QPainter.Antialiasing)
    # Barre d'accent en haut : le bleu nuit de Pecule.
    painter.fillRect(0, 0, w, 6, QColor(t["sb_brand"]))

    painter.setPen(QColor(t["sb_brand"]))
    title_font = QFont()
    title_font.setPointSize(20)
    title_font.setBold(True)
    painter.setFont(title_font)
    painter.drawText(0, 80, w, 40, Qt.AlignHCenter, "Gestion Photovoltaïque")

    painter.setPen(QColor(t["sb_sub"]))
    sub_font = QFont()
    sub_font.setPointSize(11)
    painter.setFont(sub_font)
    painter.drawText(0, 124, w, 26, Qt.AlignHCenter, "Tableau de bord solaire")
    painter.end()

    splash = QSplashScreen(pix)
    splash.setWindowFlag(Qt.WindowStaysOnTopHint, True)
    return splash


def _message(splash: QSplashScreen, app: QApplication, text: str,
             t: dict) -> None:
    splash.showMessage(f"   {text}", Qt.AlignBottom | Qt.AlignLeft,
                       QColor(t["text_secondary"]))
    app.processEvents()


def _log_traceback() -> None:
    """Ecrit la trace dans le fichier log (stdout peut etre absent sous pythonw)."""
    import traceback
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as fh:
            traceback.print_exc(file=fh)
    except OSError:
        pass


def _cache_matplotlib_durable() -> None:
    """Dans l'exe, range le cache de matplotlib dans un dossier qui reste.

    PyInstaller (crochet pyi_rth_mplconfig) le met dans un dossier temporaire
    efface a la fermeture : matplotlib refaisait alors, a chaque lancement, la
    liste des polices de Windows, soit une seconde perdue (diagnostic du
    24-11-2026). Le dossier choisi, %LOCALAPPDATA%\\pv-dashboard-cache\\
    matplotlib, ne contient que ce cache, jamais de donnees : il est distinct
    du dossier de donnees de repli (%LOCALAPPDATA%\\pv-dashboard).

    A appeler AVANT d'importer matplotlib (donc app_desktop). Lance depuis le
    code, rien ne change : matplotlib garde deja son cache. Si le dossier ne
    peut pas etre cree, on garde le dossier temporaire : l'application
    demarre comme avant, un peu plus lentement.
    """
    if not getattr(sys, "frozen", False):
        return
    racine = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
    if not racine:
        return
    dossier = Path(racine) / "pv-dashboard-cache" / "matplotlib"
    try:
        dossier.mkdir(parents=True, exist_ok=True)
    except OSError:
        return
    os.environ["MPLCONFIGDIR"] = str(dossier)


def prendre_le_verrou(chemin: str | None = None) -> QLockFile | None:
    """Verrou d'instance unique : rend le QLockFile, ou None s'il est pris.

    Pris ici, AVANT d'importer app_desktop (lent a charger) : l'exe,
    Lancer.vbs et Lancer.bat passent tous par ce fichier. Sans lui, deux
    fenetres pouvaient s'ouvrir et la derniere a enregistrer effacait les
    saisies de l'autre. (app_desktop.py avait sa propre porte d'entree, avec
    une copie de ce verrou ; inutilisee, elle a ete retiree le 28/09/2026.)
    """
    chemin = chemin or os.path.join(QDir.tempPath(), "pv-dashboard.lock")
    verrou = QLockFile(chemin)
    # 0 = pas de peremption par le temps ; un verrou laisse par un plantage
    # est repris grace au numero de processus qu'il contient.
    verrou.setStaleLockTime(0)
    return verrou if verrou.tryLock(100) else None


def main() -> int:
    _set_windows_app_id()
    app = QApplication.instance() or QApplication(sys.argv)
    # Tout de suite : le message « deja ouvert » ci-dessous a deja des
    # boutons fournis par Qt.
    installer_traduction_qt(app)
    # Le theme choisi (Clair ou Sombre, dans les Parametres) : avant tout le
    # reste, pour que les premiers messages et les vues, importees plus bas,
    # prennent deja ses couleurs (12/10/2026).
    reglages = QSettings("pv-dashboard", "pv-dashboard")
    t = choisir_theme(nom_du_theme(reglages))
    # Et deja les couleurs du theme (29/09/2026) : sans cela, les messages
    # « deja ouvert » et « Impossible de demarrer » gardaient la palette de
    # Windows, textes blancs sur un poste regle en sombre. La fenetre
    # principale reapplique le style ensuite, avec sa feuille de style.
    appliquer_style(app)

    # Garde dans une variable jusqu'a la fin : relache, il ne protege plus.
    verrou = prendre_le_verrou()
    if verrou is None:
        QMessageBox.warning(
            None, "Application déjà ouverte",
            "Gestion Photovoltaïque est déjà ouvert.\n\n"
            "Deux fenêtres ouvertes en même temps se réécrivent le même "
            "fichier de relevés : la dernière enregistrée effacerait les "
            "saisies de l'autre.\n\n"
            "Utilisez la fenêtre déjà ouverte.")
        return 1

    # Tout premier lancement : demander Clair ou Sombre (16/10/2026, voir
    # premier_theme.py). Apres le verrou (pas de question si l'application
    # est deja ouverte), avant d'importer les vues (elles prennent leurs
    # couleurs a l'import).
    if premier_theme.demander_au_premier_lancement(reglages, _base_dir()):
        t = choisir_theme(nom_du_theme(reglages))
        appliquer_style(app)

    splash = _make_splash(t)
    splash.show()
    _message(splash, app, "Chargement des bibliothèques…", t)

    # Imports lourds (pandas, matplotlib, vues) APRES l'affichage du splash.
    _cache_matplotlib_durable()        # avant matplotlib, charge ci-dessous
    try:
        import app_desktop
        app_desktop.configure_application(app)
        _message(splash, app, "Préparation des données…", t)
        win = app_desktop.create_window()
    except Exception as exc:  # frontiere applicative : tout doit etre signale
        _log_traceback()
        # Les erreurs que l'application leve elle-meme (configuration
        # incomplete, fichier mal ecrit) portent deja une phrase redigee pour
        # l'utilisateur : elles passent telles quelles. Celles de Python
        # (fichier verrouille, colonne manquante...) sont dites en francais ;
        # un vrai defaut du programme garde son nom technique, pour pouvoir
        # l'identifier (voir erreurs.py). La trace complete est dans le
        # journal.
        detail = erreur_en_clair(exc)
        QMessageBox.critical(
            None,
            "Démarrage impossible",
            "Impossible de démarrer l'application.\n\n"
            f"{detail}\n\n"
            f"Trace complète dans {LOG_PATH}.",
        )
        return 1

    # La fenetre d'abord, PUIS la fermeture de l'ecran d'attente : finish()
    # attend que la fenetre soit affichee. Appele avant show(), il attendait
    # en vain une seconde entiere a chaque lancement (diagnostic du
    # 24-11-2026).
    win.show()
    splash.finish(win)
    # Apres le splash : affiche avant, le message passerait sous lui.
    app_desktop.annoncer_premier_lancement(win)
    app_desktop.annoncer_recalages_a_verifier(win)
    # L'unique invitation « Votre avis », deux semaines apres le premier
    # lancement (voir avis.py).
    win.inviter_a_donner_son_avis()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
