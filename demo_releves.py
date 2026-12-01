"""Releves journaliers INVENTES (et leur ensoleillement), pour les captures
du site et le smoke test.

Aucune donnee reelle : une installation de 3 kWc (celle du config.yaml livre)
et une maison d'environ 4 000 kWh par an, tirees au hasard avec une graine
fixe -- memes chiffres a chaque fois. Un seul generateur pour les deux usages :
deux copies finiraient par diverger.
"""
from __future__ import annotations

import math
import random
from datetime import date, timedelta
from pathlib import Path

# Production moyenne d'un jour, en kWh par kWc, mois par mois : environ
# 980 kWh/kWc sur l'annee, dans la moyenne francaise.
PROD_PAR_KWC = [1.1, 1.7, 2.6, 3.4, 3.9, 4.2, 4.3, 3.8, 3.0, 2.0, 1.2, 0.9]
KWC = 3.0
ENTETE = "Date;Prod_Jour;Inj_Jour;Conso_réseau_Jour;Conso_HC;Conso_HP"


def _nombre(x: float) -> str:
    """3,142 : la virgule decimale du CSV."""
    return f"{x:.3f}".replace(".", ",")


def lignes_demo(debut: date = date(2024, 1, 1), fin: date | None = None,
                graine: int = 2026) -> list[str]:
    """Les lignes du CSV (en-tete compris), du `debut` a `fin` (hier par
    defaut)."""
    lignes = [ENTETE]
    for jour, _meteo, prod, autoconso, soutirage, hc in _jours_demo(
            debut, fin, graine):
        lignes.append(";".join([
            jour.strftime("%d/%m/%Y"), _nombre(prod), _nombre(prod - autoconso),
            _nombre(soutirage), _nombre(hc), _nombre(soutirage - hc)]))
    return lignes


def _jours_demo(debut: date, fin: date | None, graine: int):
    """Chaque jour du jeu : (jour, meteo, production, autoconsommation,
    soutirage, heures creuses). Un seul tirage pour les releves et
    l'ensoleillement : les deux restent d'accord."""
    hasard = random.Random(graine)
    fin = fin or date.today() - timedelta(days=1)
    jour = debut
    while jour <= fin:
        # Meteo du jour : de tres couvert a grand soleil.
        meteo = min(1.35, max(0.15, hasard.gauss(0.95, 0.3)))
        prod = PROD_PAR_KWC[jour.month - 1] * KWC * meteo
        # Maison d'environ 4 000 kWh par an, davantage l'hiver.
        saison = math.cos(2 * math.pi * (jour.timetuple().tm_yday - 15) / 365)
        conso = max(5.0, 11 + 4 * saison + hasard.gauss(0, 1.5))
        autoconso = min(prod * hasard.uniform(0.32, 0.48), conso * 0.6)
        soutirage = conso - autoconso
        hc = soutirage * hasard.uniform(0.40, 0.55)
        yield jour, meteo, prod, autoconso, soutirage, hc
        jour += timedelta(days=1)


def ecrire_releves_demo(chemin: Path, **kwargs) -> int:
    """Ecrit le jeu invente dans `chemin` ; rend le nombre de jours."""
    lignes = lignes_demo(**kwargs)
    Path(chemin).write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return len(lignes) - 1


# --- Ensoleillement invente (Ensoleillement.csv) ---------------------------
# Pour que les captures montrent la carte « Soleil du mois ». Il suit la meteo
# tiree pour la production : un jour de forte production est un jour de
# soleil. Rendement d'environ 0,8 (PROD_PAR_KWC / 0,8 = irradiation moyenne).

# Duree du jour (heures), mois par mois, a la latitude de la France.
DUREE_DU_JOUR = [8.8, 10.2, 11.9, 13.6, 15.1, 15.9, 15.5, 14.2, 12.5, 10.8,
                 9.3, 8.4]


def soleil_demo(debut: date = date(2024, 1, 1), fin: date | None = None,
                graine: int = 2026) -> dict[str, tuple[float, float]]:
    """{« AAAA-MM-JJ » : (irradiation kWh/m2, heures de soleil)}, invente."""
    # Un second tirage, a part : le premier (celui des releves) ne bouge pas.
    ecart = random.Random(graine + 1)
    valeurs = {}
    for jour, meteo, *_ in _jours_demo(debut, fin, graine):
        mois = jour.month - 1
        irradiation = PROD_PAR_KWC[mois] / 0.8 * meteo * ecart.uniform(0.92, 1.08)
        part = min(1.0, max(0.0, (meteo - 0.25) / 1.1))
        heures = DUREE_DU_JOUR[mois] * 0.85 * part
        valeurs[jour.isoformat()] = (round(irradiation, 2), round(heures, 1))
    return valeurs


def ecrire_soleil_demo(chemin: Path, **kwargs) -> int:
    """Ecrit l'ensoleillement invente dans `chemin` (au format de
    l'application) ; rend le nombre de jours."""
    import ensoleillement as ens  # ici : le smoke test n'en a pas besoin
    valeurs = soleil_demo(**kwargs)
    ens.ecrire_fichier(str(chemin), valeurs)
    return len(valeurs)
