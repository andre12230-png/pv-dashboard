"""Le tableau de bord graphique (v1.30.0) : jauge, barres, badge N-1.

Demande de l'auteur le 14/09/2026 : un tableau de bord « plus graphique,
moins austere ». Ces tests gardent les trois elements dessines a la main et
le badge de comparaison, qui doit compter comme l'onglet Comparaison N vs N-1.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QLabel  # noqa: E402

from gui_theme import LIGHT  # noqa: E402
from gui_widgets import BarreRepartition, Jauge, MiniBarres  # noqa: E402


@pytest.fixture(scope="module")
def qapp():
    yield QApplication.instance() or QApplication([])


# -----------------------------------------------------------------------------
# Les elements dessines
# -----------------------------------------------------------------------------


def test_la_jauge_reste_entre_0_et_100(qapp):
    assert Jauge(1.7, "#e8b21f", "#333", "#fff").ratio == 1.0
    assert Jauge(-0.2, "#e8b21f", "#333", "#fff").ratio == 0.0


@pytest.mark.parametrize("fabrique", [
    lambda: Jauge(0.39, "#e8b21f", "#333", "#fff", "de soleil"),
    lambda: Jauge(0.0, "#e8b21f", "#333", "#fff"),
    lambda: BarreRepartition([("Consommé 121 kWh", 121, "#199e70"),
                              ("Vendu 179 kWh", 179, "#3987e5")]),
    lambda: BarreRepartition([("Rien", 0, "#199e70"), ("Rien", 0, "#3987e5")]),
    lambda: BarreRepartition([("Tout", 10, "#199e70"), ("Rien", 0, "#3987e5")]),
    lambda: MiniBarres([25.8, 13.0, 24.1], "#e8b21f"),
    lambda: MiniBarres([], "#e8b21f"),
    lambda: MiniBarres([0.0, 0.0], "#e8b21f"),
])
def test_chaque_element_se_dessine_sans_erreur(qapp, fabrique):
    """Y compris a vide : un mois sans soleil ne doit rien faire planter."""
    element = fabrique()
    element.resize(300, element.height())
    assert not element.grab().isNull()


# -----------------------------------------------------------------------------
# Le badge « +24 % par rapport à septembre 2025 »
# -----------------------------------------------------------------------------


def _vue(df: pd.DataFrame):
    from types import SimpleNamespace

    from views.dashboard import DashboardView
    donnees = SimpleNamespace(df=df, start_oa=pd.Timestamp("2022-06-28").date(),
                              vend=True, acheteur="EDF OA")
    vue = DashboardView.__new__(DashboardView)
    vue.data, vue.theme = donnees, LIGHT
    return vue


def _serie(debut: str, fin: str, kwh: float) -> pd.DataFrame:
    jours = pd.date_range(debut, fin, freq="D")
    return pd.DataFrame({"production_kwh": kwh}, index=jours)


def test_un_mois_en_cours_est_compare_aux_memes_dates(qapp):
    """Septembre releve jusqu'au 13 : on le compare au 1er-13 septembre de
    l'an passe, pas au mois entier (qui donnerait une baisse trompeuse)."""
    df = pd.concat([_serie("2025-09-01", "2025-09-30", 10.0),
                    _serie("2026-09-01", "2026-09-13", 12.0)])
    vue = _vue(df)
    mois = df[df.index >= "2026-09-01"]
    badge = vue._badge_n1(mois, "month-2026-09", mois["production_kwh"].sum())
    assert isinstance(badge, QLabel)
    # « par rapport à » et non « vs » (anglicisme, relecture du 29/09/2026)
    assert badge.text() == "+20\xa0% par rapport à septembre 2025"


def _axe_des_jours(carte):
    """Le trace matplotlib de la carte « Production jour par jour »."""
    from gui_widgets import MplCanvas
    return carte.findChildren(MplCanvas)[0].fig.axes[0]


