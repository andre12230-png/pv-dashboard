"""Le jeu de releves INVENTES des captures du site et du smoke test.

Il doit etre lisible par l'application, identique a chaque tirage (graine
fixe), et couvrir les periodes que le smoke test parcourt.
"""
from __future__ import annotations

from datetime import date

import data_loaders as dl
from demo_releves import ecrire_releves_demo, lignes_demo


def test_meme_jeu_a_chaque_fois():
    fin = date(2026, 6, 30)
    assert lignes_demo(fin=fin) == lignes_demo(fin=fin)


def test_lisible_par_l_application(tmp_path):
    chemin = tmp_path / "Releves-pv.csv"
    n = ecrire_releves_demo(chemin, fin=date(2026, 6, 30))
    production, reseau = dl.load_releves_pv(str(chemin))
    assert n == (date(2026, 6, 30) - date(2024, 1, 1)).days + 1
    assert len(production) == n and len(reseau) == n
    # Les periodes du smoke test : 2024, juin 2025, avril 2026.
    jours = {d.strftime("%Y-%m") for d in production.index}
    assert {"2024-01", "2025-06", "2026-04"} <= jours


# --- Ensoleillement invente (captures du site, 01-12-2026) ---------------
# La carte « Soleil du mois » n'apparait qu'avec un Ensoleillement.csv : le
# jeu de demonstration en recoit un, invente et coherent avec sa production.

def test_les_releves_inventes_n_ont_pas_change():
    # Empreinte prise avant l'ajout de l'ensoleillement : les captures et le
    # smoke test gardent exactement les memes chiffres.
    import hashlib
    texte = "\n".join(lignes_demo(fin=date(2026, 6, 30)))
    assert hashlib.sha256(texte.encode()).hexdigest() == (
        "bd1037733d38d099a308f852f67a46000f6fd0584411e02d460bb3359c8e7be9")


def test_ensoleillement_lisible_et_aligne_sur_les_releves(tmp_path):
    import ensoleillement as ens
    from demo_releves import ecrire_soleil_demo
    fin = date(2026, 6, 30)
    n = ecrire_soleil_demo(tmp_path / ens.NOM_FICHIER, fin=fin)
    valeurs = ens.lire_fichier(str(tmp_path / ens.NOM_FICHIER))
    assert n == len(valeurs) == (fin - date(2024, 1, 1)).days + 1
    for irr, heures in valeurs.values():
        assert 0 < irr < 9 and 0 <= heures <= 16


def test_ensoleillement_coherent_avec_la_production(tmp_path):
    # Un jour de forte production a plus de soleil qu'un jour faible.
    import ensoleillement as ens
    from demo_releves import ecrire_soleil_demo
    fin = date(2025, 6, 30)
    ecrire_releves_demo(tmp_path / "Releves-pv.csv", fin=fin)
    ecrire_soleil_demo(tmp_path / ens.NOM_FICHIER, fin=fin)
    production, _ = dl.load_releves_pv(str(tmp_path / "Releves-pv.csv"))
    soleil = ens.lire_fichier(str(tmp_path / ens.NOM_FICHIER))
    juin = production[production.index.strftime("%Y-%m") == "2025-06"]
    juin = juin.iloc[:, 0] if hasattr(juin, "columns") else juin
    fort, faible = juin.idxmax(), juin.idxmin()
    assert soleil[fort.date().isoformat()][0] > soleil[faible.date().isoformat()][0]
    assert soleil[fort.date().isoformat()][1] > soleil[faible.date().isoformat()][1]
