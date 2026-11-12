"""Corrections d'avant la sortie (12-11-2026), tirees de l'audit « nouvel
utilisateur » du 11-11-2026. Chaque test a d'abord ete vu en echec.

N1  : rien ne rappelait que les euros venaient de l'installation d'exemple.
N8  : « Importer la production » acceptait un fichier de consommation.
N11 : une annee mal tapee (1926, 2006) etait acceptee dans la Saisie.
N16 : trois fautes dans config.yaml donnaient un message en anglais.
N17 : la Saisie ne comprenait que JJ/MM/AAAA.

Toutes les valeurs sont inventees.
"""
from __future__ import annotations

import shutil
from datetime import date
from types import SimpleNamespace

import pytest

import data_loaders as dl
import imports_releves
import reglages

pytest.importorskip("PySide6")

from conftest import detruire  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel, QPushButton  # noqa: E402

import app_desktop  # noqa: E402
import gui_theme  # noqa: E402
import views.saisie as saisie_module  # noqa: E402
from demo_releves import ecrire_releves_demo  # noqa: E402
from views.saisie import SaisieView  # noqa: E402

JOUR_J = date(2026, 11, 12)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


# ---------------------------------------------------------------------------
# N17 : les ecritures courantes d'une date
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tape", [
    "05/11/2026", "5/11/2026", "05-11-2026", "05.11.2026", "05/11/26",
    "5-11-26", "2026-11-05"])
def test_la_saisie_comprend_les_ecritures_courantes(tape):
    assert dl.lit_date_saisie(tape) == "05/11/2026"
    assert dl.normalise_date_saisie(tape, aujourdhui=JOUR_J) == "05/11/2026"


def test_un_jour_sans_annee_est_de_l_annee_en_cours():
    assert dl.lit_date_saisie("5/11", aujourdhui=JOUR_J) == "05/11/2026"
    assert dl.normalise_date_saisie("5/11", aujourdhui=JOUR_J) == "05/11/2026"


def test_un_jour_sans_annee_loin_dans_l_avenir_recule_d_un_an():
    # Le 10 janvier, « 20/12 » veut dire decembre dernier. Meme regle que
    # Recharges VE : au-dela de six mois dans l'avenir seulement, pour
    # qu'une faute de frappe de deux jours ne devienne pas une date vieille
    # d'un an.
    debut_janvier = date(2026, 1, 10)
    assert dl.lit_date_saisie("20/12", aujourdhui=debut_janvier) == "20/12/2025"
    assert dl.lit_date_saisie("12/01", aujourdhui=debut_janvier) == "12/01/2026"


@pytest.mark.parametrize("tape", [
    "2026", "01/2026", "05112026", "5 nov 2026", "32/01/2026", "05/13/2026",
    "5/11/026"])
def test_une_date_incomplete_reste_refusee(tape):
    # « 2026 » ou « 01/2026 » ecrasaient le 1er janvier : toujours refuses.
    assert dl.lit_date_saisie(tape, aujourdhui=JOUR_J) is None
    with pytest.raises(ValueError):
        dl.normalise_date_saisie(tape, aujourdhui=JOUR_J)


def test_les_imports_ne_lisent_pas_les_annees_a_deux_chiffres():
    # La tolerance vaut pour ce qu'on tape, pas pour un fichier : « 05/11/26 »
    # dans un export pourrait etre une date a l'americaine ou un autre siecle.
    assert imports_releves._parse_date_any("05/11/26") is None
    assert imports_releves._parse_date_any("05-11-2026") is None


# ---------------------------------------------------------------------------
# N11 : l'annee mal tapee
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("tape", ["05/11/1926", "05/11/0026", "05/11/1999"])
def test_une_annee_d_avant_2000_est_refusee(tape):
    with pytest.raises(ValueError) as refus:
        dl.normalise_date_saisie(tape, aujourdhui=JOUR_J)
    assert "ancienne" in str(refus.value)
    assert "année" in str(refus.value)