def test_un_mois_se_lit_jour_par_jour_a_plat(qapp):
    """Charte du 29/09/2026 : raccourcir avant de tourner. Sur un seul mois,
    chaque barre porte son numero de jour, a l'horizontale, sans en sauter ;
    le mois est ecrit une fois sous l'axe (c'etait « 01/09 » a 45°, un jour
    sur deux)."""
    df = _serie("2026-09-01", "2026-09-28", 20.0)
    ax = _axe_des_jours(_vue(df)._carte_production_jours(df))
    etiquettes = ax.get_xticklabels()
    assert [t.get_text() for t in etiquettes] == [str(j) for j in range(1, 29)]
    assert all(t.get_rotation() == 0 for t in etiquettes)
    assert ax.get_xlabel() == "Septembre 2026"


def test_sur_deux_mois_la_date_garde_son_mois(qapp):
    """A cheval sur deux mois, le jour seul serait ambigu : « 25/08 »."""
    df = _serie("2026-08-20", "2026-09-13", 20.0)
    ax = _axe_des_jours(_vue(df)._carte_production_jours(df))
    textes = [t.get_text() for t in ax.get_xticklabels()]
    assert textes[0] == "20/08" and all("/" in t for t in textes)


def test_le_meilleur_jour_est_signale(qapp):
    """Etape 2 : la production jour par jour met en valeur le meilleur jour."""
    df = _serie("2026-09-01", "2026-09-13", 20.0)
    df.loc["2026-09-03", "production_kwh"] = 25.8
    carte = _vue(df)._carte_production_jours(df)
    textes = " ".join(lbl.text() for lbl in carte.findChildren(QLabel))
    assert "Meilleur jour 03/09" in textes
    assert "25,8\xa0kWh" in textes


def test_une_annee_se_lit_semaine_par_semaine(qapp):
    df = _serie("2025-01-01", "2025-12-31", 10.0)
    carte = _vue(df)._carte_production_jours(df)
    textes = " ".join(lbl.text() for lbl in carte.findChildren(QLabel))
    assert "SEMAINE PAR SEMAINE" in textes.upper()


def test_amortissement_additionne_ventes_economies_et_primes_versees():
    """Un seul calcul pour la Synthese financiere et le tableau de bord."""
    from types import SimpleNamespace

    import calculations as calc
    from views._helpers import amortissement

    debut = pd.Timestamp("2022-06-28").date()
    jours = pd.date_range("2022-06-28", "2024-06-27", freq="D")
    df = pd.DataFrame({"revenu_vente_eur": 1.0, "economie_eur": 2.0},
                      index=jours)
    df["annee_oa"] = calc.assign_oa_year(df.index, debut).values
    oa = calc.OAConfig(type="surplus", prix_kwh=0.1, prime_par_kwc=300.0,
                       prime_duree=5, duree_contrat=20)
    donnees = SimpleNamespace(
        df=df, oa=oa, start_oa=debut,
        cfg={"installation": {"puissance_kwc": 6.0, "cout_total_eur": 20000.0}})
    am = amortissement(donnees)
    assert am["recupere"] == pytest.approx(
        3.0 * len(df) + am["prime_versee"])
    assert am["prime_totale"] == pytest.approx(
        calc.prime_annuelle(6.0, oa) * 5)
    assert am["roi_an"] == pytest.approx(
        (20000.0 - am["prime_totale"]) / am["gains_an"])


def test_les_gains_d_avant_le_premier_releve_comptent():
    """Audit « nouvel utilisateur » du 11/11/2026, N2 : panneaux plus anciens
    que les relevés (Enedis ne rend que 36 mois). Tout le coût était retiré,
    mais rien de ce qui avait été récupéré avant le premier relevé n'était
    compté : bilan très négatif, faux. Montants inventés et ronds."""
    from types import SimpleNamespace

    import calculations as calc
    from views._helpers import amortissement

    debut = pd.Timestamp("2022-06-28").date()
    jours = pd.date_range("2025-06-28", "2026-06-27", freq="D")
    df = pd.DataFrame({"revenu_vente_eur": 1.0, "economie_eur": 2.0},
                      index=jours)
    df["annee_oa"] = calc.assign_oa_year(df.index, debut).values
    oa = calc.OAConfig(type="surplus", prix_kwh=0.1, prime_par_kwc=0.0,
                       prime_duree=0, duree_contrat=20)
    installation = {"puissance_kwc": 6.0, "cout_total_eur": 10000.0}
    sans = amortissement(SimpleNamespace(df=df, oa=oa, start_oa=debut,
                                         cfg={"installation": installation}))
    avec = amortissement(SimpleNamespace(
        df=df, oa=oa, start_oa=debut,
        cfg={"installation": {**installation, "gains_avant_releves_eur": 3000.0}}))
    assert avec["gains_avant_releves"] == 3000.0
    assert avec["recupere"] == pytest.approx(sans["recupere"] + 3000.0)
    # Un ancien config.yaml, sans la ligne : rien ne change.
    assert sans["gains_avant_releves"] == 0.0
    # Le capital qui reste a rembourser en tient compte, donc la date aussi.
    assert avec["reste_a_amortir"] == pytest.approx(sans["reste_a_amortir"] - 3000.0)


