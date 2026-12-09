"""Vue Saisie quotidienne : tableau editable pour ajouter / corriger les releves."""
from __future__ import annotations

import os
import sys
from datetime import datetime

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QTableWidget,
    QTableWidgetItem,
)

import data_loaders as dl
import ensoleillement as ens
import reglages
from accords import accorde, pluriel
from app_data import AppData
from erreurs import erreur_en_clair
from gui_theme import theme_actif
from gui_widgets import SectionTitle, choisir, confirmer
from views._base import BaseView
from views._helpers import phrase_import, resume_import

# Abreviations des jours, lundi en premier (comme datetime.weekday()).
JOURS_COURTS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]


def texte_import_impossible(exc: Exception) -> str:
    """Le texte de la boîte « Import impossible ».

    Un refus rédigé par l'application elle-même (ValueError : courbe de
    charge, mauvais bouton, ancien classeur...) explique déjà tout : lui
    ajouter « le fichier est peut-être abîmé » le contredisait (N20, audit
    du 11-11-2026). Pour une erreur technique de Python, la piste du fichier
    abîmé ou d'un autre format reste donnée."""
    texte = f"Import impossible :\n\n{erreur_en_clair(exc)}"
    if type(exc) is ValueError:
        return texte
    return (texte + "\n\nLe fichier est peut-être abîmé, ou d'un autre "
            "format que celui attendu.")


class _DelegueDate(QStyledItemDelegate):
    """Affiche le jour de la semaine devant la date : « mer. 23/09/2026 ».

    Seul l'AFFICHAGE change : le texte de la case reste « 23/09/2026 »,
    c'est lui qu'on retrouve en modifiant la case et lui qu'on enregistre.
    Une date illisible (en cours de frappe) s'affiche telle quelle.
    """

    def displayText(self, value, locale):
        texte = str(value or "").strip()
        try:
            jour = datetime.strptime(texte, "%d/%m/%Y")
        except ValueError:
            return texte
        return f"{JOURS_COURTS[jour.weekday()]} {texte}"


# Marque posee sur les cases a remplir de la ligne du jour.
ROLE_A_SAISIR = Qt.UserRole + 1
# Derniere bonne date d'une ligne neuve, remise si la case est effacee ou
# abimee (demande du 27/10/2026).
ROLE_DATE_VALIDE = Qt.UserRole + 2
# Les couleurs de ces cases viennent du theme (12/10/2026, mode sombre) :
# - cadre : le bleu d'accent (#316AC5 en clair, 5,2 pour 1 sur le blanc,
#   4,9 sur le jaune) ;
# - invite « à saisir » : le gris discret (#666666 en clair) ;
# - fond de la ligne du jour : le jaune d'information (#FFFBE6 en clair).


class _DelegueASaisir(QStyledItemDelegate):
    """Dessine les cases a remplir comme des cases de formulaire.

    Demande du 09/10/2026 : le seul fond jaune pale de la ligne du jour se
    distinguait a peine des autres lignes. Chaque case a remplir devient une
    case blanche encadree de bleu (cadre plus epais sur la case active), et
    une case vide affiche « à saisir » en gris. Les autres cases gardent le
    dessin ordinaire.
    """

    def paint(self, painter, option, index):
        if not index.data(ROLE_A_SAISIR):
            super().paint(painter, option, index)
            return
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        # Autour de la case, le fond propre de la case s'il en a un (le
        # jaune de la ligne du jour) ; sinon le tableau a deja peint celui
        # de la ligne (blanc ou gris alterne).
        fond = index.data(Qt.BackgroundRole)
        if fond is not None:
            painter.fillRect(option.rect, fond)
        case = option.rect.adjusted(4, 4, -4, -4)
        active = bool(option.state & QStyle.State_Selected)
        t = theme_actif()
        stylo = QPen(QColor(t["primary"]), 2 if active else 1)
        painter.setPen(stylo)
        painter.setBrush(QColor(t["bg_saisie"]))
        painter.drawRoundedRect(case, 4, 4)
        # Le texte, cale a droite comme les autres chiffres.
        zone = case.adjusted(6, 0, -10, 0)
        texte = str(index.data(Qt.DisplayRole) or "")
        police = QFont(option.font)
        if texte.strip():
            painter.setPen(QColor(t["text_primary"]))
        else:
            texte = "à saisir"
            police.setItalic(True)
            painter.setPen(QColor(t["text_muted"]))
        painter.setFont(police)
        painter.drawText(zone, Qt.AlignRight | Qt.AlignVCenter, texte)
        painter.restore()


