"""Page Statistiques : relecture du 01/10/2026 (capture de l'auteur).

Jeu invente : mise en service le 29/04/2022, releves jusqu'au 29/09/2026,
18 kWh produits chaque jour sur 6 kWc. Cinq annees, dont deux partielles.

    py -m pytest tests/test_statistiques.py
"""
from __future__ import annotations

import math
from types import SimpleNamespace

import pandas as pd
import pytest

pytest.importorskip("PySide6")

from conftest import detruire  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from gui_theme import LIGHT, _contraste  # noqa: E402
from gui_widgets import KpiCard, MplCanvas  # noqa: E402
from views.stats import StatsView  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def vue(qapp):
    jours = pd.date_range("2022-04-29", "2026-09-29", freq="D")
    df = pd.DataFrame({"production_kwh": 18.0, "autoconsommation_kwh": 7.0,
                       "injection_kwh": 11.0, "soutirage_kwh": 9.0}, index=jours)
    data = SimpleNamespace(df=df, cfg={"installation": {"puissance_kwc": 6.0}})
    v = StatsView(data, LIGHT)
    v.populate("all")
    yield v
    detruire(v)


def _axes(vue):
    barres, courbes = (c.fig.axes[0] for c in vue.findChildren(MplCanvas))
    return barres, courbes


def test_la_legende_des_courbes_tient_dans_le_graphique(vue):
    """Cinq annees sur une ligne : la derniere s'affichait « 20. ».
    Depuis le 16/10/2026, l'annee la plus recente et le resume des autres."""
    _barres, courbes = _axes(vue)
    canvas = courbes.figure.canvas
    legende = courbes.get_legend()
    assert [t.get_text() for t in legende.get_texts()] == [
        "2026", "Moyenne des autres années", "Écart des autres années"]
    # 4,73 pouces : la largeur reelle de la carte a 1 280 px (mesuree le
    # 16/10/2026) ; « Écart des autres année » y perdait son « s ». 4,4 :
    # une fenetre un peu plus etroite.
    for largeur in (5, 4.73, 4.4):
        canvas.figure.set_size_inches(largeur, 3.2)
        canvas.draw()
        cadre = legende.get_window_extent(canvas.get_renderer())
        assert cadre.x0 >= 0 and cadre.x1 <= canvas.figure.bbox.width, largeur


def test_un_mois_incomplet_n_est_pas_trace(vue):
    """Avril 2022 (2 jours, mise en service le 29) tire la courbe vers zero ;
    septembre 2026 n'a que 29 jours sur 30. Ni l'un ni l'autre n'est trace,
    et une phrase le dit."""
    _barres, courbes = _axes(vue)
    lignes = {ligne.get_label(): ligne for ligne in courbes.get_lines()}
    # Depuis le 16/10/2026, 2022 n'a plus sa courbe : elle compte dans la
    # moyenne des autres annees, sans son avril de deux jours.
    moyenne = dict(zip(lignes["Moyenne des autres années"].get_xdata(),
                       lignes["Moyenne des autres années"].get_ydata(), strict=True))
    assert moyenne[4] == pytest.approx(30 * 18)   # avril 2023 a 2025 seuls
    assert moyenne[5] == pytest.approx(31 * 18)   # mai, 2022 compris
    septembre_2026 = dict(zip(lignes["2026"].get_xdata(),
                              lignes["2026"].get_ydata(), strict=True))
    assert math.isnan(septembre_2026[9])
    textes = " ".join(lbl.text() for lbl in vue.findChildren(QLabel))
    assert "incomplets" in textes


def test_les_milliers_sont_separes(vue):
    """« 1181 », « 8000 » : les milliers se separent, comme « 1 200 » sur la
    meme ligne et partout ailleurs."""
    barres, courbes = _axes(vue)
    for ax in (barres, courbes):
        assert ax.yaxis.get_major_formatter()(8000, 0) == "8\xa0000"
    valeurs = [c.value.text() for c in vue.findChildren(KpiCard)]
    assert "1\xa0095" in valeurs                       # 365 x 18 / 6
    textes = " ".join(lbl.text() for lbl in vue.findChildren(QLabel))
    # 2023, 2024 (bissextile : 1 098) et 2025 : moyenne 1 096.
    assert "moyenne des années complètes : 1\xa0096\xa0kWh/kWc/an" in textes