def test_les_primes_se_comptent_d_apres_le_contrat():
    """N2, second volet : « 0/5 versements » alors que les cinq étaient
    touchées, parce que seules les années de contrat présentes dans les
    relevés comptaient. Contrat de 2021, relevés depuis juin 2025."""
    from datetime import date
    from types import SimpleNamespace

    import calculations as calc
    from views._helpers import amortissement

    debut = date(2021, 6, 28)
    jours = pd.date_range("2025-06-28", "2026-06-27", freq="D")
    df = pd.DataFrame({"revenu_vente_eur": 1.0, "economie_eur": 2.0},
                      index=jours)
    df["annee_oa"] = calc.assign_oa_year(df.index, debut).values
    oa = calc.OAConfig(type="surplus", prix_kwh=0.1, prime_par_kwc=100.0,
                       prime_duree=5, duree_contrat=20)
    am = amortissement(SimpleNamespace(
        df=df, oa=oa, start_oa=debut,
        cfg={"installation": {"puissance_kwc": 6.0, "cout_total_eur": 10000.0}}))
    # Les cinq annees du contrat sont finies le 27/06/2026.
    assert am["nb_primes_versees"] == 5
    assert am["prime_versee"] == pytest.approx(600.0)


def test_pas_d_amortissement_sans_releve():
    from types import SimpleNamespace

    from views._helpers import amortissement
    assert amortissement(SimpleNamespace(df=pd.DataFrame())) is None


def test_la_part_du_vehicule_se_voit(qapp):
    """Avec des recharges, le reseau se partage en « maison » et
    « vehicule » dans la barre, et une ligne dit la part de la voiture (elle
    ne se voyait plus, reduite a une mention en petit texte gris)."""
    vue = _vue(_serie("2026-09-01", "2026-09-13", 20.0))
    carte = vue._carte_repartition(121.3, 178.7, 186.7, 308.0, 40.4, 59.6,
                                   39.4, 67.8, 8.75)
    barre_origine = carte.findChildren(BarreRepartition)[1]
    assert [libs[0].split(" ")[0] for libs, _, _ in barre_origine.segments] == \
        ["☀️", "🏠", "🚗"]
    assert barre_origine.segments[1][1] == pytest.approx(186.7 - 67.8)
    textes = " ".join(lbl.text() for lbl in carte.findChildren(QLabel))
    # Le total acheté au réseau est écrit, avec la part du véhicule dedans
    # (« Réseau, maison » seul faisait croire à un total).
    assert ("Acheté au réseau : 186,7\xa0kWh au total, "
            "dont 🚗 recharge du véhicule 67,8\xa0kWh") in textes
    assert "8,75\xa0€" in textes
    assert any("Réseau, hors véhicule" in libs[0]
               for libs, _, _ in barre_origine.segments)