class SaisieView(BaseView):
    """Tableau editable pour ajouter / modifier les releves journaliers."""

    utilise_periode = False  # editeur : montre toujours les derniers releves

    COLS = ["Date", "Prod_Jour", "Inj_Jour",
            "Conso_réseau_Jour", "Conso_HC", "Conso_HP"]
    HEADERS_AFFICHE = ["Date", "Production\n(kWh)", "Injection\n(kWh)",
                       "Achat au réseau\n(kWh)", "Heures creuses\n(kWh)",
                       "Heures pleines\n(kWh)"]
    NB_LIGNES_AFFICHEES = 30

    def __init__(self, data: AppData, theme: dict, parent=None):
        super().__init__(data, theme, parent)
        self.toutes_lignes: list[dict[str, str]] = []
        self.status_label: QLabel | None = None
        self.table: QTableWidget | None = None
        self.reload_callback = None  # set by MainWindow
        self._cache_mtime: float | None = None
        self._dates_illisibles: list[str] = []
        self._dates_en_double: list[str] = []
        self._soleil: dict = {}

    def populate(self, period: str) -> None:
        path = self.data.releves_path
        if not path:
            self.layout_inner.addWidget(self._empty_card(
                "Le CSV de relevés n'est pas configuré. "
                "Ajoutez sources.releves_csv dans config.yaml."
            ))
            return

        # Cache : on relit le CSV seulement si le fichier a change sur disque
        # (mtime different) ou si le cache est invalide (None apres _recharger).
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = None
        if (
            not self.toutes_lignes
            or self._cache_mtime is None
            or mtime != self._cache_mtime
        ):
            self.toutes_lignes = dl.read_releves_raw(path)
            # Releve en meme temps que la lecture : recompter a chaque
            # affichage de la vue relirait le fichier pour rien.
            self._dates_illisibles = dl.dates_illisibles(path)
            self._dates_en_double = dl.dates_en_double(path)
            self._cache_mtime = mtime

        # Sans titre : il redisait celui de la page (30/09/2026).
        self.layout_inner.addWidget(SectionTitle(
            "",
            "La première ligne, sur fond jaune pâle, attend les relevés du "
            "jour : tapez-les dans ses cases encadrées de bleu (une valeur "
            "qui manque à un jour passé est encadrée de même). Modifiez "
            "les valeurs puis cliquez sur Enregistrer. "
            "Décimales avec virgule ; une case peut rester vide.",
        ))

        # Bandeau d'actions
        actions_row = QHBoxLayout()
        actions_row.setSpacing(8)
        btn_ajouter = QPushButton("+ Ajouter une ligne")
        btn_ajouter.setObjectName("ActionBtn")
        btn_ajouter.setCursor(Qt.PointingHandCursor)
        btn_ajouter.clicked.connect(self._ajouter_ligne_vide)

        btn_recharger = QPushButton("Recharger")
        btn_recharger.setObjectName("ActionBtn")
        btn_recharger.setCursor(Qt.PointingHandCursor)
        btn_recharger.clicked.connect(self._recharger)

        # Les boutons portaient le nom des fournisseurs de l'auteur
        # (« Importer Enedis / Octopus », « Importer Enphase ») : qui est
        # ailleurs croyait que cela ne le concernait pas, alors que les
        # deux lecteurs acceptent tout export « date + valeur ». Ils
        # disent maintenant CE QU'ILS IMPORTENT, les marques restant en
        # exemple dans l'infobulle.
        btn_importer = QPushButton("Importer achat au réseau / injection…")
        btn_importer.setObjectName("ActionBtn")
        btn_importer.setCursor(Qt.PointingHandCursor)
        btn_importer.setToolTip(
            "Ce que votre compteur a échangé avec le réseau.\n\n"
            "Classeur Excel Enedis (achat au réseau + injection),\n"
            "export d'index quotidiens Enedis (achat au réseau, détail\n"
            "heures creuses / pleines ET injection), CSV\n"
            "« suivi_conso » de votre fournisseur, ou tout export\n"
            "CSV « date + valeur » d'une seule grandeur.")
        btn_importer.clicked.connect(self._importer_enedis)

        btn_enphase = QPushButton("Importer la production…")
        btn_enphase.setObjectName("ActionBtn")
        btn_enphase.setCursor(Qt.PointingHandCursor)
        btn_enphase.setToolTip(
            "Ce que vos panneaux ont produit.\n\n"
            "Rapport Enphase « Énergie mensuelle » reçu par e-mail\n"
            "(Enlighten > Menu > Système > Rapports), ou l'export\n"
            "de production de votre onduleur : tout fichier\n"
            "« date + valeur » convient, les pas infrajournaliers\n"
            "étant totalisés par jour.\n\n"
            "Le classeur Excel d'un portail d'onduleur (« rapport\n"
            "de centrale » Huawei et semblables) apporte en plus\n"
            "l'injection et la consommation des journées que votre\n"
            "gestionnaire de réseau ne connaît pas encore.")
        btn_enphase.clicked.connect(self._importer_enphase)

        # La seule connexion de l'application, et seulement a ce clic : seule
        # la position de l'installation part chez Open-Meteo.
        btn_soleil = QPushButton("Récupérer l'ensoleillement")
        btn_soleil.setObjectName("ActionBtn")
        btn_soleil.setCursor(Qt.PointingHandCursor)
        btn_soleil.setToolTip(
            "L'ensoleillement de chaque journée depuis la mise en service,\n"
            "chez Open-Meteo (gratuit). Seule la position de l'installation\n"
            "est envoyée ; vos relevés ne quittent pas l'ordinateur.\n\n"
            "La commune se règle dans « Mes réglages ».\n"
            + ens.ATTRIBUTION)
        btn_soleil.clicked.connect(self._recuperer_ensoleillement)

        btn_enregistrer = QPushButton("Enregistrer")
        btn_enregistrer.setObjectName("SaveBtn")
        btn_enregistrer.setCursor(Qt.PointingHandCursor)
        btn_enregistrer.clicked.connect(self._enregistrer)

        self.status_label = QLabel("")
        self.status_label.setStyleSheet(
            f"color: {self.theme['text_muted']}; font-size: 12px;"
        )

        actions_row.addWidget(btn_ajouter)
        actions_row.addWidget(btn_recharger)
        actions_row.addWidget(btn_importer)
        actions_row.addWidget(btn_enphase)
        actions_row.addWidget(btn_soleil)
        actions_row.addStretch(1)
        actions_row.addWidget(self.status_label)
        actions_row.addWidget(btn_enregistrer)
        self.layout_inner.addLayout(actions_row)

        # Tableau
        self.table = QTableWidget()
        # L'ensoleillement, en derniere colonne et en lecture seule, une
        # fois recupere : c'est ici qu'on l'a d'abord cherche (essai du
        # 27/11/2026). Il vient d'Ensoleillement.csv ; l'enregistrement ne
        # lit que les colonnes de COLS, il n'est donc jamais ecrit dans les
        # releves.
        self._soleil = self._lire_soleil()
        entetes = list(self.HEADERS_AFFICHE)
        if self._soleil:
            entetes.append(self.ENTETE_SOLEIL)
        self.table.setColumnCount(len(entetes))
        self.table.setHorizontalHeaderLabels(entetes)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectItems)
        # Le tableau prend toute la hauteur libre (facteur 1 plus bas) ;
        # ce minimum ne sert que sur un petit ecran.
        self.table.setMinimumHeight(320)
        # Lignes un peu plus hautes et un peu d'air dans les cases : les
        # chiffres collaient au trait de separation.
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setStyleSheet(
            "QTableWidget::item { padding-left: 10px; padding-right: 14px;"
            " margin: 0; }")
        self.table.setItemDelegateForColumn(0, _DelegueDate(self.table))
        # Un seul delegue pour les cinq colonnes de valeurs.
        self._delegue_a_saisir = _DelegueASaisir(self.table)
        for i in range(1, len(self.COLS)):
            self.table.setItemDelegateForColumn(i, self._delegue_a_saisir)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeaderItem(0).setTextAlignment(
            Qt.AlignLeft | Qt.AlignVCenter)
        for i in range(1, len(entetes)):
            header.setSectionResizeMode(i, QHeaderView.Stretch)
            # Titre cale a droite, au-dessus de ses chiffres.
            self.table.horizontalHeaderItem(i).setTextAlignment(
                Qt.AlignRight | Qt.AlignVCenter)

        self._remplir_tableau()
        # Branche apres le remplissage : seules les modifications faites
        # ensuite (par l'utilisateur) sont surveillees.
        self.table.itemChanged.connect(self._surveiller_date)
        self.layout_inner.addWidget(self.table, 1)

        texte_info = (
            f"{pluriel(len(self.toutes_lignes), 'relevé')} au total dans le "
            "fichier. "
            f"Les {self.NB_LIGNES_AFFICHEES} derniers jours sont affichés "
            "(les autres sont préservés à la sauvegarde). "
            # On y cherchait le soleil d'un mois passe (27/11/2026) : dire
            # ou le trouver.
            "Pour voir un mois plus ancien : onglet « Relevés journaliers », "
            "en choisissant le mois"
            + (", ensoleillement compris." if self._soleil else ".")
        )
        # Une date que pandas ne sait pas lire reste visible ICI, dans le
        # tableau, mais disparait de tous les calculs. C'est donc le seul
        # endroit ou le signaler serve a quelque chose : c'est aussi le seul
        # ou l'on puisse la corriger.
        if self._dates_illisibles:
            apercu = ", ".join(self._dates_illisibles[:3])
            if len(self._dates_illisibles) > 3:
                apercu += " …"
            n = len(self._dates_illisibles)
            texte_info += (
                f"\n⚠ {pluriel(n, 'date')} {accorde(n, 'illisible')} : "
                f"{apercu}. "
                + ("Cette journée n'entre dans AUCUN calcul tant que sa date"
                   if n == 1 else
                   "Ces journées n'entrent dans AUCUN calcul tant que leur "
                   "date")
                + " n'est pas corrigée dans le tableau ci-dessus."
            )
        # Une date ecrite deux fois : les calculs gardent la derniere ligne
        # du fichier, ici la plus haute des deux (audit du 03-11, D2).
        if self._dates_en_double:
            n = len(self._dates_en_double)
            apercu = ", ".join(self._dates_en_double[:3])
            if n > 3:
                apercu += " …"
            texte_info += (
                f"\n⚠ {pluriel(n, 'date')} en double : {apercu}. "
                "Seule la plus haute des deux lignes compte dans les "
                "calculs : c'est elle qu'il faut corriger.")

        info = QLabel(texte_info)
        info.setWordWrap(True)
        couleur = (self.theme["warm_ink"]
                   if self._dates_illisibles or self._dates_en_double
                   else self.theme["text_muted"])
        info.setStyleSheet(
            f"color: {couleur}; font-size: 11px; padding-top: 4px;"
        )
        self.layout_inner.addWidget(info)

    def _prochaine_date(self) -> str:
        """Date du jour suivant le dernier releve, au format DD/MM/YYYY."""
        if self.toutes_lignes:
            derniere = self.toutes_lignes[-1]["Date"]
            try:
                d = pd.to_datetime(derniere, dayfirst=True, errors="raise")
                return (d + pd.Timedelta(days=1)).strftime("%d/%m/%Y")
            except (ValueError, TypeError) as exc:
                print(
                    f"[warn] _prochaine_date: date '{derniere}' invalide "
                    f"({exc}), fallback sur today",
                    file=sys.stderr,
                )
        return pd.Timestamp.today().strftime("%d/%m/%Y")

    def _remplir_tableau(self) -> None:
        assert self.table is not None
        recents = self.toutes_lignes[-self.NB_LIGNES_AFFICHEES:]
        # Ligne vide pre-remplie en haut
        nouvelle = {col: "" for col in self.COLS}
        nouvelle["Date"] = self._prochaine_date()

        lignes = [nouvelle] + list(reversed(recents))  # plus recent en haut
        # Colonnes qui servent : remplies au moins une fois dans le tableau.
        # Une case vide d'un jour deja enregistre n'est « à saisir » que dans
        # ces colonnes. Sans heures creuses, par exemple, ces deux colonnes
        # sont vides partout et ne doivent pas toutes dire « à saisir ».
        colonnes_servies = {
            col for col in self.COLS[1:]
            if any(str(ligne.get(col, "")).strip() for ligne in recents)
        }
        self.table.setRowCount(len(lignes))
        for r, row_data in enumerate(lignes):
            for c, col in enumerate(self.COLS):
                texte = row_data.get(col, "")
                item = self._case(texte, c, nouvelle=(r == 0))
                if (r > 0 and col in colonnes_servies
                        and not str(texte).strip()):
                    item.setData(ROLE_A_SAISIR, True)
                    item.setToolTip("Valeur manquante pour ce jour : "
                                    "saisissez-la ou importez-la.")
                self.table.setItem(r, c, item)
            if self._soleil:
                self.table.setItem(r, len(self.COLS),
                                   self._case_soleil(row_data.get("Date", "")))
        self.table.setCurrentCell(0, 1)  # focus sur Prod_Jour de la nouvelle ligne

    ENTETE_SOLEIL = "Temps"

    def _lire_soleil(self) -> dict:
        """{« AAAA-MM-JJ » : (« ☀️ Beau soleil, 9 h », kWh/m2)} d'apres
        Ensoleillement.csv ; vide s'il n'existe pas."""
        try:
            valeurs = ens.lire_fichier(
                ens.chemin_fichier(self.data.releves_path))
        except (OSError, UnicodeDecodeError, ValueError):
            return {}
        if not valeurs:
            return {}
        codes = ens.codes_temps(valeurs)
        return {jour: (ens.texte_temps(codes.get(jour), heures), i)
                for jour, (i, heures) in valeurs.items()}

    def _case_soleil(self, date_texte: str) -> QTableWidgetItem:
        """Le temps d'un jour, grise et non modifiable."""
        try:
            jour = datetime.strptime(str(date_texte).strip(), "%d/%m/%Y")
            texte, irr = self._soleil.get(jour.strftime("%Y-%m-%d"),
                                          ("", None))
        except ValueError:
            texte, irr = "", None
        item = QTableWidgetItem("" if texte == "—" else texte)
        item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        item.setFlags(item.flags() & ~Qt.ItemIsEditable)
        item.setForeground(QColor(self.theme["text_muted"]))
        conseil = ("Récupéré chez Open-Meteo (bouton « Récupérer "
                   "l'ensoleillement ») : ne se saisit pas.")
        if irr is not None:
            conseil = (f"Soleil reçu : {irr:.1f}".replace(".", ",")
                       + "\xa0kWh/m². " + conseil)
        item.setToolTip(conseil + "\n" + ens.ATTRIBUTION)
        return item

    def _case(self, texte: str, colonne: int,
              nouvelle: bool = False) -> QTableWidgetItem:
        """Fabrique une case du tableau, mise en forme pour la lecture.

        Les nombres sont cales a droite, comme dans un tableur : les
        valeurs d'un jour a l'autre se comparent d'un coup d'oeil. La ligne
        neuve (a saisir) garde son fond jaune et sa date passe en gras.
        """
        item = QTableWidgetItem(texte)
        if colonne == 0:
            item.setTextAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        else:
            item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if colonne == 0 and not nouvelle:
            # Jour deja enregistre : sa date ne se modifie plus. La changer
            # creait une copie du jour a la nouvelle date, l'original restant
            # dans le fichier ; l'effacer perdait la date. Les valeurs de la
            # ligne, elles, restent modifiables.
            item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            item.setToolTip("La date d'un jour enregistré ne se modifie "
                            "pas. Pour retirer ce jour, videz ses valeurs "
                            "puis enregistrez.")
        if nouvelle:
            item.setBackground(self._couleur_nouvelle_ligne())
            item.setToolTip("Nouvelle journée : saisissez ses relevés "
                            "puis cliquez sur Enregistrer.")
            if colonne == 0:
                police = QFont(item.font())
                police.setBold(True)
                item.setFont(police)
                item.setData(ROLE_DATE_VALIDE, texte)
            else:
                # Case a remplir : dessinee en case de formulaire.
                item.setData(ROLE_A_SAISIR, True)
        return item

    def _surveiller_date(self, item: QTableWidgetItem) -> None:
        """Une date de ligne neuve effacee ou illisible : l'ancienne revient.

        Avant (27/10/2026), une date effacee par megarde ne revenait plus :
        il fallait la retaper de memoire, ou cliquer sur Recharger et perdre
        toute la saisie. La date future, elle, reste refusee a
        l'enregistrement, avec son propre message.
        """
        if item.column() != 0:
            return
        ancienne = item.data(ROLE_DATE_VALIDE)
        if ancienne is None:
            return  # pas une ligne neuve (date verrouillee)
        texte = item.text().strip()
        lue = dl.lit_date_saisie(texte)
        # Les changements faits ici ne doivent pas relancer ce controle.
        self.table.blockSignals(True)
        try:
            if lue is None:
                item.setText(ancienne)
            else:
                item.setText(lue)
                item.setData(ROLE_DATE_VALIDE, lue)
        finally:
            self.table.blockSignals(False)
        if lue is None:
            cause = "effacée" if not texte else f"illisible (« {texte} »)"
            self._set_status(
                f"Date {cause} : {ancienne} remise. Écrivez-la sous la "
                "forme JJ/MM/AAAA, par exemple 30/07/2026.", ok=False)
        # blockSignals a aussi empeche le tableau de se redessiner.
        self.table.viewport().update()

    def _couleur_nouvelle_ligne(self):
        # Le jaune d'information de la charte, celui des remarques sans
        # urgence (choix de l'auteur du 08/10/2026 ; c'etait un ambre hors
        # palette). La phrase d'en-tete dit ce qu'est cette ligne.
        return QColor(self.theme["jaune_bg"])

    def _ajouter_ligne_vide(self) -> None:
        assert self.table is not None
        prochaine = self._prochaine_date_apres_table()
        # Le tableau va deja jusqu'a aujourd'hui : un jour de plus serait
        # dans le futur, et ce qu'on y taperait serait refuse a
        # l'enregistrement (audit du 13/10/2026). On montre la ligne du
        # haut au lieu d'en ajouter une.
        if pd.to_datetime(prochaine, dayfirst=True).date() > datetime.now().date():
            self.table.setCurrentCell(0, 1)
            self._set_status(
                "Aucune ligne ajoutée : le tableau va déjà jusqu'à "
                "aujourd'hui. Tapez vos valeurs dans la ligne du haut.")
            return
        self.table.insertRow(0)
        valeurs = [prochaine, "", "", "", "", ""]
        for c, val in enumerate(valeurs):
            self.table.setItem(0, c, self._case(val, c, nouvelle=True))
        if self._soleil:
            self.table.setItem(0, len(self.COLS), self._case_soleil(prochaine))
        self.table.setCurrentCell(0, 1)

    def _prochaine_date_apres_table(self) -> str:
        """Cherche la date la plus haute dans le tableau et renvoie j+1."""
        assert self.table is not None
        dates = []
        for r in range(self.table.rowCount()):
            cell = self.table.item(r, 0)
            if cell and cell.text().strip():
                try:
                    dates.append(pd.to_datetime(cell.text(), dayfirst=True))
                except (ValueError, TypeError):
                    # Cellule en cours d'edition par l'utilisateur, on ignore.
                    pass
        if dates:
            return (max(dates) + pd.Timedelta(days=1)).strftime("%d/%m/%Y")
        return pd.Timestamp.today().strftime("%d/%m/%Y")

    def _recharger(self) -> None:
        # Relire le fichier efface ce qui est tape et pas encore enregistre :
        # on le demande d'abord, comme pour un import (audit du 08/10/2026 ;
        # avant, seule la barre d'etat le disait apres coup).
        if self._saisies_non_enregistrees():
            if not confirmer(
                    self, "Recharger le fichier",
                    "Des valeurs tapées dans le tableau ne sont pas encore "
                    "enregistrées. Recharger le fichier va les effacer.\n\n"
                    "Pour les garder, cliquez sur Annuler, puis sur "
                    "Enregistrer.",
                    "Recharger sans enregistrer", avertissement=True):
                self._set_status("Rechargement annulé : vos saisies sont "
                                 "toujours là.", ok=True)
                return
        self._cache_mtime = None  # force la relecture disque dans populate
        self.refresh(self.data.current_period)
        self._set_status("Données rechargées depuis le disque.", ok=True)

    def _importer_enedis(self) -> None:
        """Importe un releve du reseau dans le CSV. Quatre fichiers passent :
        le classeur Excel Enedis (feuilles conso + production importees d'un
        coup), son export d'index quotidiens (les index du compteur, avec le
        detail heures creuses / pleines, convertis en consommations), le CSV
        "suivi de consommation" telecharge chez Octopus (conso + meme detail)
        ou un export CSV d'une seule grandeur.

        Le "suivi_conso" ne vient pas d'Enedis malgre son nom de fichier :
        c'est l'espace client Octopus qui le fournit, avec les euros.
        Enedis ne connait pas les prix."""
        self._importer_fichier(
            # Titre des boites : « Import du relevé réseau » (choix D1 du
            # controle des textes, 04-11-2026 ; le bouton garde son nom).
            source="du relevé réseau",
            libelle_dialogue="Importer un relevé de consommation ou d'injection",
            filtre="Relevés réseau (*.xlsx *.csv);;Tous les fichiers (*)",
            parser=dl.parse_enedis_fichier,
            # Une valeur deja enregistree qui changerait beaucoup est
            # montree avant d'etre remplacee (28-11-2026).
            signaler_gros_ecarts=True,
        )

    def _importer_enphase(self) -> None:
        """Importe le rapport Enphase "Energie mensuelle" (Enlighten >
        Menu > Systeme > Rapports, recu par email) : la production des
        pas de 15 minutes est totalisee par jour.

        La journee en cours est ignoree : le rapport s'arrete a l'heure de
        sa generation, elle serait donc sous-evaluee.

        Le classeur Excel du portail d'un onduleur ("rapport de centrale")
        passe par le meme bouton, et apporte en plus l'injection et la
        consommation reseau. Celles-la ne remplissent que les cases vides :
        la ou le gestionnaire de reseau a releve quelque chose, c'est lui
        qui fait foi (18/09/2026, un utilisateur sans donnees Enedis avant
        sa mise en service)."""
        self._importer_fichier(
            source="de la production",
            libelle_dialogue="Importer un relevé de production",
            filtre="Relevés de production (*.csv *.zip *.txt *.xlsx);;"
                   "Tous les fichiers (*)",
            parser=dl.parse_enphase_fichier,
            ignorer_jour_en_cours=True,
            colonnes_a_completer=("Inj_Jour", "Conso_réseau_Jour"),
        )

    def _recuperer_ensoleillement(self) -> None:
        """Complete Ensoleillement.csv depuis Open-Meteo (ensoleillement.py).

        Un fichier a part : les releves ne sont pas touches, les saisies en
        cours non plus."""
        titre = "Ensoleillement"
        position = self.data.position
        if position is None:
            QMessageBox.information(
                self, titre,
                "Indiquez d'abord la commune de l'installation dans « Mes "
                "réglages » (carte « Mon installation », bouton "
                "« Rechercher »). Sa position sert à récupérer "
                "l'ensoleillement.")
            return
        # Depuis la mise en service ; a defaut, depuis le premier releve.
        try:
            debut = reglages.date_de_config(
                (self.data.cfg.get("installation") or {})
                .get("date_mise_en_service"))
        except (TypeError, ValueError):
            debut = None
        if debut is None and not self.data.df.empty:
            debut = self.data.df.index.min().date()
        if debut is None:
            self._set_status("Aucun relevé : rien à compléter.", ok=False)
            return
        QGuiApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            ajoutes, modifies = ens.mettre_a_jour(
                self.data.releves_path, position[0], position[1], debut)
        except (ens.EnsoleillementIndisponible, OSError) as exc:
            QGuiApplication.restoreOverrideCursor()
            QMessageBox.warning(
                self, titre,
                f"Ensoleillement non récupéré.\n\n{erreur_en_clair(exc)}")
            self._set_status("Ensoleillement non récupéré.", ok=False)
            return
        QGuiApplication.restoreOverrideCursor()
        if not (ajoutes or modifies):
            self._set_status("Ensoleillement déjà à jour.", ok=True)
            return
        # La relecture qui suit redessine ce tableau depuis le fichier : les
        # valeurs tapees et pas encore enregistrees disparaissaient sans un
        # mot (signale le 30-11-2026). On les met de cote, puis on les remet.
        copie = (self._copier_tableau()
                 if self._saisies_non_enregistrees() else None)
        if callable(self.reload_callback):
            self.reload_callback()
        if copie is not None:
            self._remettre_tableau(copie)
        self._set_status(
            f"Ensoleillement : {pluriel(ajoutes, 'jour ajouté', 'jours ajoutés')}"
            + (f", {modifies} {accorde(modifies, 'mis à jour')}"
               if modifies else "") + ".", ok=True)

    def _copier_tableau(self) -> list[list[QTableWidgetItem]]:
        """Copie des cases saisissables (Date + valeurs), ligne par ligne,
        avec leur mise en forme (ligne neuve, case « à saisir »...)."""
        assert self.table is not None
        copie = []
        for r in range(self.table.rowCount()):
            ligne = []
            for c in range(len(self.COLS)):
                item = self.table.item(r, c)
                ligne.append(item.clone() if item is not None
                             else QTableWidgetItem(""))
            copie.append(ligne)
        return copie

    def _remettre_tableau(self, copie: list[list[QTableWidgetItem]]) -> None:
        """Remet dans le tableau redessine les cases copiees avant la
        relecture. La colonne du temps, elle, est refaite avec
        l'ensoleillement qui vient d'arriver."""
        if self.table is None:
            return
        # Remettre des cases n'est pas une saisie : pas de controle de date.
        self.table.blockSignals(True)
        try:
            self.table.setRowCount(len(copie))
            for r, ligne in enumerate(copie):
                for c, item in enumerate(ligne):
                    self.table.setItem(r, c, item)
                if self._soleil:
                    self.table.setItem(r, len(self.COLS),
                                       self._case_soleil(ligne[0].text()))
        finally:
            self.table.blockSignals(False)
        # blockSignals a aussi empeche le tableau de se redessiner.
        self.table.viewport().update()
        self.table.setCurrentCell(0, 1)

    # Libelle affiche dans le recapitulatif pour chaque colonne importee.
    LIBELLES_IMPORT = {
        "Prod_Jour": "Production",
        "Inj_Jour": "Injection",
        "Conso_réseau_Jour": "Achat au réseau",
        "Conso_HC": "Heures creuses",
        "Conso_HP": "Heures pleines",
    }

    def _importer_fichier(self, source: str, libelle_dialogue: str,
                          filtre: str, parser,
                          ignorer_jour_en_cours: bool = False,
                          colonnes_a_completer: tuple[str, ...] = (),
                          signaler_gros_ecarts: bool = False) -> None:
        """Rouage commun aux imports Enedis et Enphase.

        Fusion par date, donc jamais de doublon : les jours nouveaux sont
        ajoutes, les dates deja presentes voient la valeur de la colonne
        importee remplacee (les autres colonnes ne bougent pas).

        `colonnes_a_completer` fait exception a ce remplacement : pour ces
        colonnes, seules les cases vides sont remplies. Le rapport d'un
        onduleur s'en sert pour apporter l'injection et la consommation des
        journees d'avant mise en service, sans jamais toucher a un releve
        du gestionnaire de reseau -- qui, lui, fait foi.

        `signaler_gros_ecarts` : les jours deja enregistres dont une valeur
        changerait de plus de 0,05 kWh sont listes, et l'utilisateur choisit
        de les garder ou de les remplacer (28-11-2026 : le releve quotidien
        d'un fournisseur, reimporte, remettait ses erreurs par-dessus des
        valeurs verifiees sur les index du compteur)."""
        titre = f"Import {source}"
        path = self.data.releves_path
        if not path:
            self._set_status("Pas de chemin CSV configuré.", ok=False)
            return

        # L'import relit le fichier, l'ecrit, puis redessine ce tableau : ce
        # qui est tape mais pas enregistre disparaissait sans un mot.
        if self._saisies_non_enregistrees():
            if not confirmer(
                    self, titre,
                    "Des valeurs tapées dans le tableau ne sont pas encore "
                    "enregistrées. L'import va les effacer.\n\n"
                    "Pour les garder, cliquez sur Annuler, puis sur "
                    "Enregistrer, et relancez l'import.",
                    "Importer quand même", avertissement=True):
                self._set_status("Import annulé : enregistrez d'abord vos "
                                 "saisies.", ok=False)
                return

        fichier, _ = QFileDialog.getOpenFileName(
            self, libelle_dialogue, "", filtre)
        if not fichier:
            return

        # Remarques de lecture : le parseur y dépose ce que l'utilisateur
        # doit savoir du fichier -- le dernier jour d'un relevé d'index, par
        # exemple, qui attend l'index du lendemain.
        remarques: list[str] = []
        try:
            try:
                imports = parser(fichier, notes=remarques)
            except TypeError:
                imports = parser(fichier)   # parseur sans remarques
        except Exception as exc:  # frontiere : l'utilisateur doit le savoir
            # Pas seulement OSError / ValueError : un .xlsx abime ou un .xls
            # renomme levent d'autres erreurs (BadZipFile...), qui faisaient
            # echouer l'import sans le moindre message.
            QMessageBox.warning(self, titre, texte_import_impossible(exc))
            return

        # Fusionne chaque grandeur (production, conso, injection) dans les
        # memes lignes.
        lignes = dl.read_releves_raw(path)
        # Version « Garder mes valeurs » : le meme import, sans les jours
        # deja enregistres qui changeraient beaucoup (signaler_gros_ecarts).
        lignes_garde = lignes
        gros: list[tuple[str, str, str, str]] = []  # jour, colonne, avant, apres
        garde_nouveaux = garde_remplaces = 0
        recap = []
        alertes = []
        total_nouveaux = total_remplaces = 0
        jour_ignore = None
        for colonne, valeurs in imports.items():
            if ignorer_jour_en_cours:
                jour_ignore = dl.retirer_jour_en_cours(valeurs) or jour_ignore
            # Ce que la saisie a la main refuse ne s'ecrit pas non plus par
            # un import : negatifs et dates futures (audit du 13/10/2026).
            valeurs, impossibles = dl.ecarter_impossibles(valeurs)
            if impossibles:
                libelle = self.LIBELLES_IMPORT.get(colonne, colonne)
                n = len(impossibles)
                recap.append(
                    f"  - {libelle} : {pluriel(n, 'journée')} "
                    f"{accorde(n, 'écartée')}, valeur impossible :\n"
                    + "\n".join(f"      {phrase}" for phrase in impossibles[:3])
                    + ("\n      …" if n > 3 else ""))
            respectees = 0
            if colonne in colonnes_a_completer:
                valeurs, respectees = dl.garder_si_case_vide(
                    lignes, colonne, valeurs)
            if not valeurs:
                if respectees:
                    libelle = self.LIBELLES_IMPORT.get(colonne, colonne)
                    recap.append(
                        f"  - {libelle} : rien à compléter, "
                        + ("la journée est déjà relevée" if respectees == 1
                           else f"les {respectees} journées sont déjà "
                                "relevées")
                        + " par votre gestionnaire de réseau")
                continue
            # Garde-fou : une grandeur rangee dans la mauvaise colonne se
            # trahit par une injection superieure a la production.
            alerte = dl.controle_apres_import(lignes, colonne, valeurs)
            if alerte:
                alertes.append(alerte)
            # Valeurs au-dela du plafond de la saisie a la main : une unite
            # mal lue les multiplie par mille. Alerte, et « Non » par defaut.
            alerte = dl.controle_vraisemblance(
                colonne, valeurs, self.LIBELLES_IMPORT.get(colonne, colonne),
                getattr(self.data, "puissance_kwc", None))
            if alerte:
                alertes.append(alerte)
            # Une annee mal tapee (2006 pour 2026) : une date a plus d'un an
            # de tous les autres releves (audit du 11/11/2026, N11).
            alerte = dl.controle_dates_isolees(lignes, valeurs)
            if alerte and alerte not in alertes:
                alertes.append(alerte)
            if signaler_gros_ecarts:
                # Compare a ce qui est enregistre : chaque colonne n'est
                # fusionnee qu'une fois, `lignes` en a encore la valeur
                # d'origine.
                ecarts = dl.gros_ecarts(lignes, colonne, valeurs)
                gros += [(j, colonne, a, n) for j, a, n in ecarts]
                a_garder = {j for j, _a, _n in ecarts}
                lignes_garde, g_n, g_r, _g_i = dl.merge_import(
                    lignes_garde, colonne,
                    {j: v for j, v in valeurs.items() if j not in a_garder})
                garde_nouveaux += g_n
                garde_remplaces += g_r
            lignes, nb_n, nb_r, nb_i = dl.merge_import(lignes, colonne, valeurs)
            libelle = self.LIBELLES_IMPORT.get(colonne, colonne)
            nb_lus = len(valeurs)
            detail = (f"  - {libelle} : {pluriel(nb_lus, 'jour')} "
                      f"{accorde(nb_lus, 'lu')}, "
                      f"{pluriel(nb_n, 'nouveau', 'nouveaux')}, "
                      f"{nb_r} {accorde(nb_r, 'remplacé')}, "
                      f"{nb_i} {accorde(nb_i, 'identique')}")
            # Les kWh lus, a comparer a sa facture (audit du 11/11/2026, N19).
            resume = resume_import(valeurs)
            if resume:
                detail += f"\n      ({resume})"
            if respectees:
                r = respectees
                detail += (f"\n      ({pluriel(r, 'journée')} "
                           f"{accorde(r, 'laissée')} "
                           f"{accorde(r, 'telle quelle', 'telles quelles')} : "
                           f"{accorde(r, 'déjà relevée', 'déjà relevées')} "
                           "par votre gestionnaire de réseau)")
            recap.append(detail)
            total_nouveaux += nb_n
            total_remplaces += nb_r

        if jour_ignore:
            recap.append(
                f"\n  (journée en cours du {jour_ignore} ignorée : incomplète)")
        if not recap:
            message = "Ce fichier ne contient aucun jour à importer."
            if remarques:
                message += "\n\n" + "\n\n".join(remarques)
            QMessageBox.warning(self, titre, message)
            return

        # Une anomalie physique passe devant le recapitulatif, et le bouton
        # par defaut devient Non : mieux vaut renoncer que corrompre le CSV.
        # Une phrase avant le detail : un utilisateur a lu « 0 nouveau(x) »
        # dans le detail et cru que son import ne faisait rien, alors qu'il
        # corrigeait plus de mille valeurs (18/09/2026).
        jours_lus = max((len(v) for v in imports.values()), default=0)
        if gros:
            # Deux choix, deux resumes : « 3 valeurs vont être corrigées »
            # seul ne decrivait que le remplacement.
            garde = (phrase_import(garde_nouveaux, garde_remplaces, jours_lus)
                     if garde_nouveaux or garde_remplaces
                     else "rien ne change.")
            resume_choix = (
                f"Si vous gardez vos valeurs : {garde}\n"
                "Si vous remplacez aussi ces jours : "
                + phrase_import(total_nouveaux, total_remplaces, jours_lus))
        else:
            resume_choix = phrase_import(total_nouveaux, total_remplaces,
                                         jours_lus)
        message = (resume_choix
                   + "\n\nContenu du fichier :\n\n" + "\n".join(recap))
        if remarques:
            message += "\n\n" + "\n\n".join(remarques)
        # Les valeurs deja enregistrees qui changeraient beaucoup : en tete,
        # sous une eventuelle anomalie physique.
        if gros:
            message = self._texte_gros_ecarts(gros) + "\n\n" + message
        if alertes:
            message = "\n\n".join(alertes) + "\n\n" + ("-" * 40) + "\n\n" + message
        message += ("\n\nUne sauvegarde de l'ancienne version est conservée.")
        if gros:
            # Des valeurs deja enregistrees changeraient beaucoup : on les
            # montre, et l'utilisateur tranche. D'office : « Garder » pour un
            # releve en texte (celui d'un fournisseur), « Remplacer » pour un
            # classeur Enedis, qui donne les valeurs du compteur. Une anomalie
            # physique (alertes) laisse « Annuler » d'office, comme avant.
            classeur = fichier.lower().endswith((".xlsx", ".xlsm"))
            choix = choisir(
                self, titre, message,
                ["Garder mes valeurs", "Remplacer aussi ces jours"],
                defaut=None if alertes else (1 if classeur else 0),
                avertissement=True)
            if choix is None:
                self._set_status("Import annulé.", ok=False)
                return
            if choix == 0:
                lignes = lignes_garde
                total_nouveaux, total_remplaces = garde_nouveaux, garde_remplaces
                if not (total_nouveaux or total_remplaces):
                    self._set_status("Import terminé : vos valeurs sont "
                                     "gardées, rien d'autre à changer.",
                                     ok=True)
                    return
        elif not confirmer(self, titre, message, "Appliquer l'import",
                           annuler_par_defaut=bool(alertes),
                           avertissement=bool(alertes)):
            self._set_status("Import annulé.", ok=False)
            return

        try:
            manques = dl.write_releves_raw(path, lignes)
        except (OSError, dl.ReductionRefusee) as exc:
            # Un import n'enleve jamais rien : s'il reduit le fichier, c'est
            # que la lecture du CSV etait incomplete. On ne l'ecrit pas.
            self._signaler_echec_ecriture(exc)
            return
        if callable(self.reload_callback):
            self.reload_callback()
        self._set_status(
            f"Import terminé : {pluriel(total_nouveaux, 'ajout')}, "
            f"{pluriel(total_remplaces, 'remplacement')}.", ok=True)
        self._signaler_copie_manquee(manques)

    # Nombre de jours changes montres en detail ; le reste est compte.
    GROS_ECARTS_MONTRES = 10

    def _texte_gros_ecarts(self, gros: list[tuple[str, str, str, str]]) -> str:
        """Le paragraphe qui liste les valeurs deja enregistrees qu'un import
        changerait de plus de 0,05 kWh : date, grandeur, valeur enregistree
        et valeur du fichier."""
        n = len(gros)
        seuil = f"{dl.SEUIL_GROS_ECART_KWH:.2f}".replace(".", ",")
        verbe = "changerait" if n == 1 else "changeraient"
        lignes = [f"{pluriel(n, 'valeur')} {accorde(n, 'déjà enregistrée')} "
                  f"{verbe} de plus de {seuil}\xa0kWh :"]
        # Par date, puis dans l'ordre des colonnes du recapitulatif.
        ordre = list(self.LIBELLES_IMPORT)
        tries = sorted(gros, key=lambda g: (
            dl._date_tri(g[0]),
            ordre.index(g[1]) if g[1] in ordre else len(ordre)))
        for jour, colonne, avant, apres in tries[:self.GROS_ECARTS_MONTRES]:
            libelle = self.LIBELLES_IMPORT.get(colonne, colonne)
            # En toutes lettres, sans flèche (regle du vocabulaire).
            lignes.append(f"  - {jour}, {libelle} : {avant}\xa0kWh "
                          f"enregistré, {apres}\xa0kWh dans le fichier")
        reste = n - self.GROS_ECARTS_MONTRES
        if reste > 0:
            lignes.append(f"  … et {pluriel(reste, 'autre')}")
        lignes.append(
            "\nLe relevé quotidien d'un fournisseur se trompe parfois d'un "
            "jour sur l'autre ; l'export d'index Enedis donne les valeurs "
            "du compteur.\n« Garder mes valeurs » applique seulement le "
            "reste du fichier : jours nouveaux, cases vides, petits écarts "
            "d'arrondi.")
        return "\n".join(lignes)

    def a_des_saisies_en_cours(self) -> bool:
        return self._saisies_non_enregistrees()

    def _valider_case_en_cours(self) -> None:
        """Pose dans le tableau ce qui est tape dans une case encore ouverte.

        Tant que le curseur est dans la case, le texte vit dans la petite
        zone de frappe, pas encore dans le tableau. Un clic sur la croix de
        la fenetre ne deplace pas le curseur : la fermeture ne voyait donc
        pas la valeur et la perdait sans un mot (essais a la main du
        09/12/2026, defaut D-1). La case reste ouverte : on recopie
        seulement son texte, comme le ferait la touche Tab."""
        if self.table.state() != QAbstractItemView.State.EditingState:
            return
        delegue = self.table.itemDelegateForIndex(self.table.currentIndex())
        for zone in self.table.viewport().findChildren(QLineEdit):
            if zone.isVisible():
                # Le tableau recoit ce signal et range le texte dans la case.
                delegue.commitData.emit(zone)

    def _saisies_non_enregistrees(self) -> bool:
        """Le tableau differe-t-il de ce qui a ete lu dans le fichier ?

        Une ligne compte si elle porte des valeurs qui ne sont pas celles du
        fichier, ou si une journee du fichier a ete videe. La ligne neuve
        laissee vide ne compte pas."""
        if self.table is None:
            return False
        self._valider_case_en_cours()
        lues = {r["Date"]: r for r in self.toutes_lignes}
        for r in range(self.table.rowCount()):
            row = {}
            for c, col in enumerate(self.COLS):
                cell = self.table.item(r, c)
                row[col] = cell.text().strip() if cell else ""
            avant = lues.get(row["Date"])
            if avant is None:
                # Journee inconnue du fichier : saisie si elle a des valeurs.
                if any(row[col] for col in self.COLS[1:]):
                    return True
            elif any(row[col] != (avant.get(col) or "").strip()
                     for col in self.COLS[1:]):
                return True
        return False

    def _set_status(self, msg: str, ok: bool = True) -> None:
        if self.status_label is None:
            return
        couleur = self.theme["credit"] if ok else self.theme["debit"]
        self.status_label.setStyleSheet(
            f"color: {couleur}; font-size: 12px; font-weight: 600;"
        )
        self.status_label.setText(msg)

    def _fichier_modifie_depuis_la_lecture(self) -> bool:
        """Le CSV a-t-il change sur le disque depuis que la vue l'a lu ?

        Rien n'empeche de corriger le CSV dans Excel pendant que l'appli est
        ouverte. Le tableau, lui, montre encore l'etat d'avant : enregistrer
        ecraserait la correction, en silence des deux cotes.
        """
        if self._cache_mtime is None:
            return False
        try:
            return os.path.getmtime(self.data.releves_path) != self._cache_mtime
        except OSError:
            # Fichier disparu ou illisible : ce n'est pas a ce controle-ci
            # de s'en plaindre, l'ecriture le signalera.
            return False

    def _signaler_echec_ecriture(self, exc: Exception) -> None:
        """Un enregistrement rate se voit : boite de dialogue, pas petit label.

        Le message partait dans le libelle discret a cote du bouton, ou il
        pouvait parfaitement passer inapercu -- alors que rien n'a ete
        enregistre et que l'utilisateur s'apprete a fermer l'application.
        """
        QMessageBox.critical(
            self, "Enregistrement impossible",
            "Les relevés n'ont PAS été enregistrés.\n\n"
            f"{erreur_en_clair(exc)}\n\n"
            "Le fichier est peut-être ouvert dans un autre programme "
            "(Excel), ou en cours de synchronisation. Fermez-le puis "
            "réessayez : vos saisies sont toujours dans le tableau.")
        self._set_status("Enregistrement impossible (voir le message).",
                         ok=False)

    def _signaler_copie_manquee(self, manques: list[str]) -> None:
        """Enregistré, mais sans filet : on le dit (audit du 04-11-2026,
        S01). Avant, l'échec d'une copie de secours ne laissait qu'une ligne
        dans la console et l'écran affichait « Enregistré » sans réserve."""
        if not manques:
            return
        QMessageBox.warning(
            self, "Copie de secours non faite",
            "Vos relevés sont bien enregistrés. Mais la copie de secours de "
            "la version précédente n'a pas pu être faite : "
            + " ; ".join(manques) + ".\n\n"
            "Si l'enregistrement que vous venez de faire était une erreur, "
            "il n'y a pas de retour arrière automatique cette fois-ci. Pour "
            "garder un filet, faites une sauvegarde externe (💾 Sauvegarde "
            "externe, dans le bandeau de gauche).")

    def _confirmer_suppression(self, pertes: str, videes: list[str]) -> bool:
        """Demande confirmation avant toute perte de donnees. Non par defaut.

        Deux situations tres differentes aboutissent ici, d'ou deux messages :
        l'effacement volontaire de journees (cas normal), et la reduction que
        personne n'a demandee (cas dangereux : le fichier a mal ete lu).
        """
        message = f"{pertes}.\n\n"
        if videes:
            apercu = ", ".join(videes[:5]) + (" …" if len(videes) > 5 else "")
            message += (
                f"{pluriel(len(videes), 'journée')} "
                f"{accorde(len(videes), 'vidée')} dans le tableau : "
                f"{apercu}\n\n")
        else:
            message += (
                "Or aucune journée n'a été vidée dans le tableau. Le fichier "
                "a donc probablement été lu incomplètement (synchronisation "
                "interrompue, fichier verrouillé) : enregistrer maintenant "
                "effacerait pour de bon ce qui n'a pas été lu.\n\n"
                "Dans le doute, cliquez sur Annuler, puis sur Recharger.\n\n")
        # Le fichier se nomme, pas « le .bak » (choix D3, 04-11-2026).
        nom = os.path.basename(self.data.releves_path or "Releves-pv.csv")
        message += f"L'ancienne version restera dans le fichier {nom}.bak."

        return confirmer(self, "Suppression de données", message,
                         "Enregistrer quand même", avertissement=True)

    # Au-dela de cet ecart avant le premier releve du fichier, une journee
    # neuve fait poser la question (une annee entiere, bissextile comprise).
    JOURS_AVANT_PREMIER_RELEVE = 366

    def _confirmer_dates_tres_anciennes(self, nouvelles: list[str],
                                        existantes: list[str]) -> bool:
        """Rend False si l'utilisateur renonce a enregistrer une journee
        neuve datee de plus d'un an avant son premier releve. Sans releve
        dans le fichier, ou sans journee de ce genre, ne demande rien."""
        def jour(texte: str):
            return datetime.strptime(texte, "%d/%m/%Y").date()

        try:
            premier = min(jour(d) for d in existantes if d)
            anciennes = sorted(
                (jour(d) for d in nouvelles
                 if (premier - jour(d)).days > self.JOURS_AVANT_PREMIER_RELEVE))
        except ValueError:
            # Fichier vide, ou une date du fichier illisible (signalee
            # ailleurs) : pas de repere, pas de question.
            return True
        if not anciennes:
            return True
        if len(anciennes) == 1:
            quoi = f"La journée du {anciennes[0]:%d/%m/%Y} est"
        else:
            quoi = (f"Les journées du {anciennes[0]:%d/%m/%Y} au "
                    f"{anciennes[-1]:%d/%m/%Y} sont")
        return confirmer(
            self, "Date très ancienne",
            f"{quoi} antérieure{'s' if len(anciennes) > 1 else ''} de plus "
            f"d'un an à votre premier relevé ({premier:%d/%m/%Y}).\n\n"
            "Est-ce bien la bonne année ? Tous les jours entre les deux "
            "compteraient comme des jours sans relevé, et les moyennes par "
            "jour en seraient faussées.\n\n"
            "Si l'année est mal tapée, cliquez sur Annuler et corrigez-la.",
            "Enregistrer cette date", avertissement=True)

    # Ecart toléré entre heures creuses + heures pleines et le total : les
    # arrondis des factures et des exports (3,96 + 6 pour 10).
    ECART_HC_HP_TOLERE_KWH = 0.1

    def _confirmer_valeurs_incoherentes(
            self, lignes: list[tuple[dict, dict]]) -> bool:
        """Demande avant d'enregistrer une journee qui se contredit.

        Injection superieure a la production : impossible, on n'injecte que
        le surplus ; enregistree, l'autoconsommation tombait a 0 et tout
        etait compte vendu. Heures creuses + heures pleines differentes du
        total : l'un des trois est faux. L'import prevenait deja pour
        l'injection, la saisie a la main non (audit du 11-11-2026, N12).
        Une question, pas un refus : la journee reste enregistrable.

        `lignes` : (ligne du tableau, meme journee dans le fichier, ou {}
        si elle est neuve). Un controle ne porte que si l'une des valeurs
        qu'il compare a ete tapee ou modifiee : changer la production d'un
        jour ne fait pas questionner ses heures creuses, venues d'un import.
        Rend True s'il n'y a rien a demander ou si l'on confirme."""
        def nombre(texte: str) -> float | None:
            try:
                return float(texte.replace(",", ".")) if texte else None
            except ValueError:
                return None

        def touche(row: dict, avant: dict, *cols: str) -> bool:
            return any(row.get(c, "") != (avant.get(c) or "").strip()
                       for c in cols)

        problemes: list[str] = []
        # Journees a moitie remplies (une seule des deux cases HC / HP) :
        # un autre message, car rien ne se contredit, il manque une case.
        incompletes: list[str] = []
        for row, avant in lignes:
            prod, inj = nombre(row.get("Prod_Jour", "")), nombre(
                row.get("Inj_Jour", ""))
            if (prod is not None and inj is not None and inj > prod
                    and touche(row, avant, "Prod_Jour", "Inj_Jour")):
                problemes.append(
                    f"  - {row['Date']} : injection {row['Inj_Jour']} kWh, "
                    f"plus que la production ({row['Prod_Jour']} kWh)")
            total = nombre(row.get("Conso_réseau_Jour", ""))
            hc, hp = nombre(row.get("Conso_HC", "")), nombre(
                row.get("Conso_HP", ""))
            if (None not in (total, hc, hp)
                    and abs(hc + hp - total) > self.ECART_HC_HP_TOLERE_KWH
                    and touche(row, avant, "Conso_réseau_Jour", "Conso_HC",
                               "Conso_HP")):
                problemes.append(
                    f"  - {row['Date']} : heures creuses {row['Conso_HC']} + "
                    f"heures pleines {row['Conso_HP']}, mais "
                    f"{row['Conso_réseau_Jour']} kWh achetés au total")
            # Une seule des deux cases remplie : l'autre manque, le jour n'a
            # pas son detail complet (decision du 18/11/2026).
            hc_texte = (row.get("Conso_HC") or "").strip()
            hp_texte = (row.get("Conso_HP") or "").strip()
            if (bool(hc_texte) != bool(hp_texte)
                    and touche(row, avant, "Conso_HC", "Conso_HP")):
                remplie, vide = (("creuses", "pleines") if hc_texte
                                 else ("pleines", "creuses"))
                incompletes.append(
                    f"  - {row['Date']} : seules les heures {remplie} "
                    f"({hc_texte or hp_texte}) sont remplies, pas les heures "
                    f"{vide}")
        if not problemes and not incompletes:
            return True
        parties = []
        if problemes:
            parties.append(
                "Ces valeurs se contredisent :\n\n"
                + "\n".join(problemes[:5])
                + "\n\nL'injection ne peut pas dépasser la production (on "
                "n'injecte que le surplus), et heures creuses + heures "
                "pleines font le total acheté. Enregistrées telles quelles, "
                "elles fausseraient l'autoconsommation et les montants.\n\n"
                "Si c'est une faute de frappe, cliquez sur Annuler et "
                "corrigez-la.")
        if incompletes:
            parties.append(
                ("Il manque une case :\n\n" if not problemes
                 else "Il manque aussi une case :\n\n")
                + "\n".join(incompletes[:5])
                + "\n\nLes heures creuses et les heures pleines vont "
                "ensemble : avec une seule des deux, le détail de la journée "
                "est incomplet.\n\n"
                "Si l'autre case est simplement oubliée, cliquez sur "
                "Annuler et remplissez-la ; sinon enregistrez quand même.")
        return confirmer(
            self, "Valeurs à vérifier", "\n\n".join(parties),
            "Enregistrer quand même", avertissement=True)

    def _enregistrer(self) -> bool:
        """Ecrit le tableau dans le fichier. Rend True si c'est fait."""
        assert self.table is not None
        path = self.data.releves_path
        if not path:
            self._set_status("Pas de chemin CSV configuré.", ok=False)
            return False

        if self._fichier_modifie_depuis_la_lecture():
            QMessageBox.warning(
                self, "Le fichier a changé",
                "Le fichier de relevés a été modifié sur le disque depuis "
                "que cette vue l'a lu (Excel ? une synchronisation ?).\n\n"
                "Enregistrer maintenant écraserait cette modification sans "
                "la voir.\n\n"
                "Cliquez sur Recharger pour repartir de la version du "
                "disque. Notez d'abord vos saisies en cours : le rechargement "
                "les remplacera.")
            self._set_status(
                "Fichier modifié sur le disque : cliquez sur Recharger.",
                ok=False)
            return False

        # Collecte des lignes du tableau (validees)
        lignes_avant = {r["Date"]: r for r in self.toutes_lignes}
        lignes_table: dict[str, dict[str, str]] = {}
        videes: list[str] = []
        erreurs: list[str] = []
        doublons: list[str] = []
        for r in range(self.table.rowCount()):
            row = {}
            for c, col in enumerate(self.COLS):
                cell = self.table.item(r, c)
                row[col] = cell.text().strip() if cell else ""

            if not row["Date"]:
                # Ligne vide -> ignoree silencieusement
                if any(row[c] for c in self.COLS):
                    erreurs.append(f"Ligne {r + 1} : date manquante.")
                continue

            a_des_valeurs = any(row[col] for col in self.COLS[1:])

            # Validation de la date d'abord : il faut sa forme normalisee pour
            # savoir si ce jour existe deja dans le fichier.
            try:
                row["Date"] = dl.normalise_date_saisie(row["Date"])
            except ValueError as exc:
                # Une ligne sans aucune valeur n'a rien a enregistrer : on ne
                # se plaint pas de sa date. La ligne neuve est pre-remplie au
                # lendemain du dernier releve, donc souvent dans le futur --
                # refuser ici bloquerait tout l'enregistrement pour une ligne
                # qu'on allait de toute facon ignorer.
                if not a_des_valeurs:
                    continue
                erreurs.append(f"Ligne {r + 1} : {erreur_en_clair(exc)}.")
                continue

            if not a_des_valeurs:
                # Aucune valeur sur la ligne. Deux cas bien differents :
                avait_des_valeurs = any(
                    lignes_avant.get(row["Date"], {}).get(col, "")
                    for col in self.COLS[1:]
                )
                if avait_des_valeurs:
                    # Jour existant que l'on vient de vider : c'est un
                    # effacement volontaire (avant, il etait ignore et les
                    # anciennes valeurs revenaient au rafraichissement).
                    # La ligne sera retiree du fichier, pas laissee vide :
                    # une ligne sans valeurs ferait un jour fantome a 0 kWh
                    # de production dans toutes les statistiques.
                    videes.append(row["Date"])
                # sinon : ligne neuve pre-remplie, laissee telle quelle -> rien
                continue

            # Journee que l'utilisateur n'a pas touchee : elle vient du fichier
            # (souvent d'un import, qui n'est pas borne) et on la garde telle
            # quelle. La revalider refusait TOUT l'enregistrement des qu'une
            # ancienne journee depassait le plafond -- un foyer qui soutire
            # plus de 150 kWh, une installation plus grande que celle
            # declaree. Le plafond ne s'applique qu'a ce qui est tape.
            avant = lignes_avant.get(row["Date"])
            if avant is not None and all(
                    row[col] == (avant.get(col) or "").strip()
                    for col in self.COLS[1:]):
                if row["Date"] in lignes_table:
                    doublons.append(row["Date"])
                else:
                    lignes_table[row["Date"]] = dict(avant)
                continue

            # Validation numerique (vide autorise)
            ok_row = True
            for col in self.COLS[1:]:
                try:
                    row[col] = dl.normalise_nombre_saisie(
                        row[col], self.LIBELLES_IMPORT.get(col, col),
                        dl.plafond_colonne(col, self.data.puissance_kwc))
                except ValueError as exc:
                    erreurs.append(f"Ligne {r + 1} : {erreur_en_clair(exc)}.")
                    ok_row = False
                    break
            if not ok_row:
                continue

            # Deux lignes de meme date : la seconde ecrasait la premiere sans
            # rien dire. Comme la ligne neuve est en position 0 et les lignes
            # existantes en dessous, c'est l'ANCIENNE valeur qui l'emportait,
            # et le message annoncait quand meme un enregistrement reussi.
            if row["Date"] in lignes_table:
                doublons.append(row["Date"])
                continue

            lignes_table[row["Date"]] = row

        if doublons:
            # dict.fromkeys : dedoublonne en gardant l'ordre d'apparition.
            uniques = list(dict.fromkeys(doublons))
            dates = ", ".join(uniques)
            erreurs.append(
                f"{accorde(len(uniques), 'date')} en double dans le "
                f"tableau : {dates} "
                "(une seule ligne par journée)")

        if erreurs:
            self._set_status(" ".join(erreurs[:2]), ok=False)
            return False

        # Une journee neuve bien plus ancienne que tout le fichier : presque
        # toujours une annee mal tapee (2006 pour 2026). Les jours entre les
        # deux compteraient comme des jours sans releve et fausseraient les
        # moyennes, sans un mot (audit du 11-11-2026). On demande.
        if not self._confirmer_dates_tres_anciennes(
                [d for d in lignes_table if d not in lignes_avant],
                list(lignes_avant)):
            self._set_status(
                "Enregistrement annulé : corrigez l'année, puis "
                "enregistrez.", ok=False)
            return False

        # Une journee tapee ou modifiee dont les valeurs se contredisent
        # (audit du 11-11-2026, N12) : on demande. Les journees non touchees
        # restent telles quelles, sans controle.
        if not self._confirmer_valeurs_incoherentes(
                [(row, lignes_avant.get(d) or {})
                 for d, row in lignes_table.items()
                 if row != lignes_avant.get(d)]):
            self._set_status(
                "Enregistrement annulé : corrigez les valeurs, puis "
                "enregistrez.", ok=False)
            return False

        # Merge : on part de toutes les lignes existantes du CSV, et on
        # remplace / ajoute celles editees dans le tableau.
        toutes = {row["Date"]: dict(row) for row in self.toutes_lignes}
        toutes.update(lignes_table)
        # Journees videes : la ligne disparait. (Sauf si la meme date a aussi
        # ete saisie ailleurs dans le tableau : la version remplie l'emporte.)
        for jour in videes:
            if jour not in lignes_table:
                toutes.pop(jour, None)
        lignes_finales = list(toutes.values())

        # Perdre des donnees ne se fait pas par megarde. Le controle porte sur
        # le FICHIER TEL QU'IL EST SUR LE DISQUE, et non sur ce que la vue
        # croit avoir lu : une lecture partielle se voit donc ici, alors que
        # l'ancien dialogue ne comptait que les lignes videes a la main.
        autoriser_reduction = False
        pertes = dl.pertes_a_l_ecriture(path, lignes_finales)
        if pertes:
            if not self._confirmer_suppression(pertes, videes):
                self._set_status("Enregistrement annulé.", ok=False)
                return False
            autoriser_reduction = True

        try:
            manques = dl.write_releves_raw(path, lignes_finales,
                                           autoriser_reduction)
        except (OSError, dl.ReductionRefusee) as exc:
            self._signaler_echec_ecriture(exc)
            return False

        # Le fichier vient d'etre reecrit : le cache en memoire est perime, il
        # ne contient pas ce qu'on vient d'ecrire. On l'invalide pour que le
        # rechargement qui suit relise vraiment le disque.
        #
        # Y mettre la nouvelle date de modification, comme on serait tente de
        # le faire pour calmer le controle de concurrence, produit exactement
        # l'inverse : populate ne voit plus aucun changement, reaffiche l'etat
        # d'avant -- la ligne du jour revient vide alors qu'elle est bien
        # enregistree -- et l'enregistrement SUIVANT repart de ce cache
        # perime, effacant la journee qu'on vient d'ajouter.
        # None ne desarme rien : _fichier_modifie_depuis_la_lecture ne peut
        # rien comparer tant que le fichier n'a pas ete relu, et populate
        # repose une date fraiche juste apres.
        self._cache_mtime = None

        # Compte reel : un ajout = date absente du CSV ; une modif = ligne
        # existante dont au moins une valeur a change (les lignes affichees
        # mais intactes ne comptent pas). Les effacements sont comptes a part.
        nb_ajout = sum(1 for d in lignes_table if d not in lignes_avant)
        nb_modif = sum(
            1 for d, row in lignes_table.items()
            if d in lignes_avant and row != lignes_avant[d]
        )

        # Recharge d'abord toutes les vues (ce qui reconstruit celle-ci et son
        # label de statut), PUIS affiche la confirmation : dans l'autre ordre,
        # le message serait efface aussitot par la reconstruction.
        if callable(self.reload_callback):
            self.reload_callback()
        # « Enregistré : », pas « OK : » (controle des textes du 04-11-2026).
        message = (f"Enregistré : {pluriel(nb_ajout, 'ajout')}, "
                   f"{pluriel(nb_modif, 'modification')}")
        if videes:
            message += f", {pluriel(len(videes), 'effacement')}"
        self._set_status(message + ".", ok=True)
        self._signaler_copie_manquee(manques)
        return True
