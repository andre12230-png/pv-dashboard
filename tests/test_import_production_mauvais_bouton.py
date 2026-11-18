"""Un releve du reseau donne au bouton « Importer la production ».

Audit « nouvel utilisateur » du 11/11/2026, N8. Le fichier de CONSOMMATION
est refuse depuis le 12/11/2026 (tests/test_corrections_avant_sortie.py).
Restaient deux trous du meme controle :
- un fichier qui ne parle que d'INJECTION passait, et remplissait la colonne
  Production avec ce que le compteur envoie au reseau ;
- le fichier du compteur Enedis (numero PRM) appelle souvent l'injection
  « production » : il passait sans un mot. On ne peut pas le refuser (pour
  qui vend toute sa production, c'est bien elle) : on previent dans le
  recapitulatif, comme le bouton du reseau le fait dans l'autre sens.
Les rapports d'onduleur qui portent production ET injection restent lus.
Valeurs inventees et rondes ; PRM fictif.

    py -m pytest tests/test_import_production_mauvais_bouton.py
"""
from __future__ import annotations

import pytest

import data_loaders as dl


def _fichier(tmp_path, contenu: str) -> str:
    p = tmp_path / "releve.csv"
    p.write_text(contenu, encoding="utf-8")
    return str(p)


@pytest.mark.parametrize("entete", ["Date;Injection (kWh)\n",
                                    "Injection quotidienne\nDate;Valeur (kWh)\n"])
def test_un_fichier_d_injection_est_refuse(tmp_path, entete):
    chemin = _fichier(tmp_path, entete + "01/10/2026;8,5\n")
    with pytest.raises(ValueError) as refus:
        dl.parse_enphase_fichier(chemin, [])
    message = str(refus.value)
    assert "injection" in message
    assert "« Importer achat au réseau / injection… »" in message


_ENEDIS_PRODUCTION = (
    "Identifiant PRM;Type de donnees;Date de debut;Date de fin;"
    "Grandeur physique;Grandeur metier;Etape metier;Unite\n"
    "00000000000000;Production journaliere;01/10/2026;03/10/2026;"
    "Energie active;Production;Comptage Brut;Wh\n"
    "Horodate;Valeur\n"
    "2026-10-01T00:00:00+02:00;8000\n"
    "2026-10-02T00:00:00+02:00;9000\n")


def test_le_fichier_du_compteur_enedis_est_signale(tmp_path):
    notes: list[str] = []
    lu = dl.parse_enphase_fichier(_fichier(tmp_path, _ENEDIS_PRODUCTION),
                                  notes)
    # Lu quand meme (vente en totalite : c'est bien la production)...
    assert lu == {"Prod_Jour": {"01/10/2026": "8", "02/10/2026": "9"}}
    # ...mais le recapitulatif previent, avant d'appliquer.
    texte = " ".join(notes)
    assert "compteur" in texte
    assert "injection" in texte
    assert "Annuler" in texte


@pytest.mark.parametrize("entete", [
    "Date;Production (kWh);Injection (kWh)\n",
    "Date;Production PV (kWh);Exportation (kWh);Importation (kWh)\n",
    "Date/Heure;Énergie produite (kWh)\n",
])
def test_un_rapport_d_onduleur_reste_lu_sans_remarque(tmp_path, entete):
    notes: list[str] = []
    lu = dl.parse_enphase_fichier(
        _fichier(tmp_path, entete + "01/10/2026;12,5;8\n"), notes)
    assert lu == {"Prod_Jour": {"01/10/2026": "12,5"}}
    assert not any("compteur" in n for n in notes)