# 985 px : la barre d'une fenetre de 1280 px (moitie de l'ecran de l'auteur)
@pytest.mark.parametrize("largeur", [985, 650, 450])
def test_le_vehicule_garde_un_libelle_en_moitie_d_ecran(qapp, largeur):
    """Fenetre en moitie d'ecran : le morceau « vehicule » (19 % de la barre)
    etait trop etroit pour « Reseau, vehicule 67,8 kWh » et restait muet
    (remarque de l'auteur, 17/09/2026). Il prend alors un libelle plus court."""
    vue = _vue(_serie("2026-09-01", "2026-09-16", 20.0))
    carte = vue._carte_repartition(147.0, 216.2, 214.9, 361.9, 40.5, 59.5,
                                   40.6, 67.8, 8.75)
    barre = carte.findChildren(BarreRepartition)[1]
    barre.resize(largeur, barre.height())
    affiches = barre.libelles_affiches()
    assert all(affiches), affiches
    # A 450 px, seule l'icone tient avec la police des tests (sans ecran)
    if largeur >= 650:
        assert "67,8" in affiches[2]


def test_sans_recharge_rien_ne_change(qapp):
    vue = _vue(_serie("2026-09-01", "2026-09-13", 20.0))
    carte = vue._carte_repartition(121.3, 178.7, 186.7, 308.0, 40.4, 59.6,
                                   39.4, 0.0)
    assert len(carte.findChildren(BarreRepartition)[1].segments) == 2
    textes = " ".join(lbl.text() for lbl in carte.findChildren(QLabel))
    assert "véhicule" not in textes


def test_chaque_pourcentage_dit_de_quoi_il_est_la_part(qapp):
    """Relecture du 29/09/2026 : « 38,3 % consomme sur place » et « 39,0 % de
    soleil » portaient sur les memes kWh, rapportes l'un a la production,
    l'autre a la consommation, sans le dire. Chaque legende nomme sa base."""
    vue = _vue(_serie("2026-09-01", "2026-09-13", 20.0))
    carte = vue._carte_repartition(121.3, 178.7, 186.7, 308.0, 40.4, 59.6,
                                   39.4, 0.0)
    textes = [lbl.text() for lbl in carte.findChildren(QLabel)]
    assert ("Sur 300,0\xa0kWh produits : 40,4\xa0% consommés sur place, "
            "59,6\xa0% vendus") in textes
    assert ("Sur 308,0\xa0kWh consommés : 39,4\xa0% de soleil, "
            "60,6\xa0% du réseau") in textes


def test_la_jauge_ne_repete_pas_son_chiffre(qapp):
    """Le 39 % de la jauge revenait dans la phrase d'a cote (« 39,0 % de ce
    que la maison consomme… ») : la phrase explique, la jauge chiffre."""
    carte = _vue(_serie("2026-09-01", "2026-09-13", 20.0))._carte_jauge(39.0)
    textes = " ".join(lbl.text() for lbl in carte.findChildren(QLabel))
    assert "vient de vos panneaux" in textes
    assert "%" not in textes


def test_pas_de_badge_sans_annee_precedente(qapp):
    df = _serie("2026-09-01", "2026-09-13", 12.0)
    vue = _vue(df)
    assert vue._badge_n1(df, "month-2026-09", 156.0) is None
    assert vue._badge_n1(df, "all", 156.0) is None

# -----------------------------------------------------------------------------
# Le bilan financier s'explique tout seul
# -----------------------------------------------------------------------------
#
# Question d'un utilisateur (18/09/2026) : « le dernier chiffre veut dire
# quoi ? Que l'on a depense en realite cette somme sur l'annee ? » Sa lecture
# etait juste, mais le sous-titre donnait la formule sans dire ce que le
# resultat signifie -- ni que les economies ne sont pas de l'argent recu.


def _cartes_du_bilan(revenu, eco, cout):
    """Refait les quatre cartes comme le tableau de bord, sans la vue."""
    from gui_widgets import KpiCard
    from views._helpers import fmt_eur
    bilan = revenu + eco - cout
    return KpiCard(
        "⚖️ Bilan net", fmt_eur(bilan, signed=True),
        ("ce que l'électricité vous coûte encore" if bilan < 0
         else "ce que le solaire vous rapporte, net"),
        "credit" if bilan >= 0 else "debit",
        aide=f"sorti de votre poche {fmt_eur(cout - revenu)}")


def test_la_carte_porte_une_infobulle(qapp):
    from gui_widgets import KpiCard
    carte = KpiCard("Essai", "12 €", "sous-titre", "credit", aide="explication")
    assert carte.toolTip() == "explication"