def test_les_courbes_se_detachent_du_fond(vue):
    """Sans chiffre a cote, une courbe tient 3 pour 1 sur l'ivoire (charte) :
    l'orange de 2022 faisait 2,0 et le bleu clair de 2023, 2,6. Depuis le
    16/10/2026, la courbe jaune porte son chiffre a chaque mois : seule la
    moyenne, sans chiffre, doit tenir 3 pour 1."""
    from matplotlib.colors import to_hex
    _barres, courbes = _axes(vue)
    sans_chiffre = [ligne for ligne in courbes.get_lines()
                    if ligne.get_label().startswith("Moyenne")]
    assert sans_chiffre
    for ligne in sans_chiffre:
        couleur = to_hex(ligne.get_color())
        assert _contraste(couleur, LIGHT["bg_carte"]) >= 3, (ligne.get_label(),
                                                             couleur)


def test_l_unite_du_rendement_s_ecrit_d_une_seule_facon(vue):
    """« (kWh / kWc / AN) » : l'« an » passait en capitales, et l'unite
    s'ecrivait de trois facons sur la page."""
    titres = [lbl.text() for lbl in vue.findChildren(QLabel, "SectionTitle")]
    assert "RENDEMENT SPÉCIFIQUE (kWh/kWc/an)" in titres
    assert not [t for t in titres if "AN)" in t or "kWh / kWc" in t]


def test_les_tuiles_de_rendement_ont_la_meme_largeur(vue, qapp):
    """Les annees partielles, au sous-titre plus long, prenaient plus de
    place que les annees completes : on les voyait d'abord."""
    vue.setAttribute(Qt.WA_DontShowOnScreen, True)
    vue.resize(1100, 900)
    vue.show()
    for _ in range(10):
        qapp.processEvents()
    largeurs = {c.width() for c in vue.findChildren(KpiCard)}
    assert max(largeurs) - min(largeurs) <= 2, largeurs


def test_une_annee_avec_un_jour_sans_releve_est_partielle(qapp):
    """Défaut de l'audit du 03/11/2026, resté sur le rendement : 2025, à qui
    il manque le 15/02 (compté 0 kWh), passait pour une année complète, sans
    un mot, et tirait la « moyenne des années complètes » vers le bas."""
    jours = pd.date_range("2024-01-01", "2025-12-31", freq="D")
    df = pd.DataFrame({"production_kwh": 18.0, "production_absente": 0.0,
                       "autoconsommation_kwh": 7.0, "injection_kwh": 11.0,
                       "soutirage_kwh": 9.0}, index=jours)
    df.loc["2025-02-15", ["production_kwh", "production_absente"]] = [0.0, 1.0]
    data = SimpleNamespace(df=df, cfg={"installation": {"puissance_kwc": 6.0}})
    v = StatsView(data, LIGHT)
    v.populate("all")
    try:
        tuiles = {c.label.text(): c.sub.text() for c in v.findChildren(KpiCard)}
        titre_2025 = [t for t in tuiles if "2025" in t]
        assert titre_2025 and "partielle" in titre_2025[0].lower(), tuiles
        assert "1\xa0jour sans relevé" in tuiles[titre_2025[0]]
        assert "hors moyenne" in tuiles[titre_2025[0]]
        # La moyenne ne garde que 2024 : 366 x 18 / 6 = 1 098.
        textes = " ".join(lbl.text() for lbl in v.findChildren(QLabel))
        assert "moyenne des années complètes : 1\xa0098\xa0kWh/kWc/an" in textes
        barres, _courbes = _axes(v)
        etiquettes = [t.get_text() for t in barres.get_xticklabels()]
        assert etiquettes == ["2024", "2025\n(partielle)"]
    finally:
        detruire(v)


def test_les_deux_axes_disent_kwh(vue):
    barres, courbes = _axes(vue)
    assert barres.get_ylabel() == courbes.get_ylabel() == "kWh"


def test_sans_mois_complet_la_carte_le_dit(qapp):
    """Audit du 04/10/2026 : une semaine de releves donnait un graphique
    vide, legende « 2026 » et axe « 0, 0, 0, −0 »."""
    jours = pd.date_range("2026-09-15", "2026-09-21", freq="D")
    df = pd.DataFrame({"production_kwh": 18.0, "autoconsommation_kwh": 7.0,
                       "injection_kwh": 11.0, "soutirage_kwh": 9.0}, index=jours)
    v = StatsView(SimpleNamespace(df=df, cfg={"installation": {"puissance_kwc": 6.0}}),
                  LIGHT)
    v.populate("all")
    textes = " ".join(lbl.text() for lbl in v.findChildren(QLabel))
    assert "premier mois complet" in textes
    assert len(v.findChildren(MplCanvas)) == 1     # plus de graphique vide
    detruire(v)
