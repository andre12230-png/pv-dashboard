"""« Mes réglages » : valeurs invraisemblables.

Audit « nouvel utilisateur » du 11/11/2026, N13 : mise en service en 2052,
contrat de vente d'avant la mise en service, cout a 0 EUR, prix a 0 : tout
s'enregistrait ; avec un cout a 0, la Synthese affichait « Amortissement
atteint ». Desormais une question « Valeurs a verifier », « Annuler » par
defaut (pas un refus : l'audit propose « Vous confirmez ? »). Valeurs
inventees et rondes.

    py -m pytest tests/test_reglages_invraisemblables.py
"""
from __future__ import annotations

from datetime import date, timedelta

import pytest

pytest.importorskip("PySide6")


VALEURS = {
    "puissance_kwc": 6.0, "cout_total_eur": 15000,
    "date_mise_en_service": date(2022, 5, 2),
    "date_debut_contrat_oa": date(2022, 7, 1),
    "prix_oa": 0.10, "prime_par_kwc": 300.0, "prime_duree": 5,
    "nom": "Fournisseur A", "offre": "Offre A", "abonnement": 20.00,
    "prix_hp": 0.2000, "prix_hc": 0.1500, "prix_depuis": date(2026, 1, 1),
    "plages_hc": ["22:00-06:00"], "part_hc_autoconso": 0.20,
}


@pytest.fixture
def ouvrir(monkeypatch):
    """Ouvre la fenetre ; rend (fenetre, enregistres, questions)."""
    from PySide6.QtWidgets import QApplication

    import fenetre_reglages as fr

    app = QApplication.instance() or QApplication([])
    fenetres = []

    def construire(reponse: bool = False, **changements):
        enregistres: list[dict] = []
        questions: list[tuple[str, str, str]] = []

        def confirmer(_parent, titre, message, action, **_options):
            questions.append((titre, message, action))
            return reponse

        monkeypatch.setattr(fr, "confirmer", confirmer)
        fenetre = fr.FenetreReglages({**VALEURS, **changements},
                                     enregistres.append)
        fenetres.append(fenetre)
        return fenetre, enregistres, questions

    yield construire
    for f in fenetres:
        f.deleteLater()
    app.processEvents()


def _question_posee(fenetre, questions, enregistres, mot: str) -> None:
    fenetre._on_enregistrer()
    assert len(questions) == 1, questions
    titre, message, action = questions[0]
    assert titre == "Valeurs à vérifier"
    assert mot in message
    assert action == "Enregistrer quand même"
    assert enregistres == []          # « Annuler » : rien d'ecrit


def test_mise_en_service_future(ouvrir):
    from PySide6.QtCore import QDate

    fenetre, enregistres, questions = ouvrir()
    futur = date.today() + timedelta(days=400)
    fenetre.mise_en_service.setDate(QDate(futur.year, futur.month, futur.day))
    fenetre.debut_oa.setDate(QDate(futur.year, futur.month, futur.day))
    _question_posee(fenetre, questions, enregistres, "mise en service")


def test_contrat_avant_la_mise_en_service(ouvrir):
    from PySide6.QtCore import QDate

    fenetre, enregistres, questions = ouvrir()
    fenetre.debut_oa.setDate(QDate(2021, 1, 1))
    _question_posee(fenetre, questions, enregistres, "contrat")


def test_cout_a_zero(ouvrir):
    fenetre, enregistres, questions = ouvrir()
    fenetre.cout.setValue(0)
    _question_posee(fenetre, questions, enregistres, "coût")


@pytest.mark.parametrize("case,valeur", [("prix_oa", 0.0), ("prix_hp", 0.0),
                                         ("prix_hc", 0.0), ("prix_hp", 2.5)])
def test_prix_a_zero_ou_au_dela_d_un_euro(ouvrir, case, valeur):
    from PySide6.QtCore import QDate

    fenetre, enregistres, questions = ouvrir()
    getattr(fenetre, case).setValue(valeur)
    # Date du changement donnee : la question de N10 ne se mele pas a celle-ci.
    fenetre.prix_depuis.setDate(QDate(2026, 9, 1))
    _question_posee(fenetre, questions, enregistres, "€/kWh")


def test_enregistrer_quand_meme_ecrit(ouvrir):
    fenetre, enregistres, _questions = ouvrir(reponse=True)
    fenetre.cout.setValue(0)
    fenetre._on_enregistrer()
    assert len(enregistres) == 1


def test_des_reglages_vraisemblables_ne_posent_aucune_question(ouvrir):
    fenetre, enregistres, questions = ouvrir()
    fenetre.cout.setValue(16000)
    fenetre._on_enregistrer()
    assert questions == []
    assert len(enregistres) == 1


def test_sans_vente_le_prix_de_vente_et_le_contrat_ne_comptent_pas(ouvrir):
    from PySide6.QtCore import QDate

    fenetre, enregistres, questions = ouvrir()
    fenetre.type_vente.setCurrentIndex(fenetre.type_vente.findData("aucune"))
    fenetre.prix_oa.setValue(0)
    fenetre.debut_oa.setDate(QDate(2021, 1, 1))
    fenetre._on_enregistrer()
    assert questions == []
    assert len(enregistres) == 1


def test_une_valeur_deja_enregistree_ne_redemande_rien(ouvrir):
    """Une valeur deja dans config.yaml (confirmee une fois) ne fait pas
    reposer la question a chaque enregistrement d'autre chose."""
    fenetre, enregistres, questions = ouvrir(cout_total_eur=0)
    fenetre.puissance.setValue(6.5)
    fenetre._on_enregistrer()
    assert questions == []
    assert len(enregistres) == 1