def test_une_carte_sans_infobulle_reste_muette(qapp):
    from gui_widgets import KpiCard
    assert KpiCard("Essai", "12 €").toolTip() == ""


def test_le_sous_titre_du_bilan_suit_le_signe(qapp):
    # Bilan negatif : l'electricite coute encore quelque chose.
    negatif = _cartes_du_bilan(revenu=932.08, eco=667.30, cout=1785.34)
    assert negatif.sub.text() == "ce que l'électricité vous coûte encore"
    # Bilan positif : le solaire rapporte plus qu'il n'en coute.
    positif = _cartes_du_bilan(revenu=2000.0, eco=700.0, cout=1500.0)
    assert positif.sub.text() == "ce que le solaire vous rapporte, net"


def test_le_tableau_de_bord_explique_ses_quatre_montants():
    """Les quatre cartes du bilan portent toutes une infobulle, et celle des
    economies dit qu'elles ne sont pas encaissees."""
    source = (Path(__file__).resolve().parents[1]
              / "views" / "dashboard.py").read_text(encoding="utf-8")
    debut = source.index("Bilan financier de la période")
    fin = source.index("]))", debut)
    bloc = source[debut:fin]
    # Cinq « aide= » pour quatre cartes : la carte de vente a deux formes,
    # avec ou sans contrat de vente (lot du 26/09/2026).
    assert bloc.count("aide=") == 5, "une carte du bilan n'explique rien"
    assert "pas de l'argent reçu" in bloc
    assert "sorti de votre poche" in bloc

# -----------------------------------------------------------------------------
# Les remarques sous le bilan : une grandeur par ligne
# -----------------------------------------------------------------------------
#
# Empilees, elles se lisaient comme un seul decompte : un utilisateur a pris
# « 2 jour(s) sans releve de consommation » pour des jours sans injection, et
# en a tire une conclusion fausse (19/09/2026). Chaque remarque dit desormais
# DE QUOI elle parle, en trois mots, avant son chiffre.

from datetime import date  # noqa: E402

from views._helpers import notes_donnees  # noqa: E402


def _df_notes(**colonnes):
    idx = pd.to_datetime(["2026-09-01", "2026-09-02", "2026-09-03"])
    base = {"soutirage_kwh": [0.0, 0.0, 0.0]}
    base.update(colonnes)
    return pd.DataFrame(base, index=idx)


def test_sans_rien_a_signaler_aucune_remarque():
    assert notes_donnees(_df_notes()) == []


def test_chaque_remarque_dit_de_quelle_grandeur_elle_parle():
    df = _df_notes(releve_incomplet=[1.0, 1.0, 0.0],
                   conso_absente=[0.0, 0.0, 1.0])
    titres = [titre for titre, _resume, _aide in notes_donnees(df)]
    # « Achat au réseau » : le nom de ce flux partout ailleurs (05/10/2026).
    assert titres == ["Injection estimée", "Achat au réseau manquant"]


def test_les_deux_remarques_qui_ont_ete_confondues_ne_se_ressemblent_plus():
    """Le cas exact du 19/09/2026 : 27 jours d'injection estimee et 2 jours
    sans consommation, lus comme un seul nombre."""
    df = _df_notes(releve_incomplet=[1.0, 1.0, 0.0],
                   conso_absente=[0.0, 0.0, 1.0])
    notes = notes_donnees(df)
    injection = notes[0][0] + " " + notes[0][1]
    conso = notes[1][0] + " " + notes[1][1]
    assert "Injection" in injection and "2 jours" in injection
    assert "Achat au réseau" in conso and "1 jour" in conso
    # Aucune des deux ne peut etre prise pour l'autre.
    assert "Achat au réseau" not in injection
    assert "Injection" not in conso


def test_le_detail_complet_reste_disponible_en_infobulle():
    df = _df_notes(conso_absente=[0.0, 0.0, 1.0])
    _titre, resume, aide = notes_donnees(df)[0]
    assert len(resume) < 60          # la ligne se lit d'un coup d'oeil
    assert "Enedis" in aide          # le pourquoi n'est pas perdu


