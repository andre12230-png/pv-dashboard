"""Le portrait de l'auteur doit être embarqué dans l'exe.

Bug constaté le 23-11-2026 : l'exe installé du Photovoltaïque ouvrait
« À propos de l'auteur » sans image, parce que la construction (le script
.bat ; le .spec est regénéré à chaque construction et ignoré par git) ne
joignait pas auteur.png. Pécule et Recharges VE le joignent par --add-data ;
la fenêtre le cherche ensuite à côté du module (dossier _internal de l'exe).
"""
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent


def test_le_portrait_existe_dans_le_projet():
    assert (RACINE / "auteur.png").is_file()


def test_le_script_de_construction_joint_le_portrait():
    bat = (RACINE / "Construire-Exe.bat").read_text(encoding="utf-8", errors="replace")
    assert "--add-data" in bat and "auteur.png;." in bat
