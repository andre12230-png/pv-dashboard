"""Vue Releves journaliers : tableau detaille jour par jour."""
from __future__ import annotations

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)

import ensoleillement as ens
from accords import pluriel
from gui_widgets import Card, repartir_colonnes
from views._base import BaseView
from views._helpers import filter_period


def texte_bilan(bilan: float) -> tuple[str, str]:
    """Texte du bilan d'une journee et cle de sa couleur dans le theme.

    Une journee a l'equilibre s'ecrit « 0,00 », sans signe ni couleur :
    « +0,00 » en vert laissait croire a un gain (30/09/2026)."""
    if round(bilan, 2) == 0:
        return "0,00", "text_primary"
    texte = (f"{'+' if bilan > 0 else '-'}{abs(bilan):,.2f}"
             .replace(",", "\xa0").replace(".", ","))
    return texte, "credit" if bilan > 0 else "debit"


class _ItemTriable(QTableWidgetItem):
    """Cellule de tableau qui se trie sur une valeur (date ou nombre) plutot
    que sur le texte affiche : sans cela Qt trie alphabetiquement et
    "9,5" est classe apres "33,2"."""

    def __init__(self, texte: str, cle):
        super().__init__(texte)
        self._cle = cle

    def __lt__(self, autre):
        if isinstance(autre, _ItemTriable):
            return self._cle < autre._cle
        return super().__lt__(autre)