CSV_DEPART = (
    "Date;Prod_Jour;Inj_Jour;Conso_réseau_Jour;Conso_HC;Conso_HP\n"
    "01/05/2026;20,5;15,2;3,1;1,0;2,1\n"
    "02/05/2026;18;12;2;1,5;1,6\n"
    "03/05/2026;19;13;2,5;1,2;1,3\n"
)


@pytest.fixture
def vue(qapp, tmp_path):
    """La Saisie branchee sur un fichier jetable (ligne 0 = ligne neuve)."""
    csv = tmp_path / "Releves-pv.csv"
    csv.write_text(CSV_DEPART, encoding="utf-8")
    data = SimpleNamespace(releves_path=str(csv), current_period="all",
                           puissance_kwc=6.0)
    v = SaisieView(data, gui_theme.LIGHT)
    v.populate("all")
    yield v
    detruire(v)


def _cellule(vue, ligne: int, colonne: str, texte: str) -> None:
    vue.table.item(ligne, vue.COLS.index(colonne)).setText(texte)


def _dates_du_fichier(vue) -> list[str]:
    return [r["Date"] for r in dl.read_releves_raw(vue.data.releves_path)]


def test_la_date_tapee_avec_des_tirets_est_gardee(vue):
    # Avant : « 04-05-2026 » etait rejetee, la date proposee revenait, et
    # les valeurs partaient sur un autre jour que celui voulu.
    _cellule(vue, 0, "Date", "30-04-2026")
    assert vue.table.item(0, 0).text() == "30/04/2026"
    _cellule(vue, 0, "Prod_Jour", "17,5")
    assert vue._enregistrer()
    lignes = {r["Date"]: r for r in dl.read_releves_raw(vue.data.releves_path)}
    assert lignes["30/04/2026"]["Prod_Jour"] == "17,5"
    assert "04/05/2026" not in lignes


def test_une_date_tres_anterieure_au_premier_releve_est_demandee(
        vue, monkeypatch):
    # 2006 au lieu de 2026 : vingt ans de jours vides s'ajoutaient aux
    # calculs, sans un mot. La question est posee ; refusee, rien n'est ecrit.
    questions = []

    def refuser(parent, titre, message, action, **options):
        questions.append((titre, message, action))
        return False

    monkeypatch.setattr(saisie_module, "confirmer", refuser)
    _cellule(vue, 0, "Date", "04/05/2006")
    _cellule(vue, 0, "Prod_Jour", "17,5")
    assert not vue._enregistrer()
    assert _dates_du_fichier(vue) == ["01/05/2026", "02/05/2026", "03/05/2026"]
    assert len(questions) == 1
    titre, message, action = questions[0]
    assert "04/05/2006" in message and "01/05/2026" in message
    assert "année" in message


def test_une_date_tres_anterieure_confirmee_est_enregistree(vue, monkeypatch):
    monkeypatch.setattr(saisie_module, "confirmer",
                        lambda *a, **k: True)
    _cellule(vue, 0, "Date", "04/05/2024")
    _cellule(vue, 0, "Prod_Jour", "17,5")
    assert vue._enregistrer()
    assert "04/05/2024" in _dates_du_fichier(vue)


def test_la_veille_du_premier_releve_ne_pose_aucune_question(vue, monkeypatch):
    # Remonter son historique jour apres jour est normal.
    def interdit(*a, **k):
        raise AssertionError("aucune question attendue")

    monkeypatch.setattr(saisie_module, "confirmer", interdit)
    _cellule(vue, 0, "Date", "30/04/2026")
    _cellule(vue, 0, "Prod_Jour", "17,5")
    assert vue._enregistrer()
    assert "30/04/2026" in _dates_du_fichier(vue)


# ---------------------------------------------------------------------------
# N8 : un fichier de consommation donne au bouton « Importer la production »
# ---------------------------------------------------------------------------