def test_la_journee_en_attente_vient_en_premier():
    """C'est la seule qui parle du present : elle doit se voir avant les
    remarques historiques."""
    df = _df_notes(releve_incomplet=[1.0, 0.0, 0.0])
    notes = notes_donnees(df, [date(2026, 9, 19)])
    assert notes[0][0] == "Journée en attente"
    assert "19/09/2026" in notes[0][1]


def test_un_singulier_reste_au_singulier():
    df = _df_notes(releve_incomplet=[1.0, 0.0, 0.0])
    _titre, resume, _aide = notes_donnees(df)[0]
    assert "1 jour " in resume + " "
    assert "1 jours" not in resume

# Les jours d'injection estimee disent POURQUOI
# -----------------------------------------------------------------------------
#
# « Pour les journees avant la mise en service je pense que tu ne devrais pas
# les compter dans ces lignes » -- l'utilisateur, 19/09/2026. Les compter reste
# honnete (leur injection est bien estimee) ; ce qui manquait, c'est la raison.


def test_les_jours_d_avant_contrat_disent_leur_cause():
    idx = pd.to_datetime(["2025-01-20", "2025-01-21", "2025-03-01"])
    df = pd.DataFrame(
        {"soutirage_kwh": [0.0, 0.0, 0.0],
         "releve_incomplet": [1.0, 1.0, 0.0]},
        index=idx)
    _titre, resume, _aide = notes_donnees(df, start_oa=date(2025, 2, 10))[0]
    assert resume == "2 jours avant votre contrat EDF OA"


def test_les_deux_causes_se_distinguent():
    """Des jours d'avant contrat ET une panne plus tard."""
    idx = pd.to_datetime(["2025-01-20", "2025-01-21", "2026-03-01"])
    df = pd.DataFrame(
        {"soutirage_kwh": [0.0, 0.0, 0.0],
         "releve_incomplet": [1.0, 1.0, 1.0]},
        index=idx)
    _titre, resume, _aide = notes_donnees(df, start_oa=date(2025, 2, 10))[0]
    assert resume == "3 jours sans relevé Enedis, dont 2 avant votre contrat"


def test_sans_date_de_contrat_le_resume_ne_change_pas():
    idx = pd.to_datetime(["2025-01-20", "2025-01-21"])
    df = pd.DataFrame(
        {"soutirage_kwh": [0.0, 0.0], "releve_incomplet": [1.0, 1.0]},
        index=idx)
    _titre, resume, _aide = notes_donnees(df)[0]
    assert resume == "2 jours sans relevé Enedis"

def test_un_jour_sans_production_n_est_pas_un_jour_estime():
    """L'utilisateur a recompte a la main et trouvait 23 jours la ou
    l'application en annoncait 27 (19/09/2026). Les quatre autres etaient des
    journees a production nulle : estime_injection_manquante ne les touche pas
    (elle ne travaille que sur production > 0), mais le decompte les comptait.
    Annoncer une estimation qui n'a pas lieu, c'est se tromper deux fois."""
    idx = pd.to_datetime(["2025-01-14", "2025-01-15", "2025-01-18"])
    df = pd.DataFrame(
        {"soutirage_kwh": [0.0, 0.0, 0.0],
         "production_kwh": [0.0, 0.0, 12.0],
         "releve_incomplet": [1.0, 1.0, 1.0]},
        index=idx)
    _titre, resume, _aide = notes_donnees(df)[0]
    assert resume == "1 jour sans relevé Enedis"


def test_sans_colonne_de_production_on_compte_comme_avant():
    """Compatibilite : un jeu de donnees sans production_kwh ne plante pas."""
    idx = pd.to_datetime(["2025-01-14", "2025-01-15"])
    df = pd.DataFrame(
        {"soutirage_kwh": [0.0, 0.0], "releve_incomplet": [1.0, 1.0]},
        index=idx)
    _titre, resume, _aide = notes_donnees(df)[0]
    assert resume == "2 jours sans relevé Enedis"


def test_les_jours_a_production_nulle_ne_comptent_pas_non_plus_avant_le_contrat():
    idx = pd.to_datetime(["2025-01-14", "2025-01-18", "2025-01-19"])
    df = pd.DataFrame(
        {"soutirage_kwh": [0.0, 0.0, 0.0],
         "production_kwh": [0.0, 12.0, 14.0],
         "releve_incomplet": [1.0, 1.0, 1.0]},
        index=idx)
    _titre, resume, _aide = notes_donnees(df, start_oa=date(2025, 2, 10))[0]
    assert resume == "2 jours avant votre contrat EDF OA"



