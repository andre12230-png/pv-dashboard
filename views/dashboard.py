"""Vue Tableau de bord : jauge d'autoproduction, production de la periode,
repartition de l'energie, bilan financier, remboursement de l'installation
et production jour par jour (refonte graphique du 14/09/2026)."""
from __future__ import annotations

import matplotlib.colors as mcolors
import numpy as np
import pandas as pd
from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import ensoleillement as ens
from gui_theme import CHART_COLORS as CC
from gui_theme import adoucir, mpl_style
from gui_widgets import (
    BarMeter,
    BarreRepartition,
    Card,
    Jauge,
    KpiCard,
    MiniBarres,
    MplCanvas,
    SectionTitle,
    police_tabulaire,
)
from views._base import BaseView
from views._helpers import (
    ESPACE,
    amortissement,
    chiffres_sur_barres,
    filter_period,
    fin_du_contrat,
    fmt_eur,
    fmt_kwh,
    fmt_pct,
    fmt_prix_kwh,
    fraicheur_donnees,
    label_mois_fr,
    libelle_periode,
    notes_donnees,
    periode_precedente,
    phrase_apres_contrat,
)
from views.comparaison import couper_aux_memes_dates


class _MontantsAdaptatifs(QWidget):
    """Garde les montants entiers, sur quatre, deux ou une colonne."""

    def __init__(self, cartes, viewport, marges):
        super().__init__()
        self._cartes = cartes
        self._viewport = viewport
        self._marges = marges
        self._colonnes = 0
        self._grille = QGridLayout(self)
        self._grille.setContentsMargins(0, 0, 0, 0)
        self._grille.setSpacing(14)
        viewport.installEventFilter(self)
        self._repartir()

    def eventFilter(self, objet, evenement):
        if objet is self._viewport and evenement.type() == QEvent.Resize:
            self._repartir()
        return super().eventFilter(objet, evenement)

    def _repartir(self):
        # On mesure les textes, sans seuil arbitraire en pixels : un long
        # montant ou une police plus grande demandent davantage de place.
        largeur = max(c.minimumSizeHint().width() for c in self._cartes)
        disponible = self._viewport.width() - self._marges
        colonnes = next((n for n in (4, 2, 1)
                         if n * largeur + (n - 1) * self._grille.spacing()
                         <= disponible), 1)
        if colonnes == self._colonnes:
            return
        while self._grille.count():
            self._grille.takeAt(0)
        for colonne in range(4):
            self._grille.setColumnStretch(colonne, int(colonne < colonnes))
        for i, carte in enumerate(self._cartes):
            self._grille.addWidget(carte, i // colonnes, i % colonnes)
        self._colonnes = colonnes


class DashboardView(BaseView):
    # Ouvre la fenetre « Mes reglages » ; branche par MainWindow.
    ouvrir_reglages = None
    # Rend le rappel de sauvegarde externe, ou None ; branche par
    # MainWindow (28/09/2026).
    rappel_sauvegarde = None

    def populate(self, period: str) -> None:
        # Aucun releve du tout : premier lancement. Au lieu d'un bandeau
        # « Aucun releve » qui ne dit pas quoi faire, les premiers pas.
        if self.data.df.empty:
            # Des journees de production existent, mais aucune n'a de releve
            # reseau : elles sont toutes « en attente ». Sans cette carte,
            # l'utilisateur croyait son import perdu.
            attente = getattr(self.data, "jours_en_attente", [])
            if attente:
                self.layout_inner.addWidget(
                    self._carte_releves_reseau_manquants(attente))
            self.layout_inner.addWidget(self._carte_premiers_pas())
            self.layout_inner.addStretch(1)
            return
        df = filter_period(self.data.df, period, self.data.start_oa)
        # Fraicheur en premier : on doit savoir si l'on regarde des chiffres
        # complets AVANT de les lire, pas apres.
        self.layout_inner.addWidget(self._bandeau_fraicheur())
        bandeau = self._bandeau_sauvegarde()
        if bandeau is not None:
            self.layout_inner.addWidget(bandeau)
        if df.empty:
            self.layout_inner.addWidget(self._empty_card("Aucune donnée sur cette période."))
            return

        prod = df["production_kwh"].sum()
        inj = df["injection_kwh"].sum()
        auto = df["autoconsommation_kwh"].sum()
        sout = df["soutirage_kwh"].sum()
        conso = df["consommation_kwh"].sum()
        revenu = df["revenu_vente_eur"].sum()
        eco = df["economie_eur"].sum()
        cout = df["cout_reseau_eur"].sum()
        bilan = revenu + eco - cout

        ratio_ac = (auto / prod * 100) if prod else 0
        ratio_ap = (auto / conso * 100) if conso else 0
        ratio_inj = (inj / prod * 100) if prod else 0

        # 1) En tete, en images : la part de soleil dans la consommation, et
        # la production de la periode avec son allure. Remplace une rangee de
        # cinq cartes de chiffres, jugee trop austere par l'auteur.
        haut = QHBoxLayout()
        haut.setSpacing(14)
        haut.addWidget(self._carte_jauge(ratio_ap), stretch=2)
        haut.addWidget(self._carte_production(df, period, prod), stretch=3)
        self.layout_inner.addLayout(haut)

        # Le soleil de la periode : le jour le plus ensoleille, et ce que
        # les panneaux en ont fait (demande du 27/11/2026). Absente tant que
        # l'ensoleillement n'est pas recupere.
        soleil = self._carte_soleil(df, period)
        if soleil is not None:
            self.layout_inner.addWidget(soleil)

        # 2) Ou va le soleil, d'ou vient l'electricite : deux barres qui se
        # lisent sans calcul. La part du soutirage qui part dans la voiture
        # reste dite : sans elle, on compare une consommation « maison +
        # voiture » a une consommation domestique.
        ve = df["recharge_ve_kwh"].sum() if "recharge_ve_kwh" in df.columns else 0.0
        ve_eur = (df["recharge_ve_eur"].sum()
                  if "recharge_ve_eur" in df.columns else 0.0)
        self.layout_inner.addWidget(self._carte_repartition(
            auto, inj, sout, conso, ratio_ac, ratio_inj, ratio_ap, ve, ve_eur))

        self.layout_inner.addWidget(SectionTitle("Bilan financier de la période"))
        # Une icone par montant, comme les emojis du bandeau de gauche.
        #
        # Les infobulles disent ce qu'un sous-titre de trois mots ne peut pas :
        # un utilisateur a demande (18/09/2026) ce que voulait dire le bilan
        # net, et s'il representait ce qu'il avait « depense en realite ». Sa
        # lecture etait juste, mais la formule seule ne le disait pas -- et
        # surtout, rien ne signalait que les economies ne sont pas encaissees.
        deboursé = cout - revenu
        # La vente suit le contrat declare : acheteur, surplus ou production
        # entiere, ou pas de vente du tout (l'injection n'est alors pas payee).
        data = self.data
        if data.vend:
            quoi = ("le surplus injecté" if data.oa.type == "surplus"
                    else "votre production")
            # Toute la periode apres la fin du contrat : plus de prix a
            # citer, la vente vaut 0 (audit du 04/10/2026).
            fin = fin_du_contrat(data)
            prix = fmt_prix_kwh(data.oa.prix_kwh)
            sous_titre = f"à {prix}"
            aide_prix = ""
            if fin is not None and not df.empty:
                if df.index.min() >= fin:
                    sous_titre = f"contrat terminé le {fin:%d/%m/%Y}"
                elif df.index.max() >= fin:
                    # Periode a cheval sur la fin : seuls les jours d'avant
                    # sont payes, on dit lequel est le dernier (audit du
                    # 13/10/2026 ; le total, lui, etait deja juste). Le
                    # prix passe dans l'infobulle : les deux ensemble ne
                    # tiennent pas sur une ligne, et une seconde ligne sort
                    # de la carte (mesure du 15/10/2026).
                    dernier = fin - pd.Timedelta(days=1)
                    sous_titre = f"jusqu'au {dernier:%d/%m/%Y}"
                    aide_prix = (f"\n\nPayée à {prix} jusqu'au "
                                 f"{dernier:%d/%m/%Y}, fin du contrat ; "
                                 "rien n'est compté après.")
            carte_vente = KpiCard(
                f"💶 Vente à {data.acheteur}", fmt_eur(revenu, signed=True),
                sous_titre, "credit",
                # Les quatre montants suivent leur signe, comme dans la
                # Synthese (relecture du 05/10/2026).
                value_color=self._couleur_montant(revenu),
                aide=f"Ce que {data.acheteur} vous verse pour {quoi} sur "
                     f"la période.{aide_prix}\n\nLe prix du kWh se règle "
                     "dans « Mes réglages » : tout le bilan en dépend.")
            recu = f", {fmt_eur(revenu)} reçus {data.d_acheteur}"
        else:
            carte_vente = KpiCard(
                "⚡ Injecté, non payé", fmt_kwh(inj),
                "sans contrat de vente", "neutral",
                aide="Sans contrat de vente, l'électricité que vous ne "
                     "consommez pas part sur le réseau sans être payée.")
            recu = ""
        cartes_montants = [
            carte_vente,
            KpiCard("🐷 Économies", fmt_eur(eco, signed=True),
                    "kWh du soleil, non achetés", "credit",
                    value_color=self._couleur_montant(eco),
                    aide="Ce que vous n'avez PAS payé, en consommant votre "
                         "propre production au lieu de l'acheter.\n\n"
                         "Attention : ce n'est pas de l'argent reçu, mais une "
                         "dépense évitée."),
            KpiCard("🔌 Achat au réseau", fmt_eur(-cout, signed=True),
                    "électricité + abonnement", "debit",
                    value_color=self._couleur_montant(-cout),
                    aide="Ce que votre fournisseur vous facture sur la "
                         "période : l'électricité soutirée et la part fixe de "
                         "l'abonnement.\n\nC'est le montant à comparer à vos "
                         "factures, à condition qu'elles couvrent la même "
                         "période que celle affichée en haut."),
            KpiCard("⚖️ Bilan électricité", fmt_eur(bilan, signed=True),
                    ("ce que l'électricité vous coûte encore" if bilan < 0
                     else "ce que le solaire vous rapporte, net"),
                    "credit" if bilan >= 0 else "debit",
                    # Vert ou rouge selon le signe, comme les autres bilans
                    # (choix de l'auteur, 05/10/2026).
                    value_color=self._couleur_montant(bilan),
                    aide=(
                        f"{fmt_eur(revenu)} de vente + {fmt_eur(eco)} "
                        f"d'économies − {fmt_eur(cout)} d'achat au réseau "
                        f"= {fmt_eur(bilan, signed=True)}.\n\n"
                        "Les économies n'étant pas encaissées, ce qui est "
                        f"réellement sorti de votre poche sur la période est "
                        f"{fmt_eur(deboursé)} : {fmt_eur(cout)} payés au "
                        f"fournisseur{recu}.\n\n"
                        "Sans l'installation, vous auriez payé "
                        f"{fmt_eur(cout + eco)}.")),
        ]
        marges = self.layout_inner.contentsMargins()
        self.layout_inner.addWidget(_MontantsAdaptatifs(
            cartes_montants, self.scroll.viewport(),
            marges.left() + marges.right()))

        # Remarques sur les chiffres ci-dessus : ce qui est reconstitue, et ce
        # qui n'est pas encore arrive. Chacune nomme SA grandeur avant de
        # donner son nombre de jours -- empilees et toutes commencees par un
        # chiffre, elles se lisaient comme un seul decompte (19/09/2026).
        # Le detail va en infobulle : la ligne doit se lire d'un coup d'oeil.
        notes = notes_donnees(
            df, getattr(self.data, "jours_en_attente", []),
            start_oa=self.data.start_oa,
            acheteur=getattr(self.data, "acheteur", "EDF OA"))
        if notes:
            self.layout_inner.addWidget(self._carte_remarques(notes))

        # Etape 2 (groupe B de l'audit) : ou en est le remboursement de
        # l'installation, puis la production au fil des jours, a la place de
        # deux graphiques hebdomadaires peu parlants (flux et bilan).
        remboursement = self._carte_remboursement()
        if remboursement is not None:
            self.layout_inner.addWidget(remboursement)
        self.layout_inner.addWidget(self._carte_production_jours(df))
        self.layout_inner.addStretch(1)

    # ------------------------------------------------------------------
    # En-tete graphique
    # ------------------------------------------------------------------
    @staticmethod
    def _tuile_soleil() -> QFrame:
        """Tuile des deux chiffres du haut : fond ivoire, trait jaune (le
        soleil) de 3 px en haut, comme les tuiles du bilan (style
        QFrame[role="kpi"] de gui_theme.py). Choix de l'auteur, 29/09/2026 :
        ce sont des chiffres cles, pas des cartes a bandeau."""
        tuile = QFrame()
        tuile.setProperty("role", "kpi")
        tuile.setProperty("variant", "prod")
        return tuile

    def _carte_jauge(self, ratio_ap: float) -> QFrame:
        """La jauge d'autoproduction et sa phrase."""
        card = self._tuile_soleil()
        h = QHBoxLayout(card)
        h.setContentsMargins(20, 16, 20, 16)
        h.setSpacing(18)
        h.addWidget(Jauge(ratio_ap / 100, CC["production"], self.theme["border"],
                          self.theme["text_primary"], "de soleil"))
        col = QVBoxLayout()
        col.setSpacing(4)
        titre = QLabel("AUTOPRODUCTION")
        titre.setObjectName("KpiLabel")
        # La jauge donne le chiffre ; la phrase dit seulement ce qu'il
        # mesure (le repeter faisait trois fois le meme 39 % a l'ecran).
        phrase = QLabel("Part de ce que la maison consomme qui vient de vos "
                        "panneaux")
        phrase.setWordWrap(True)
        phrase.setStyleSheet(
            f"color: {self.theme['text_secondary']}; font-size: 13px; "
            "background: transparent;")
        col.addStretch(1)
        col.addWidget(titre)
        col.addWidget(phrase)
        col.addStretch(1)
        h.addLayout(col, stretch=1)
        return card

    def _carte_production(self, df: pd.DataFrame, period: str,
                          prod: float) -> QFrame:
        """La production de la periode, sa comparaison a l'an dernier et
        l'allure de ses jours (ou semaines, ou mois selon la duree)."""
        card = self._tuile_soleil()
        v = QVBoxLayout(card)
        v.setContentsMargins(20, 16, 20, 14)
        v.setSpacing(6)
        tete = QHBoxLayout()
        titre = QLabel(f"PRODUCTION — {libelle_periode(period).upper()}")
        titre.setObjectName("KpiLabel")
        tete.addWidget(titre)
        tete.addStretch(1)
        badge = self._badge_n1(df, period, prod)
        if badge is not None:
            tete.addWidget(badge)
        v.addLayout(tete)
        valeur = QLabel(fmt_kwh(prod))
        valeur.setFont(police_tabulaire(gras=True))
        # Taille dans la feuille de style du label : posee par setFont, elle
        # etait ecrasee par celle de l'application (le chiffre sortait petit).
        valeur.setStyleSheet(
            f"color: {self.theme['text_primary']}; background: transparent; "
            "font-size: 32px; font-weight: 700;")
        v.addWidget(valeur)
        v.addWidget(MiniBarres(self._allure_production(df), CC["production"]))
        return card

    @staticmethod
    def _pas_production(df: pd.DataFrame) -> str:
        """Jour par jour sur un mois (ou deux), semaine par semaine sur une
        annee, mois par mois au-dela. Une seule regle pour la mini-courbe et
        la carte « production au fil des jours » : elle etait recopiee."""
        jours = len(df)
        return "D" if jours <= 62 else ("W" if jours <= 400 else "MS")

    @staticmethod
    def _allure_production(df: pd.DataFrame) -> list[float]:
        """Les batons de la mini-courbe : un par jour sur un mois, un par
        semaine sur une annee, un par mois au-dela. Assez pour voir l'allure,
        jamais au point de ne plus distinguer les batons."""
        freq = DashboardView._pas_production(df)
        return df["production_kwh"].resample(freq).sum().tolist()

    def _badge_n1(self, df: pd.DataFrame, period: str,
                  prod: float) -> QLabel | None:
        """« +24 % par rapport à septembre 2025 », calcule comme l'onglet Comparaison N
        vs N-1 : une periode en cours est comparee aux MEMES dates de l'an
        passe. None quand il n'y a rien a comparer."""
        precedente = periode_precedente(period)
        if precedente is None:
            return None
        df_n1 = filter_period(self.data.df, precedente, self.data.start_oa)
        df_n, df_n1, _limite, debut = couper_aux_memes_dates(
            df, df_n1, period, self.data.start_oa)
        base = float(df_n1["production_kwh"].sum()) if not df_n1.empty else 0.0
        if base <= 0 or df_n.empty:
            return None
        if debut is not None:
            # L'an passe commence en cours de periode : la production de N
            # est recomptee sur les memes jours.
            prod = float(df_n["production_kwh"].sum())
        ecart = (prod - base) / base * 100
        # « - », le signe de tous les montants de l'appli (05/10/2026).
        signe = "+" if ecart >= 0 else "-"
        depuis = f" (depuis le {debut:%d/%m})" if debut is not None else ""
        if round(ecart) == 0:
            # « −0 % » n'a pas de sens (audit du 04/10/2026).
            texte = "stable"
            encre, fond = "text_muted", "primary_bg"
        else:
            texte = f"{signe}{abs(ecart):.0f}\xa0%"
            encre, fond = (("credit", "credit_bg") if ecart >= 0
                           else ("debit", "debit_bg"))
        badge = QLabel(f"{texte} par rapport à "
                       f"{libelle_periode(precedente).lower()}{depuis}")
        badge.setStyleSheet(
            f"color: {self.theme[encre]}; background: {self.theme[fond]}; "
            "font-size: 11px; font-weight: 600; padding: 3px 8px; "
            "border-radius: 6px;")
        return badge

    def _carte_repartition(self, auto, inj, sout, conso, ratio_ac, ratio_inj,
                           ratio_ap, ve, ve_eur: float = 0.0) -> QFrame:
        """Deux barres : ou va la production, d'ou vient la consommation.

        Avec des recharges de vehicule (application Recharges VE), la part du
        reseau qui part dans la voiture a son propre morceau de barre et sa
        propre ligne : reduite a une mention en petit texte gris, elle ne se
        voyait plus (remarque de l'auteur, 14/09/2026).
        """
        # Titre dans le bandeau bleute, comme la carte de la page Repartition
        # energie qui montre la meme chose en detail (29/09/2026).
        card = Card(titre="Circulation de l'énergie")
        v = card.corps

        def titre(texte: str) -> QLabel:
            lbl = QLabel(texte)
            lbl.setStyleSheet(
                f"color: {self.theme['text_secondary']}; font-size: 13px; "
                "background: transparent;")
            return lbl

        def legende(texte: str) -> QLabel:
            lbl = QLabel(texte)
            lbl.setWordWrap(True)
            lbl.setStyleSheet(
                f"color: {self.theme['text_muted']}; font-size: 11px; "
                "background: transparent;")
            return lbl

        v.addWidget(titre("Où va votre soleil"))
        # Chaque morceau de barre a des libelles de secours, du plus long au
        # plus court : la barre ecrit le plus long qui tient (moitie d'ecran)
        v.addWidget(BarreRepartition([
            ([f"Consommé {fmt_kwh(auto)}", fmt_kwh(auto)],
             auto, CC["autoconso"]),
            ([f"Vendu à {self.data.acheteur} {fmt_kwh(inj)}",
              f"Vendu {fmt_kwh(inj)}", fmt_kwh(inj)]
             if self.data.vend else
             [f"Injecté {fmt_kwh(inj)}", fmt_kwh(inj)], inj, CC["injection"]),
        ]))
        # Chaque legende nomme la base de ses pourcentages : la production
        # ici, la consommation plus bas. Sans elle, « 38,3 % consomme sur
        # place » et « 39,0 % de soleil » (memes kWh, bases differentes) se
        # confondaient (relecture du 29/09/2026).
        v.addWidget(legende(
            f"Sur {fmt_kwh(auto + inj)} produits : {fmt_pct(ratio_ac)} "
            f"consommés sur place, {fmt_pct(ratio_inj)} "
            f"{'vendus' if self.data.vend else 'injectés'}"))
        v.addSpacing(8)
        v.addWidget(titre("D'où vient votre électricité"))
        avec_ve = ve > 0 and sout > 0
        if avec_ve:
            maison = max(sout - ve, 0.0)
            segments = [
                ([f"☀️ Soleil {fmt_kwh(auto)}", f"☀️ {fmt_kwh(auto)}", "☀️"],
                 auto, CC["production"]),
                ([f"🏠 Réseau, maison {fmt_kwh(maison)}",
                  f"🏠 Maison {fmt_kwh(maison)}", f"🏠 {fmt_kwh(maison)}",
                  "🏠"], maison, CC["soutirage"]),
                ([f"🚗 Réseau, véhicule {fmt_kwh(ve)}",
                  f"🚗 Véhicule {fmt_kwh(ve)}", f"🚗 {fmt_kwh(ve)}",
                  f"🚗 {fmt_kwh(ve).removesuffix(ESPACE + 'kWh')}", "🚗"],
                 ve, self.theme["info"]),
            ]
        else:
            segments = [
                ([f"Soleil {fmt_kwh(auto)}", fmt_kwh(auto)],
                 auto, CC["production"]),
                ([f"Réseau {fmt_kwh(sout)}", fmt_kwh(sout)],
                 sout, CC["soutirage"]),
            ]
        v.addWidget(BarreRepartition(segments))
        v.addWidget(legende(
            f"Sur {fmt_kwh(conso)} consommés : {fmt_pct(ratio_ap)} de soleil, "
            f"{fmt_pct(100 - ratio_ap)} du réseau"))
        if avec_ve:
            ligne_ve = (f"🚗 Recharge du véhicule : {fmt_kwh(ve)}, soit "
                        f"{fmt_pct(ve / sout * 100)} de l'électricité achetée "
                        "au réseau")
            if ve_eur > 0:
                ligne_ve += f", pour {fmt_eur(ve_eur)}"
            vehicule = QLabel(ligne_ve)
            vehicule.setWordWrap(True)
            vehicule.setStyleSheet(
                f"color: {self.theme['text_primary']}; font-size: 13px; "
                "font-weight: 600; background: transparent; padding-top: 4px;")
            v.addWidget(vehicule)
        return card

    def _carte_releves_reseau_manquants(self, jours) -> QFrame:
        """Production connue, releves du reseau absents : dire ce qui manque."""
        jours = sorted(jours)
        n = len(jours)
        if n == 1:
            quoi = f"1 journée de production (le {jours[0]:%d/%m/%Y})"
        else:
            quoi = (f"{n} journées de production (du {jours[0]:%d/%m/%Y} "
                    f"au {jours[-1]:%d/%m/%Y})")
        card = Card()
        v = QVBoxLayout(card)
        v.setContentsMargins(28, 18, 28, 18)
        texte = QLabel(
            f"<p><b>Vos relevés sont bien là : {quoi}.</b></p>"
            "<p>Il manque encore la <b>consommation</b> et l'<b>injection</b> "
            "de ces journées, que publie Enedis (ou le rapport de votre "
            "onduleur, s'il les mesure). Sans elles, l'application ne peut "
            "calculer ni votre autoconsommation ni vos ventes : ces journées "
            "attendent. Importez-les depuis l'onglet <b>Saisie "
            "quotidienne</b> ; rien de ce qui est déjà saisi ne sera perdu.</p>")
        texte.setTextFormat(Qt.RichText)
        texte.setWordWrap(True)
        texte.setStyleSheet(
            f"color: {self.theme['text_primary']}; font-size: 13px;")
        v.addWidget(texte)
        return card

    def _carte_premiers_pas(self) -> QFrame:
        """Ce qu'un nouvel utilisateur doit faire, dans l'ordre."""
        # Titre dans le bandeau bleute de la carte, comme les autres (charte ;
        # audit du 08/10/2026 : c'etait un QLabel en ligne, hors bandeau).
        card = Card(titre="Pour commencer")
        v = card.corps
        v.setContentsMargins(28, 14, 28, 24)
        v.setSpacing(10)
        texte = QLabel(
            "<p><b>1. Décrivez votre installation</b> avec le bouton "
            "<b>Remplir mes réglages</b> ci-dessous : puissance, coût, dates "
            "du contrat, prix de votre fournisseur. Les valeurs affichées pour "
            "l'instant sont celles d'un exemple.</p>"
            "<p><b>2. Faites entrer vos relevés.</b> Onglet <b>Saisie "
            "quotidienne</b>, boutons <b>Importer…</b> : un fichier téléchargé "
            "sur le site d'Enedis (consommation, injection) ou de votre "
            "onduleur (production). La saisie à la main marche aussi.</p>"
            "<p><b>3. Revenez ici.</b> Le tableau de bord se remplit tout "
            "seul. La <b>Notice</b> explique chaque écran.</p>")
        texte.setTextFormat(Qt.RichText)
        texte.setWordWrap(True)
        texte.setStyleSheet(
            f"color: {self.theme['text_secondary']}; font-size: 13px;")
        v.addWidget(texte)
        if callable(self.ouvrir_reglages):
            bouton = QPushButton("Remplir mes réglages")
            bouton.setCursor(Qt.PointingHandCursor)
            bouton.clicked.connect(self.ouvrir_reglages)
            v.addWidget(bouton, alignment=Qt.AlignLeft)
        return card

    def _bandeau_fraicheur(self) -> QLabel:
        """Age des donnees, grandeur par grandeur, en tete du tableau de bord."""
        texte, en_retard = fraicheur_donnees(
            self.data.dernieres_saisies,
            illisibles=getattr(self.data, "dates_illisibles", None),
            valeurs_illisibles=getattr(self.data, "valeurs_illisibles", None),
            valeurs_negatives=getattr(self.data, "valeurs_negatives", None))
        lbl = QLabel(("⚠ " if en_retard else "✓ ") + texte)
        lbl.setWordWrap(True)
        couleur = self.theme["warm_ink"] if en_retard else self.theme["text_muted"]
        fond = self.theme["warm_bg"] if en_retard else "transparent"
        # Bandeau d'alerte : avec son cadre orange (charte, audit du
        # 08/10/2026) ; sans alerte, une simple ligne discrete.
        cadre = (f"1px solid {self.theme['warm']}" if en_retard
                 else "1px solid transparent")
        lbl.setStyleSheet(
            f"color: {couleur}; background: {fond}; border: {cadre}; "
            "font-size: 11px; padding: 6px 10px; "
            "border-radius: 4px;")  # 4 px : un bandeau (charte)
        return lbl

    def _bandeau_sauvegarde(self) -> QLabel | None:
        """Le rappel de sauvegarde externe, sous la fraicheur des donnees,
        dans le meme style ; None s'il n'y a rien a dire."""
        texte = self.rappel_sauvegarde() if callable(
            self.rappel_sauvegarde) else None
        if not texte:
            return None
        lbl = QLabel("💾 " + texte)
        lbl.setWordWrap(True)
        lbl.setStyleSheet(
            f"color: {self.theme['warm_ink']}; "
            f"background: {self.theme['warm_bg']}; "
            f"border: 1px solid {self.theme['warm']}; font-size: 11px; "
            f"padding: 6px 10px; border-radius: 4px;")  # 4 px : un bandeau (charte)
        return lbl

    def _carte_remarques(self, notes) -> QFrame:
        """Les remarques sur les chiffres : une grandeur par ligne.

        L'intitule en gras dit de quoi on parle AVANT le nombre de jours,
        et l'explication complete passe en infobulle, comme sur les cartes du
        bilan. Un intitule de section les rassemble : ce sont des precisions,
        pas des erreurs -- lues en vrac, elles inquietent.
        """
        boite = QFrame()
        v = QVBoxLayout(boite)
        v.setContentsMargins(0, 4, 0, 0)
        v.setSpacing(3)

        chapeau = QLabel("À savoir sur ces chiffres")
        chapeau.setStyleSheet(
            f"color: {self.theme['text_muted']}; font-size: 11px; "
            "font-weight: 600;")
        v.addWidget(chapeau)

        for titre, resume, aide in notes:
            ligne = QLabel(f"• <b>{titre}</b> — {resume}")
            ligne.setWordWrap(True)
            ligne.setToolTip(aide)
            ligne.setStyleSheet(
                f"color: {self.theme['text_muted']}; font-size: 11px;")
            v.addWidget(ligne)
        return boite

    def _carte_remboursement(self) -> QFrame | None:
        """Ou en est le remboursement de l'installation. Depuis la mise en
        service, quelle que soit la periode choisie en haut : c'est un cumul.
        Meme calcul que la Synthese financiere (amortissement())."""
        am = amortissement(self.data)
        if am is None or am["invest"] <= 0:
            return None
        ratio = am["recupere"] / am["invest"]
        # Titre dans le bandeau bleute, du meme nom que la carte de la
        # Synthese financiere (29/09/2026) ; le pourcentage a droite de la
        # jauge.
        # La vraie date de depart : le premier releve. Quand il arrive
        # longtemps apres la mise en service, ce qui a ete recupere avant
        # n'est pas compte, et on le dit (audit du 04/10/2026).
        premier = pd.Timestamp(self.data.df.index.min())
        # Sous-titre court (charte : ~110 signes) ; la mise en service va
        # dans la ligne de detail, qui passe a la ligne (05/10/2026).
        sous_titre = (f"Depuis le premier relevé, le {premier:%d/%m/%Y}, "
                      "quelle que soit la période choisie.")
        try:
            mes = pd.Timestamp(
                self.data.cfg["installation"]["date_mise_en_service"])
        except (KeyError, TypeError, ValueError):
            mes = None
        avant = ""
        if mes is not None and premier - mes > pd.Timedelta(days=31):
            avant = (f" Mise en service le {mes:%d/%m/%Y} : ce que "
                     "l'installation a rapporté avant n'est pas compté.")
        card = Card(titre="Remboursement de l'installation",
                    sous_titre=sous_titre)
        v = card.corps
        v.setSpacing(8)
        ligne = QHBoxLayout()
        ligne.setSpacing(12)
        ligne.addWidget(BarMeter(min(ratio, 1.0), CC["autoconso"],
                                 self.theme["border"], hauteur=12), stretch=1)
        pourcentage = QLabel(f"{min(ratio, 1.0) * 100:.0f}\xa0%")
        pourcentage.setStyleSheet(
            f"color: {self.theme['text_primary']}; font-size: 18px; "
            "font-weight: 700; background: transparent;")
        ligne.addWidget(pourcentage)
        v.addLayout(ligne)
        sources = ([f"vente à {self.data.acheteur}"] if self.data.vend else [])
        sources.append("économies")
        if self.data.oa.prime_duree:
            sources.append("primes déjà perçues")
        detail = (f"{fmt_eur(am['recupere'])} récupérés sur "
                  f"{fmt_eur(am['invest'])} : "
                  + (", ".join(sources[:-1]) + " et " + sources[-1]
                     if len(sources) > 1 else sources[0]) + ".")
        if ratio >= 1:
            detail += " L'installation est remboursée."
        elif am["roi_an"]:
            fin = (pd.Timestamp(self.data.df.index.min())
                   + pd.Timedelta(days=round(am["roi_an"] * 365.25)))
            detail += (f" Au rythme actuel, remboursement complet vers "
                       f"{fin.year} (voir la Synthèse financière)."
                       + phrase_apres_contrat(self.data, fin))
        elif am["jours_avant_estimation"]:
            detail += (" La date de remboursement s'estimera après un an de "
                       "relevés.")
        detail += avant
        note = QLabel(detail)
        note.setWordWrap(True)
        note.setStyleSheet(
            f"color: {self.theme['text_muted']}; font-size: 11px; "
            "background: transparent;")
        v.addWidget(note)
        return card

    # (frequence, titre, nom du record, format des dates) selon la duree.
    PAS_PRODUCTION = {
        "D": ("jour par jour", "Meilleur jour", "%d/%m"),
        "W": ("semaine par semaine", "Meilleure semaine, celle du", "%d/%m"),
        "MS": ("mois par mois", "Meilleur mois", "%m/%Y"),
    }

    def _carte_production_jours(self, df: pd.DataFrame) -> QFrame:
        """La production au fil de la periode, le meilleur jour (ou semaine,
        ou mois) en couleur pleine et chiffre, les autres adoucis."""
        freq = self._pas_production(df)
        titre, nom_record, fmt_date = self.PAS_PRODUCTION[freq]
        serie = df["production_kwh"].resample(freq).sum()
        if freq == "W":
            # pandas date une semaine de son dimanche : on la date du lundi.
            serie.index = serie.index - pd.Timedelta(days=6)

        # Titre dans le bandeau de la carte, comme dans Pecule (29/09/2026) ;
        # le record du meilleur jour, juste dessous, a droite.
        card = Card(titre=f"Production {titre}")
        v = card.corps
        v.setContentsMargins(16, 8, 16, 14)
        tete = QHBoxLayout()
        tete.addStretch(1)
        valeurs = serie.values
        # Semaines et mois incomplets (debut des releves, periode en cours) :
        # traces hachures, et jamais « meilleur » (audit du 04/10/2026).
        incomplets = self._pas_incomplets(df, serie, freq)
        candidats = [i for i in range(len(valeurs))
                     if not incomplets[i] and valeurs[i] > 0]
        meilleur = (max(candidats, key=lambda i: valeurs[i])
                    if candidats else None)
        if meilleur is not None:
            record = QLabel(
                f"🏆 {nom_record} {serie.index[meilleur].strftime(fmt_date)} : "
                f"{fmt_kwh(valeurs[meilleur])}")
            record.setStyleSheet(
                f"color: {self.theme['text_secondary']}; font-size: 12px; "
                "background: transparent;")
            tete.addWidget(record, alignment=Qt.AlignTop)
        v.addLayout(tete)

        canvas = MplCanvas(width=8, height=3.0, dpi=100)
        canvas.setMinimumHeight(270)
        canvas.apply_theme(mpl_style(self.theme))
        ax = canvas.fig.add_subplot(111)
        x = np.arange(len(serie.index))
        # La teinte pale du theme : sable en sombre, pastel en clair.
        adoucie = adoucir(CC["production"])
        couleurs = [CC["production"] if i == meilleur else adoucie
                    for i in range(len(x))]
        barres = ax.bar(x, valeurs, 0.7, color=couleurs)
        for i, barre in enumerate(barres):
            if incomplets[i]:
                barre.set_facecolor(mcolors.to_rgba(CC["production"], 0.18))
                barre.set_hatch("///")
                barre.set_edgecolor(CC["production"])
        # Chaque barre porte son chiffre (demande du 15/09/2026) ; celui du
        # meilleur jour reste mis en valeur, en gras.
        textes = chiffres_sur_barres(ax, [barres],
                                     decimales=1 if freq == "D" else 0)
        if meilleur is not None:
            textes[0][meilleur].set_fontweight("bold")
        if freq == "D" and serie.index.to_period("M").nunique() == 1:
            self._jours_du_mois(ax, serie.index)
        else:
            self._etiquettes_x(ax, serie.index, fmt_date)
        ax.set_ylabel("kWh")
        avec_soleil = self._courbe_soleil(ax, df, freq, serie.index)
        canvas.fig.tight_layout()
        v.addWidget(canvas)
        if avec_soleil:
            note = QLabel(
                "Ligne : ce que vos panneaux auraient dû produire avec le "
                "soleil du jour. Une barre nettement sous la ligne mérite un "
                f"coup d'œil aux panneaux. {ens.ATTRIBUTION}.")
            note.setObjectName("SectionSub")
            note.setWordWrap(True)
            v.addWidget(note)
        if any(incomplets):
            unite = "mois" if freq == "MS" else "semaines"
            note = QLabel(f"Hachurés : {unite} incomplets (début des "
                          "relevés, période en cours).")
            note.setObjectName("SectionSub")
            note.setWordWrap(True)
            v.addWidget(note)
        return card

    _JOURS_SEMAINE = ["lundi", "mardi", "mercredi", "jeudi", "vendredi",
                      "samedi", "dimanche"]

    def _carte_soleil(self, df: pd.DataFrame, period: str) -> QFrame | None:
        """« Soleil du mois » : le jour le plus ensoleille, les heures de
        soleil, les beaux jours, et la production face a l'attendu."""
        bilan = ens.bilan_soleil(df)
        if bilan is None:
            return None
        titre = ("Soleil du mois" if period.startswith("month-")
                 else "Soleil de la période")
        card = Card(titre=titre)
        v = card.corps
        v.setSpacing(6)

        jour = bilan["jour_max"]
        nom_jour = f"{self._JOURS_SEMAINE[jour.weekday()]} {jour:%d/%m}"
        if bilan["heures_max"] is not None:
            detail = f"{round(bilan['heures_max'])}{ESPACE}h de soleil"
        else:
            detail = (f"{bilan['irr_max']:.1f}".replace(".", ",")
                      + f"{ESPACE}kWh/m² reçus")
        if bilan["prod_max"] is not None:
            detail += f", {fmt_kwh(bilan['prod_max'])} produits"
        record = QLabel(f"☀️ Jour le plus ensoleillé : <b>{nom_jour}</b>, "
                        f"{detail}")
        record.setTextFormat(Qt.RichText)
        record.setStyleSheet(
            f"color: {self.theme['text_primary']}; font-size: 15px;"
            " background: transparent;")
        record.setWordWrap(True)
        v.addWidget(record)

        n = bilan["jours"]
        morceaux = []
        if bilan["heures"] is not None:
            morceaux.append(f"{round(bilan['heures'])}{ESPACE}h de soleil "
                            "en tout")
        repartition = [f"{n[code]} {self._mot_jours(code, n[code])}"
                       for code in ("soleil", "nuageux", "couvert")
                       if n[code]]
        if repartition:
            morceaux.append(", ".join(repartition))
        if morceaux:
            ligne = QLabel(" · ".join(morceaux))
            ligne.setObjectName("SectionSub")
            ligne.setWordWrap(True)
            v.addWidget(ligne)

        if bilan["attendu"]:
            part = bilan["production"] / bilan["attendu"]
            couleur = (self.theme["credit"] if part >= 0.9
                       else self.theme["debit"] if part < 0.75
                       else self.theme["text_primary"])
            verdict = ("vos panneaux ont bien travaillé" if part >= 0.9
                       else "nettement moins que ce que le soleil "
                            "permettait : jetez un œil aux panneaux"
                       if part < 0.75 else "un peu en dessous")
            phrase = QLabel(
                f"Production : <b>{fmt_kwh(bilan['production'])}</b> pour "
                f"{fmt_kwh(bilan['attendu'])} attendus avec ce soleil "
                f"(<span style='color:{couleur}'><b>{part * 100:.0f}"
                f"{ESPACE}%</b></span>) : {verdict}.")
            phrase.setTextFormat(Qt.RichText)
            phrase.setWordWrap(True)
            phrase.setStyleSheet("background: transparent;")
            v.addWidget(phrase)
        else:
            manque = QLabel("Production attendue : importez votre production "
                            "pour la comparer au soleil reçu.")
            manque.setObjectName("SectionSub")
            manque.setWordWrap(True)
            v.addWidget(manque)
        return card

    @staticmethod
    def _mot_jours(code: str, n: int) -> str:
        icone, _ = ens.TEMPS[code]
        mots = {"soleil": ("beau jour", "beaux jours"),
                "nuageux": ("jour nuageux", "jours nuageux"),
                "couvert": ("jour couvert", "jours couverts")}[code]
        return f"{mots[0] if n == 1 else mots[1]} {icone}"

    def _courbe_soleil(self, ax, df: pd.DataFrame, freq: str,
                       index) -> bool:
        """La production attendue avec le soleil de chaque jour, en ligne
        sur la meme echelle que les barres (kWh) : une barre nettement sous
        la ligne merite un coup d'oeil. Rien (False) tant que
        l'ensoleillement n'est pas recupere."""
        if ("attendu_kwh" not in df.columns
                or not df["attendu_kwh"].notna().any()):
            return False
        attendu = df["attendu_kwh"]
        if "production_absente" in df.columns:
            attendu = attendu.where(~df["production_absente"].astype(bool))
        # min_count : un pas sans aucune valeur reste vide, pas a zero.
        attendu = attendu.resample(freq).sum(min_count=1)
        if freq == "W":
            attendu.index = attendu.index - pd.Timedelta(days=6)
        attendu = attendu.reindex(index)
        if not attendu.notna().any():
            return False
        ax.plot(np.arange(len(index)), attendu.values,
                color=CC["primary"], linewidth=1.4, marker="o",
                markersize=2.5, alpha=0.85)
        haut = max(float(np.nanmax(attendu.values)), ax.get_ylim()[1])
        ax.set_ylim(0, haut * 1.08)
        return True

    def _couleur_montant(self, montant: float) -> str | None:
        """Vert positif, rouge negatif, encre pour zero : « 0,00 » ne prend
        ni signe ni couleur (charte)."""
        if round(montant, 2) == 0:
            return None
        return self.theme["credit"] if montant > 0 else self.theme["debit"]

    @staticmethod
    def _pas_incomplets(df: pd.DataFrame, serie: pd.Series,
                        freq: str) -> list[bool]:
        """Pour chaque barre, vrai si sa semaine ou son mois n'a pas un
        releve chaque jour. Le jour par jour n'a rien d'incomplet."""
        if freq == "D":
            return [False] * len(serie)
        jours = df["production_kwh"].resample(freq).count()
        resultat = []
        for debut, nombre in zip(serie.index, jours.values, strict=True):
            attendu = (pd.Period(debut, freq="M").days_in_month
                       if freq == "MS" else 7)
            resultat.append(int(nombre) < attendu)
        return resultat

    @staticmethod
    def _jours_du_mois(ax, index) -> None:
        """Un seul mois : le numero du jour sous chaque barre, a plat, et le
        mois une fois sous l'axe. Charte (29/09/2026) : raccourcir avant de
        tourner ; « 01/09 » penche a 45°, un jour sur deux, se lisait mal."""
        x = np.arange(len(index))
        ax.set_xticks(x)
        ax.set_xticklabels([str(d.day) for d in index], rotation=0,
                           fontsize=9)
        ax.set_xlabel(label_mois_fr(index[0].to_period("M")))

    @staticmethod
    def _etiquettes_x(ax, index, fmt_date: str) -> None:
        """Etiquettes de l'axe des x, espacees pour rester lisibles."""
        x = np.arange(len(index))
        # Au-dela de 18 graduations les libelles se chevauchent : on n'en
        # garde qu'une sur deux (ou trois), les barres restent toutes la.
        pas = 1 if len(index) <= 18 else (2 if len(index) <= 36 else 3)
        ax.set_xticks(x[::pas])
        ax.set_xticklabels([d.strftime(fmt_date) for d in index[::pas]],
                           rotation=45, ha="right")