CONSO_ENEDIS = (
    "Identifiant PRM;Type de donnees;Date de debut;Date de fin;"
    "Grandeur physique;Grandeur metier;Etape metier;Unite\n"
    "01234567890123;Consommation journaliere;01/10/2026;04/10/2026;"
    "Energie active;Consommation;Comptage Brut;Wh\n"
    "Horodate;Valeur\n"
    "2026-10-01T00:00:00+02:00;12000\n"
    "2026-10-02T00:00:00+02:00;12500\n"
)


def test_le_bouton_production_refuse_un_fichier_de_consommation(tmp_path):
    fichier = tmp_path / "Enedis_Conso_Jour.csv"
    fichier.write_text(CONSO_ENEDIS, encoding="utf-8")
    with pytest.raises(ValueError) as refus:
        dl.parse_enphase_fichier(str(fichier), [])
    message = str(refus.value)
    assert "consommation" in message
    assert "« Importer achat au réseau / injection… »" in message


@pytest.mark.parametrize("entete", [
    "Date/Heure;Énergie produite (Wh)\n",
    "Date;Production (kWh);Consommation (kWh)\n",
    "",
])
def test_le_bouton_production_lit_toujours_un_fichier_de_production(
        tmp_path, entete):
    # Un rapport qui parle de production (meme a cote de la consommation),
    # ou sans en-tete du tout, passe comme avant.
    fichier = tmp_path / "production.csv"
    valeurs = ("12500" if "Wh)" in entete and "kWh" not in entete else "12,5")
    fichier.write_text(
        entete + f"01/10/2026;{valeurs}\n02/10/2026;{valeurs}\n",
        encoding="utf-8")
    lu = dl.parse_enphase_fichier(str(fichier), [])
    assert lu["Prod_Jour"]["01/10/2026"] == "12,5"


# ---------------------------------------------------------------------------
# N16 : « Démarrage impossible » en francais
# ---------------------------------------------------------------------------

def _config_abimee(tmp_path, avant: str, apres: str) -> dict:
    modele = app_desktop.CONFIG_PATH.read_text(encoding="utf-8")
    assert avant in modele
    chemin = tmp_path / "config.yaml"
    chemin.write_text(modele.replace(avant, apres), encoding="utf-8")
    return app_desktop.normaliser_config(app_desktop._lire_yaml(chemin))


@pytest.mark.parametrize("avant, apres, attendus", [
    ("prix_hp: 0.2200", "prix_hp: ", ["heures pleines", "manque"]),
    ("prix_hp: 0.2200", "prix_hp: vingt-deux",
     ["heures pleines", "« vingt-deux »", "nombre"]),
    ("abonnement: 20.00", "abonnement: vingt",
     ["abonnement", "« vingt »", "nombre"]),
    ('- "22:00-06:00"', '- "22h-6h"',
     ["« 22h-6h »", "22:00-06:00", "heures creuses"]),
])
def test_une_faute_dans_config_yaml_est_dite_en_francais(
        tmp_path, avant, apres, attendus):
    cfg = _config_abimee(tmp_path, avant, apres)
    with pytest.raises(RuntimeError) as refus:
        app_desktop.verifier_config(cfg)
    message = str(refus.value)
    for mot in attendus:
        assert mot in message, message
    assert "config.yaml" in message
    # Ni anglais ni jargon de Python.
    for jargon in ("float", "could not", "does not match", "TypeError",
                   "None"):
        assert jargon not in message, message


def test_le_modele_livre_passe_le_controle(tmp_path):
    cfg = _config_abimee(tmp_path, "prix_hp: 0.2200", "prix_hp: 0,2200")
    app_desktop.verifier_config(cfg)  # la virgule francaise reste admise


# ---------------------------------------------------------------------------
# N1 : le rappel « réglages d'exemple »
# ---------------------------------------------------------------------------

def _cfg_modele() -> dict:
    return app_desktop.normaliser_config(
        app_desktop._lire_yaml(app_desktop.CONFIG_PATH))