def test_pas_de_date_de_remboursement_absurde():
    """Lot « autres utilisateurs » (26/09/2026) : avec quelques jours de
    relevés, le rythme des gains annonçait un remboursement dans des
    milliers d'années, et le tableau de bord plantait en calculant la date."""
    from types import SimpleNamespace

    import calculations as calc
    from views._helpers import amortissement

    jours = pd.to_datetime(["2025-06-01", "2026-06-01"])
    df = pd.DataFrame({"revenu_vente_eur": 0.0, "economie_eur": 0.01,
                       "annee_oa": 0}, index=jours)
    oa = calc.OAConfig(type="aucune", prix_kwh=0.0, prime_par_kwc=0.0,
                       prime_duree=0, duree_contrat=0)
    donnees = SimpleNamespace(
        df=df, oa=oa, start_oa=None,
        cfg={"installation": {"puissance_kwc": 3.0, "cout_total_eur": 8000.0}})
    assert amortissement(donnees)["roi_an"] is None


# --- Un autre acheteur qu'EDF OA (revue du 28/09/2026) -----------------------

def test_jours_avant_contrat_nomment_l_acheteur():
    idx = pd.to_datetime(["2025-01-20", "2025-01-21", "2025-03-01"])
    df = pd.DataFrame(
        {"soutirage_kwh": [0.0, 0.0, 0.0],
         "releve_incomplet": [1.0, 1.0, 0.0]},
        index=idx)
    _titre, resume, _aide = notes_donnees(
        df, start_oa=date(2025, 2, 10), acheteur="Solaire Coop")[0]
    assert resume == "2 jours avant votre contrat avec Solaire Coop"


def test_vente_recalee_nomme_les_factures_de_l_acheteur():
    df = _df_notes(injection_recalee=[1.0, 1.0, 0.0])
    notes = notes_donnees(df, acheteur="Energie Locale")
    resume = [r for t, r, _a in notes if t == "Vente recalée"][0]
    assert resume == "2 jours ajustés sur vos factures d'Energie Locale"
    assert "EDF" not in resume


def test_chez_edf_oa_les_textes_ne_changent_pas():
    df = _df_notes(injection_recalee=[1.0, 1.0, 0.0])
    resume = [r for t, r, _a in notes_donnees(df) if t == "Vente recalée"][0]
    assert resume == "2 jours ajustés sur vos factures EDF OA"


def test_injection_jamais_relevee_n_est_pas_dite_estimee():
    """Sans aucun jour de reference, la remarque disait « estimées d'après
    vos ratios mensuels » alors que rien n'avait pu l'etre : les economies
    comptaient toute la production, environ 2,7 fois trop (audit du
    04/10/2026). Elle dit maintenant que c'est un maximum."""
    df = _df_notes(releve_incomplet=[1.0, 1.0, 1.0],
                   injection_sans_reference=[1.0, 1.0, 1.0],
                   production_kwh=[5.0, 5.0, 5.0])
    notes = notes_donnees(df)
    titre, _resume, aide = notes[0]
    assert titre == "Injection non relevée"
    assert "ratios" not in aide
    assert "maximum" in aide


def test_les_mois_incomplets_sont_hachures_et_jamais_records():
    """Audit du 04/10/2026 : sur toute la periode, le mois de mise en
    service (5 jours) et le mois en cours etaient traces comme des mois
    entiers. Ils restent la, hachures, et la note le dit."""
    from types import SimpleNamespace

    from PySide6.QtWidgets import QApplication, QLabel

    from gui_theme import LIGHT
    from gui_widgets import MplCanvas
    from views.dashboard import DashboardView
    QApplication.instance() or QApplication([])
    jours = pd.date_range("2024-04-26", "2025-10-10", freq="D")
    prod = [10.0] * len(jours)
    prod[0] = 400.0            # un jour enorme dans le mois incomplet d'avril
    df = pd.DataFrame({"production_kwh": prod}, index=jours)
    tableau = DashboardView.__new__(DashboardView)
    tableau.data = SimpleNamespace(df=df)
    tableau.theme = LIGHT
    carte = tableau._carte_production_jours(df)
    textes = " ".join(lbl.text() for lbl in carte.findChildren(QLabel))
    assert "04/2024" not in textes.split("Meilleur mois")[-1][:12]
    assert "incomplets" in textes
    ax = carte.findChildren(MplCanvas)[0].fig.axes[0]
    hachures = [p.get_hatch() for p in ax.patches]
    assert hachures[0] and hachures[-1]          # avril 2024, octobre 2025
    assert not hachures[1]