class TransactionsView(BaseView):
    def populate(self, period: str) -> None:
        df = filter_period(
            self.data.df, period, self.data.start_oa,
        ).sort_index(ascending=False)
        if df.empty:
            self.layout_inner.addWidget(self._empty_card("Aucun relevé sur cette période."))
            self.layout_inner.addStretch(1)
            return

        # Pas de bandeau : il redisait le titre de la page (30/09/2026). La
        # phrase qui compte les jours reste, en tete de la carte.
        card = Card()
        v = QVBoxLayout(card)
        v.setContentsMargins(0, 8, 0, 0)
        v.setSpacing(6)
        compte = QLabel(f"{pluriel(len(df), 'jour')} — une ligne par "
                        "journée de production")
        compte.setObjectName("SectionSub")
        # Un peu d'air a gauche ; le tableau, lui, va bord a bord.
        compte.setContentsMargins(12, 0, 12, 6)
        v.addWidget(compte)

        # Colonne vehicule seulement si la source est configuree et alimentee.
        avec_ve = ("recharge_ve_kwh" in df.columns
                   and float(df["recharge_ve_kwh"].sum()) > 0)
        # En-tetes en clair : « Prod / Auto / Inj / Sout » etait du jargon
        # (audit du 14/09/2026).
        # Ensoleillement et rendement : seulement une fois l'ensoleillement
        # recupere (bouton de la Saisie quotidienne, ensoleillement.py).
        avec_soleil = getattr(self.data, "a_l_ensoleillement", False)
        kwc = getattr(self.data, "puissance_kwc", 0.0)
        colonnes = ["Date", "Production\n(kWh)"]
        if avec_soleil:
            colonnes += ["Production\nattendue (kWh)", "Temps"]
        colonnes += [
            "Autoconsommation\n(kWh)", "Injection\n(kWh)",
            "Achat au réseau\n(kWh)",
        ]
        if avec_ve:
            colonnes.append("dont véhicule\n(kWh)")
        colonnes += ["Vente +\néconomies (€)", "Achat au\nréseau (€)",
                     "Bilan\nélectricité (€)"]

        table = QTableWidget(len(df), len(colonnes))
        table.setHorizontalHeaderLabels(colonnes)
        table.setAlternatingRowColors(True)
        table.verticalHeader().setVisible(False)
        table.setEditTriggers(QTableWidget.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectRows)
        table.setSortingEnabled(False)
        table.setShowGrid(False)

        # Nombres a droite, comme dans la Saisie et la charte (ils etaient
        # centres, 30/09/2026) ; la date a gauche. Les en-tetes suivent.
        ALIGN_DROITE = Qt.AlignRight | Qt.AlignVCenter
        ALIGN_GAUCHE = Qt.AlignLeft | Qt.AlignVCenter
        for i in range(1, len(colonnes)):
            table.horizontalHeaderItem(i).setTextAlignment(ALIGN_DROITE)

        def _num_item(value: float, decimals: int = 1,
                      estime: bool = False) -> QTableWidgetItem:
            # L'asterisque est pose sur la valeur estimee elle-meme (et pas
            # sur la ligne) : on voit ainsi laquelle des colonnes est deduite
            # d'un calcul plutot que relevee.
            txt = f"{value:.{decimals}f}".replace(".", ",") + (" *" if estime else "")
            it = _ItemTriable(txt, float(value))
            it.setTextAlignment(ALIGN_DROITE)
            if estime:
                it.setToolTip("Valeur estimée : ce jour n'a pas de relevé.")
            return it

        # to_dict et non iterrows, qui fabrique un objet par ligne : sur
        # toute la periode, c'etait l'essentiel du temps d'affichage.
        for row, (d, r) in enumerate(zip(df.index,
                                         df.to_dict("records"),
                                         strict=True)):
            credit = r["revenu_vente_eur"] + r["economie_eur"]
            debit = r["cout_reseau_eur"]
            bilan = r["bilan_jour_eur"]
            inj_estimee = float(r.get("releve_incomplet", 0) or 0) > 0
            sout_estime = float(r.get("conso_absente", 0) or 0) > 0

            date_item = _ItemTriable(d.strftime("%d/%m/%Y"), d)
            date_item.setTextAlignment(ALIGN_GAUCHE)

            prod_item = _num_item(r["production_kwh"])
            auto_item = _num_item(r["autoconsommation_kwh"], estime=inj_estimee)
            inj_item  = _num_item(r["injection_kwh"], estime=inj_estimee)
            sout_item = _num_item(r["soutirage_kwh"], estime=sout_estime)

            # Chaque montant porte son signe, comme le bilan : la couleur seule
            # ne doit pas dire le sens (charte, audit du 08/10/2026).
            texte_c, couleur_c = texte_bilan(credit)
            credit_item = _ItemTriable(texte_c, float(credit))
            credit_item.setTextAlignment(ALIGN_DROITE)
            credit_item.setForeground(QColor(self.theme[couleur_c]))

            texte_d, couleur_d = texte_bilan(-debit)
            debit_item = _ItemTriable(texte_d, float(debit))
            debit_item.setTextAlignment(ALIGN_DROITE)
            debit_item.setForeground(QColor(self.theme[couleur_d]))

            texte, couleur = texte_bilan(bilan)
            bilan_item = _ItemTriable(texte, float(bilan))
            bilan_item.setTextAlignment(ALIGN_DROITE)
            bilan_item.setForeground(QColor(self.theme[couleur]))
            f = QFont()
            f.setBold(True)
            bilan_item.setFont(f)

            cellules = [date_item, prod_item]
            if avec_soleil and ens.sous_l_attendu(r):
                # Le seul signal a reperer : une production nettement sous
                # ce que le soleil permettait.
                prod_item.setForeground(QColor(self.theme["debit"]))
                prod_item.setToolTip(
                    "Nettement moins que la production attendue avec le "
                    "soleil de ce jour : jetez un œil aux panneaux et à "
                    "l'onduleur.")
            if avec_soleil:
                cellules += self._cellules_soleil(r, ALIGN_DROITE)
            cellules += [auto_item, inj_item, sout_item]
            if avec_ve:
                ve_item = _num_item(float(r.get("recharge_ve_kwh", 0.0) or 0.0))
                ve_item.setForeground(QColor(self.theme["info_ink"]))
                cellules.append(ve_item)
            cellules += [credit_item, debit_item, bilan_item]
            for col, item in enumerate(cellules):
                table.setItem(row, col, item)

        table.setSortingEnabled(True)
        # Largeurs reparties sans couper un en-tete : a parts egales, avec la
        # colonne du vehicule, « Autoconsommation » perdait sa premiere
        # lettre (audit du 04/10/2026). La ligne de totaux suit.
        totaux = self._ligne_totaux(df, colonnes, avec_ve, avec_soleil, kwc)
        repartir_colonnes(table, suiveuses=[totaux])
        v.addWidget(table)
        v.addWidget(totaux)
        self.layout_inner.addWidget(card)

        legendes = []
        if "releve_incomplet" in df.columns and (df["releve_incomplet"] > 0).any():
            # Injection jamais relevee nulle part : rien n'a pu etre estime
            # (estime_injection_manquante, audit du 04/10/2026).
            sans_reference = ("injection_sans_reference" in df.columns
                              and (df["injection_sans_reference"] > 0).any())
            legendes.append(
                "* sur Injection / Autoconsommation : pas de relevé d'injection "
                "Enedis ce jour-là "
                + ("— aucune injection relevée nulle part : toute la "
                   "production est comptée comme consommée chez vous, "
                   "l'autoconsommation affichée est un maximum."
                   if sans_reference else
                   "— injection estimée d'après vos ratios mensuels observés.")
            )
        if "conso_absente" in df.columns and (df["conso_absente"] > 0).any():
            legendes.append(
                "* sur Achat au réseau : pas de relevé de consommation ce "
                "jour-là (données hors des 36 mois conservés par Enedis, ou "
                "panne du compteur) — si vous avez déclaré le total de la "
                "facture de la période (Mes réglages), il est réparti sur ses "
                "jours ; sinon, ces jours comptent 0\xa0kWh acheté."
            )
        if avec_soleil:
            legendes.append(
                "Production attendue : ce que vos panneaux auraient dû "
                "produire avec le soleil du jour, d'après vos propres beaux "
                "jours. Une production nettement en dessous par beau temps "
                "signale un souci (panneaux sales, onduleur, ombre). Temps : "
                "le soleil du jour comparé aux plus beaux jours de la même "
                "saison. « — » : production non saisie ou soleil inconnu. "
                + ens.ATTRIBUTION + ".")
        if legendes:
            note = QLabel("\n".join(legendes))
            note.setWordWrap(True)
            note.setStyleSheet(
                f"color: {self.theme['text_muted']}; font-size: 11px; padding-top: 4px;")
            self.layout_inner.addWidget(note)

    @staticmethod
    def _cellules_soleil(r: dict, alignement) -> list:
        """Production attendue et temps d'une journee ; « — » s'ils
        manquent. Les jours sans valeur se rangent en bas au tri."""
        irr = r.get("irradiation_kwh_m2")
        attendu = r.get("attendu_kwh")
        # Production non saisie : sans elle, rien a comparer.
        sans_prod = bool(r.get("production_absente", False))
        connu = (attendu is not None and not pd.isna(attendu)
                 and not sans_prod)
        attendu_item = _ItemTriable(
            f"{attendu:.1f}".replace(".", ",") if connu else "—",
            float(attendu) if connu else -1.0)
        attendu_item.setTextAlignment(alignement)
        if connu:
            attendu_item.setToolTip(
                "Ce que vos panneaux auraient dû produire avec le soleil de "
                "ce jour-là, d'après vos propres beaux jours.")
        code = r.get("temps")
        temps_item = _ItemTriable(ens.texte_temps(code, r.get("soleil_h")),
                                  float(irr) if irr is not None
                                  and not pd.isna(irr) else -1.0)
        temps_item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        if irr is not None and not pd.isna(irr):
            temps_item.setToolTip(
                f"Soleil reçu : {irr:.1f}".replace(".", ",") + "\xa0kWh/m²")
        return [attendu_item, temps_item]

    def _ligne_totaux(self, df, colonnes: list[str],
                      avec_ve: bool, avec_soleil: bool = False,
                      kwc: float = 0.0) -> QTableWidget:
        """Les totaux de la periode, sous le tableau, dans ses colonnes.

        A part du tableau lui-meme : quand on le trie en cliquant sur un
        en-tete, une ligne de totaux qui en ferait partie se retrouverait
        melee aux jours (audit du 14/09/2026).
        """
        def nombre(x: float, decimales: int) -> str:
            return (f"{x:,.{decimales}f}".replace(",", "\xa0")
                    .replace(".", ","))

        credit = float(df["revenu_vente_eur"].sum() + df["economie_eur"].sum())
        debit = float(df["cout_reseau_eur"].sum())
        bilan = float(df["bilan_jour_eur"].sum())
        valeurs = ["Total", nombre(df["production_kwh"].sum(), 1)]
        if avec_soleil:
            # Rendement de la periode : sur les seuls jours dont
            # l'ensoleillement est connu.
            connus = df["attendu_kwh"].notna()
            if "production_absente" in df.columns:
                connus &= ~df["production_absente"].astype(bool)
            heures = df["soleil_h"].sum(min_count=1)
            valeurs += [nombre(float(df.loc[connus, "attendu_kwh"].sum()), 1)
                        if connus.any() else "—",
                        "—" if pd.isna(heures)
                        else f"{nombre(float(heures), 0)}\xa0h de soleil"]
        valeurs += [nombre(df["autoconsommation_kwh"].sum(), 1),
                   nombre(df["injection_kwh"].sum(), 1),
                   nombre(df["soutirage_kwh"].sum(), 1)]
        if avec_ve:
            valeurs.append(nombre(df["recharge_ve_kwh"].sum(), 1))
        # Meme ecriture que le bilan d'une journee : « 0,00 » sans signe ni
        # couleur a l'equilibre, jamais « -0,00 » (audit du 04/10/2026).
        texte_total, couleur_total = texte_bilan(bilan)
        valeurs += [texte_bilan(credit)[0], texte_bilan(-debit)[0], texte_total]

        ligne = QTableWidget(1, len(colonnes))
        ligne.horizontalHeader().setVisible(False)
        ligne.verticalHeader().setVisible(False)
        ligne.setEditTriggers(QTableWidget.NoEditTriggers)
        ligne.setSelectionMode(QTableWidget.NoSelection)
        ligne.setFocusPolicy(Qt.NoFocus)
        ligne.setShowGrid(False)
        ligne.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        ligne.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        gras = QFont()
        gras.setBold(True)
        for c, texte in enumerate(valeurs):
            it = QTableWidgetItem(texte)
            it.setTextAlignment((Qt.AlignLeft if c == 0 else Qt.AlignRight)
                                | Qt.AlignVCenter)
            it.setFont(gras)
            ligne.setItem(0, c, it)
        dernier = ligne.item(0, len(valeurs) - 1)
        dernier.setForeground(QColor(self.theme[couleur_total]))
        ligne.setFixedHeight(36)
        ligne.setStyleSheet(
            f"QTableWidget {{ border: none; border-top: 1px solid "
            f"{self.theme['border_strong']}; background: "
            f"{self.theme['bg_panel_alt']}; }}")
        return ligne