def test_le_modele_livre_est_reconnu_comme_exemple():
    restes = reglages.restes_du_modele(_cfg_modele())
    assert len(restes) == 2
    assert any("installation" in r for r in restes)
    assert any("prix" in r for r in restes)


def test_des_reglages_remplis_ne_sont_plus_un_exemple():
    cfg = _cfg_modele()
    cfg["installation"]["puissance_kwc"] = 4.5
    cfg["tarifs_reseau"]["contrat_hphc"]["periodes"][0]["prix_hp"] = 0.21
    assert reglages.restes_du_modele(cfg) == []


def test_un_seul_des_deux_blocs_rempli_est_dit(tmp_path):
    cfg = _cfg_modele()
    cfg["installation"]["cout_total_eur"] = 12000.0
    restes = reglages.restes_du_modele(cfg)
    assert len(restes) == 1 and "prix" in restes[0]


def test_une_config_incomplete_ne_plante_pas_le_rappel():
    assert reglages.restes_du_modele({}) == []
    assert reglages.restes_du_modele({"installation": None}) == []


def _fenetre(tmp_path, monkeypatch, modifier=None):
    """La fenetre d'un utilisateur qui a des releves (inventes)."""
    shutil.copy(app_desktop.CONFIG_PATH, tmp_path / "config.yaml")
    monkeypatch.setattr(app_desktop, "BASE_DIR", tmp_path)
    monkeypatch.setattr(app_desktop, "CONFIG_PATH", tmp_path / "config.yaml")
    monkeypatch.setattr(app_desktop, "CONFIG_LOCAL_PATH",
                        tmp_path / "config-local.yaml")
    ecrire_releves_demo(tmp_path / "Releves-pv.csv",
                        debut=date(2026, 9, 1), fin=date(2026, 10, 31))
    cfg = app_desktop.normaliser_config(
        app_desktop._lire_yaml(tmp_path / "config.yaml"))
    if modifier:
        modifier(cfg)
    data = app_desktop.build_dataset(cfg)
    assert not data.df.empty
    prefs = QSettings(str(tmp_path / "prefs.ini"), QSettings.Format.IniFormat)
    return app_desktop.MainWindow(data, prefs)


def _textes(vue) -> str:
    return " ".join(lbl.text() for lbl in vue.findChildren(QLabel))


@pytest.mark.parametrize("page", ["dashboard", "accounts"])
def test_le_rappel_s_affiche_tant_que_les_reglages_sont_l_exemple(
        qapp, tmp_path, monkeypatch, page):
    win = _fenetre(tmp_path, monkeypatch)
    try:
        win._switch_view(page)
        vue = win.views[page]
        rappel = vue.findChild(QLabel, "RappelReglagesExemple")
        assert rappel is not None, _textes(vue)
        assert "exemple" in rappel.text()
        assert "euros" in rappel.text()
        boutons = [b.text() for b in vue.findChildren(QPushButton)]
        assert "Remplir mes réglages" in boutons
    finally:
        detruire(win)


@pytest.mark.parametrize("page", ["dashboard", "accounts"])
def test_le_rappel_disparait_une_fois_les_reglages_remplis(
        qapp, tmp_path, monkeypatch, page):
    def remplir(cfg):
        cfg["installation"]["puissance_kwc"] = 4.5
        cfg["tarifs_reseau"]["contrat_hphc"]["periodes"][0]["prix_hp"] = 0.21

    win = _fenetre(tmp_path, monkeypatch, remplir)
    try:
        win._switch_view(page)
        assert win.views[page].findChild(
            QLabel, "RappelReglagesExemple") is None
    finally:
        detruire(win)


def test_la_reference_de_l_installation_suit_le_config_livre():
    # Une seule source : si le modele change, ce test le dit.
    installation = _cfg_modele()["installation"]
    assert reglages.est_l_installation_du_modele(installation)