# -----------------------------------------------------------------------------
# La part d'une recharge tombee sur un jour pas encore releve (decision du
# 03/11/2026 : sans elle, le mois en cours ne concorde pas avec Recharges VE)
# -----------------------------------------------------------------------------


def _donnees_ve(dernier_releve):
    """Recharge de nuit du 02/11 (22:56) au 03/11 : coupee a minuit."""
    from datetime import date
    from types import SimpleNamespace
    jours = pd.Series({pd.Timestamp("2026-10-31"): 6.0,
                       pd.Timestamp("2026-11-02"): 4.54,
                       pd.Timestamp("2026-11-03"): 18.89})
    saisies = ({"Conso_réseau_Jour": dernier_releve} if dernier_releve else {})
    return SimpleNamespace(recharges_ve_jours=jours, dernieres_saisies=saisies,
                           start_oa=date(2022, 6, 28))


def test_la_recharge_apres_le_dernier_releve_est_comptee_a_part():
    from datetime import date

    from views._helpers import recharge_ve_non_relevee
    donnees = _donnees_ve(date(2026, 11, 2))
    # Le mois de novembre : seul le 03/11 est apres le dernier releve.
    assert recharge_ve_non_relevee(donnees, "month-2026-11") == \
        (pytest.approx(18.89), date(2026, 11, 2))
    # Octobre est entierement releve : rien a dire.
    assert recharge_ve_non_relevee(donnees, "month-2026-10")[0] == 0.0
    # Toute la periode : meme part.
    assert recharge_ve_non_relevee(donnees, "all")[0] == pytest.approx(18.89)


@pytest.mark.parametrize("donnees_ou_none", ["sans_ve", "sans_releve"])
def test_pas_de_part_non_relevee_sans_recharges_ou_sans_releve(donnees_ou_none):
    from datetime import date
    from types import SimpleNamespace

    from views._helpers import recharge_ve_non_relevee
    if donnees_ou_none == "sans_ve":
        donnees = SimpleNamespace(dernieres_saisies={"Conso_réseau_Jour":
                                                     date(2026, 11, 2)},
                                  start_oa=None)
    else:
        donnees = _donnees_ve(None)
    assert recharge_ve_non_relevee(donnees, "all") == (0.0, None) or \
        recharge_ve_non_relevee(donnees, "all")[0] == 0.0


def test_la_phrase_sous_la_ligne_vehicule_dit_la_part_non_relevee(qapp):
    from datetime import date
    vue = _vue(_serie("2026-11-01", "2026-11-02", 20.0))
    carte = vue._carte_repartition(
        10.0, 5.0, 30.0, 40.0, 66.7, 33.3, 25.0, 4.5, 0.7,
        ve_non_relevee=18.89, dernier_releve=date(2026, 11, 2))
    textes = " ".join(lbl.text() for lbl in carte.findChildren(QLabel))
    assert ("🚗 18,9\xa0kWh de recharge tombent sur des jours pas encore "
            "relevés (après le 02/11/2026)") in textes


def test_pas_de_phrase_quand_tout_est_releve(qapp):
    vue = _vue(_serie("2026-11-01", "2026-11-02", 20.0))
    carte = vue._carte_repartition(10.0, 5.0, 30.0, 40.0, 66.7, 33.3, 25.0,
                                   4.5, 0.7)
    textes = " ".join(lbl.text() for lbl in carte.findChildren(QLabel))
    assert "pas encore relevés" not in textes
