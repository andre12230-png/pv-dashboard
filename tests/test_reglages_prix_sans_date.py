"""« Mes réglages » : nouveaux prix tapés sans changer la date.

Audit « nouvel utilisateur » du 11/11/2026, N10 : la case « Ces prix
s'appliquent depuis le » est deja remplie avec le debut de la periode en
cours. Des prix changes sans toucher la date remplacaient ceux de tous les
mois passes de la periode, sans question. Desormais une question
« Ces prix remplaceront ceux de tous les mois depuis le … », Annuler par
defaut. Pas de question quand la date change, quand la periode commence
aujourd'hui ou plus tard, ni pour les prix d'exemple du modele livre.
Valeurs inventees et rondes.

    py -m pytest tests/test_reglages_prix_sans_date.py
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

    def construire(reponse: bool, **changements):
        enregistres: list[dict] = []
        questions: list[tuple[str, str]] = []

        def confirmer(_parent, _titre, message, action, **_options):
            questions.append((message, action))
            return reponse

        monkeypatch.setattr(fr, "confirmer", confirmer, raising=False)
        fenetre = fr.FenetreReglages({**VALEURS, **changements},
                                     enregistres.append)
        fenetres.append(fenetre)
        return fenetre, enregistres, questions

    yield construire
    for f in fenetres:
        f.deleteLater()
    app.processEvents()


def test_nouveaux_prix_sans_nouvelle_date_posent_la_question(ouvrir):
    fenetre, enregistres, questions = ouvrir(reponse=False)
    fenetre.prix_hp.setValue(0.25)
    fenetre._on_enregistrer()
    # La question dit depuis quand les prix seraient remplaces...
    assert len(questions) == 1
    message, action = questions[0]
    assert "01/01/2026" in message
    assert "01/01/2026" in action
    # ... et « Annuler » n'enregistre rien.
    assert enregistres == []


def test_accepter_la_question_enregistre(ouvrir):
    fenetre, enregistres, _questions = ouvrir(reponse=True)
    fenetre.abonnement.setValue(22.0)
    fenetre._on_enregistrer()
    assert len(enregistres) == 1
    assert enregistres[0]["abonnement"] == 22.0


def test_avec_la_date_du_changement_aucune_question(ouvrir):
    from PySide6.QtCore import QDate

    fenetre, enregistres, questions = ouvrir(reponse=False)
    fenetre.prix_hc.setValue(0.13)
    fenetre.prix_depuis.setDate(QDate(2026, 9, 1))
    fenetre._on_enregistrer()
    assert questions == []
    assert len(enregistres) == 1


def test_sans_changement_de_prix_aucune_question(ouvrir):
    fenetre, enregistres, questions = ouvrir(reponse=False)
    fenetre.cout.setValue(16000)
    fenetre._on_enregistrer()
    assert questions == []
    assert len(enregistres) == 1


def test_periode_commencee_aujourd_hui_aucune_question(ouvrir):
    fenetre, enregistres, questions = ouvrir(
        reponse=False, prix_depuis=date.today())
    fenetre.prix_hp.setValue(0.25)
    fenetre._on_enregistrer()
    assert questions == []
    assert len(enregistres) == 1


def test_prix_d_exemple_remplaces_sans_question(ouvrir):
    """Les prix du modele livre n'ont jamais ete ceux de l'utilisateur."""
    fenetre, enregistres, questions = ouvrir(
        reponse=False, abonnement=20.0, prix_hp=0.22, prix_hc=0.16,
        prix_depuis=date(2024, 1, 1))
    fenetre.prix_hp.setValue(0.25)
    fenetre._on_enregistrer()
    assert questions == []
    assert len(enregistres) == 1


def test_date_future_aucune_question(ouvrir):
    fenetre, _enregistres, questions = ouvrir(
        reponse=False, prix_depuis=date.today() + timedelta(days=10))
    fenetre.prix_hp.setValue(0.25)
    fenetre._on_enregistrer()
    assert questions == []
