"""Démarrage de l'exe : deux secondes perdues à chaque lancement (diagnostic
du 24-11-2026, exe d'essai profilé).

1. `splash.finish(win)` appelé AVANT `win.show()` : Qt attend que la fenêtre
   paraisse, en vain, puis abandonne au bout d'une seconde.
2. Dans l'exe, le crochet matplotlib de PyInstaller range le cache de
   matplotlib dans un dossier temporaire effacé à la fermeture : la liste des
   polices de Windows était refaite à chaque lancement (une seconde).
"""

import ast
import os
from pathlib import Path

import run

SOURCE_RUN = Path(run.__file__).read_text(encoding="utf-8")


def _appels_dans_main() -> list[str]:
    """Les appels de main(), dans l'ordre du texte : « win.show »,
    « splash.finish », « _cache_matplotlib_durable »…"""
    arbre = ast.parse(SOURCE_RUN)
    main = next(n for n in arbre.body
                if isinstance(n, ast.FunctionDef) and n.name == "main")
    appels = []
    for noeud in ast.walk(main):
        if isinstance(noeud, ast.Call):
            f = noeud.func
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                appels.append((noeud.lineno, f"{f.value.id}.{f.attr}"))
            elif isinstance(f, ast.Name):
                appels.append((noeud.lineno, f.id))
    return [nom for _, nom in sorted(appels)]


def _ligne_de_l_import(module: str) -> int:
    main = next(n for n in ast.parse(SOURCE_RUN).body
                if isinstance(n, ast.FunctionDef) and n.name == "main")
    for noeud in ast.walk(main):
        if isinstance(noeud, ast.Import) and any(
                a.name == module for a in noeud.names):
            return noeud.lineno
    raise AssertionError(f"import {module} introuvable dans main()")


def test_fenetre_affichee_avant_de_fermer_l_ecran_d_attente():
    appels = _appels_dans_main()
    assert "win.show" in appels and "splash.finish" in appels
    assert appels.index("win.show") < appels.index("splash.finish")


def test_cache_matplotlib_prepare_avant_d_importer_l_appli():
    """matplotlib lit MPLCONFIGDIR à son chargement : il faut le poser avant
    `import app_desktop`, qui charge matplotlib."""
    main = next(n for n in ast.parse(SOURCE_RUN).body
                if isinstance(n, ast.FunctionDef) and n.name == "main")
    lignes = [n.lineno for n in ast.walk(main)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
              and n.func.id == "_cache_matplotlib_durable"]
    assert lignes, "main() n'appelle pas _cache_matplotlib_durable()"
    assert min(lignes) < _ligne_de_l_import("app_desktop")


def test_exe_range_le_cache_dans_un_dossier_qui_reste(monkeypatch, tmp_path):
    monkeypatch.setattr(run.sys, "frozen", True, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    # Ce que pose le crochet de PyInstaller : un dossier temporaire.
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "temporaire"))
    run._cache_matplotlib_durable()
    attendu = tmp_path / "pv-dashboard-cache" / "matplotlib"
    assert os.environ["MPLCONFIGDIR"] == str(attendu)
    assert attendu.is_dir()


def test_hors_exe_rien_ne_change(monkeypatch, tmp_path):
    """Lancé depuis le code, matplotlib garde déjà son cache : on n'y touche
    pas."""
    monkeypatch.delattr(run.sys, "frozen", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("MPLCONFIGDIR", raising=False)
    run._cache_matplotlib_durable()
    assert "MPLCONFIGDIR" not in os.environ
    assert not (tmp_path / "pv-dashboard-cache").exists()


def test_dossier_impossible_a_creer_garde_le_dossier_temporaire(
        monkeypatch, tmp_path):
    """Si le dossier ne peut pas être créé, l'appli démarre quand même, comme
    avant (cache temporaire)."""
    monkeypatch.setattr(run.sys, "frozen", True, raising=False)
    bloquant = tmp_path / "fichier"
    bloquant.write_text("x", encoding="utf-8")   # un fichier, pas un dossier
    monkeypatch.setenv("LOCALAPPDATA", str(bloquant))
    monkeypatch.setenv("MPLCONFIGDIR", str(tmp_path / "temporaire"))
    run._cache_matplotlib_durable()
    assert os.environ["MPLCONFIGDIR"] == str(tmp_path / "temporaire")
