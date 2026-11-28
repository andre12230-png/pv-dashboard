"""La Notice : mode d'emploi et glossaire.

Le fichier garde le nom aide.py, et la vue la cle « aide » : ce sont des
identifiants internes, que renommer obligerait a toucher l'import, la table
des vues et le smoke test sans rien changer a l'ecran. Seul le libelle
affiche est passe de « Aide » a « Notice », le 07/09/2026, pour dire la meme
chose que dans Recharges VE.
"""
from __future__ import annotations

import html
import re

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QLabel, QVBoxLayout

import calculations as calc
import data_loaders as dl
from gui_widgets import Card
from views._base import BaseView
from views._helpers import fmt_date_fr, fmt_kwc, mot_annee, poser_texte_court

# Rubrique affichee seulement si un fichier de recharges du vehicule
# est lu : les autres utilisateurs n'ont rien a en faire.
RUBRIQUE_VOITURE = """<h3 style="color:#1F3A6B">La part de la voiture</h3>
<p>L'achat au réseau mélange deux choses très différentes : ce que consomme
la maison et ce que prend la voiture. L'application les sépare — sous la
barre <b>D'où vient votre électricité</b> du Tableau de bord, colonne
<b>dont véhicule</b> dans les Relevés journaliers, et deux sous-lignes dans
<b>Répartition énergie</b>.</p>
<p>Seules les recharges <b>faites à la maison</b> sont comptées : celles des
bornes extérieures ne passent pas par votre compteur. Une charge de nuit,
à cheval sur deux journées, est répartie entre les deux au prorata du temps.</p>
<p>Si une recharge tombe sur des jours dont les relevés du réseau ne sont pas
encore arrivés (Enedis publie avec un jour de retard), le Tableau de bord le
dit sous cette ligne : ces kWh s'ajouteront à l'import suivant.</p>

"""

NOTICE_HTML = """
<h3 style="color:#1F3A6B">À quoi sert l'application</h3>
<p>Cette application suit votre installation photovoltaïque de {puissance},
mise en service le {mise_en_service}. Elle réunit la production solaire,
l'électricité vendue au réseau et celle achetée, puis calcule le bilan
financier et l'amortissement des {invest} investis.</p>

<h3 style="color:#1F3A6B">La première fois</h3>
<p>Trois choses à faire, dans cet ordre, avant que les chiffres aient un
sens :</p>
<p><b>1. Décrire votre installation.</b> Bouton <b>Remplir mes
réglages</b> du Tableau de bord, ou onglet <b>Paramètres</b>, bouton
<b>Modifier mes réglages</b> : puissance, coût, ce que vous vendez (votre
surplus, toute votre production, ou rien), dates de votre contrat, prix
de rachat, fournisseur et prix de votre électricité, et la part de votre
autoconsommation qui tomberait en heures creuses (0\xa0% si elles sont toutes la
nuit ; la fenêtre en propose une estimation d'après vos plages d'heures
creuses, que le bouton <b>Reprendre</b> met dans la case). Deux plages d'heures
creuses ne doivent pas se chevaucher : écrivez 22:00-08:00 plutôt que
22:00-06:00 et 00:00-08:00. Vos prix ont changé ? Indiquez aussi la date du
changement dans « Ces prix s'appliquent depuis le » : les mois d'avant gardent
leurs anciens prix. Si vous laissez la date, la fenêtre demande d'abord
confirmation, car les nouveaux prix remplaceraient ceux de tous les mois
depuis cette date. Une valeur invraisemblable (mise en service dans le futur,
contrat de vente d'avant la mise en service, coût à 0\xa0€, prix à 0 ou au-delà
de 1\xa0€ le kWh) fait aussi poser une question : corrigez, ou enregistrez quand
même. L'application se
recharge seule à l'enregistrement. Si vous fermez la fenêtre après un
changement sans avoir enregistré, elle vous demande quoi en faire.
L'onglet <b>Paramètres</b> montre ensuite à tout moment ce qui est pris en
compte : c'est là qu'on vérifie qu'on ne s'est pas trompé.<br>
Les réglages plus rares (TVA, grille EDF de comparaison, prix d'un ancien
contrat à prix unique, durée du contrat de vente — 20 ans dans le modèle
livré ; au-delà, la vente compte pour 0\xa0€ ; mettez 0 si votre contrat n'a
pas de fin, mais gardez la ligne : l'application la demande dès que vous
vendez) se font dans le fichier <code>config.yaml</code>,
avec le Bloc-notes, dans le dossier de vos données : <code>{dossier}</code>
(menu Démarrer, raccourci « Dossier des données », si l'application a été
installée). Relancez alors l'application pour appliquer.<br>
Les prix se déclarent par <b>périodes datées</b>. Un jour qui n'entre dans
aucune (une date de fin oubliée, un jour sauté entre deux périodes) garde le
dernier prix entré en vigueur avant lui ; si deux périodes se chevauchent,
la plus récente l'emporte.</p>
<p><b>2. Faire entrer vos relevés.</b> Onglet <b>Saisie quotidienne</b> :
les boutons <b>Importer…</b> chargent d'un coup un fichier téléchargé chez
votre gestionnaire de réseau, votre fournisseur ou votre onduleur. À défaut,
la saisie à la main marche aussi bien.<br>
Tant que la puissance, le coût ou les prix sont encore ceux de l'exemple
livré, un bandeau orange le rappelle en haut du Tableau de bord et de la
Synthèse financière : les montants en euros ne sont pas encore les vôtres.</p>
<p><b>3. Vos factures, si vous les avez.</b> Les totaux d'une facture sont
plus justes que la somme des relevés quotidiens. Ils se déclarent dans
<b>Modifier mes réglages</b>, section <b>Recalages sur mes factures</b> :
choisissez ce que vous recalez, la période, le total en kWh, et d'où il
vient. L'écart est réparti sur les jours de la période. Deux périodes de même
sorte ne doivent pas se chevaucher : si cela arrive dans un fichier modifié à
la main, un message le signale à l'ouverture de l'application.<br>
Un recalage attend que <b>toute</b> sa période soit relevée : tant qu'il manque
des jours, ou si le total de la facture est plus bas que les jours jugés
fiables, il n'est pas appliqué, et un message à l'ouverture nomme la période
et les jours en cause.</p>
<p>Le cas le plus utile pour un producteur : <b>Injection payée par {acheteur}</b>.
{acheteur} paie sur l'index du compteur, qui diffère un peu de ce qu'annonce
l'onduleur — donner le total en kWh de votre autofacturation (pas le montant
en euros) met l'application d'accord avec ce que vous avez réellement touché.</p>
<p>Ces totaux s'écrivent dans <code>config-local.yaml</code>, à côté de
<code>config.yaml</code> — un modèle commenté
(<code>config-local.exemple.yaml</code>) est fourni si vous préférez
l'écrire vous-même. Ce fichier est facultatif, et il ne quitte jamais votre
ordinateur : ce sont vos factures. <b>N'y recopiez jamais celles de quelqu'un
d'autre</b>, vos relevés seraient réécrits pour retomber sur des totaux qui ne
sont pas les vôtres.</p>

<h3 style="color:#1F3A6B">Les onglets (menu de gauche)</h3>
<p>Les pages qui servent de temps en temps — {annees_oa}, TVA
autoconsommation, Comparer à l'an passé et la comparaison avec un autre
fournisseur — sont réunies sous le bouton <b>🗂️ Bilans et
comparaisons…</b>, qui les propose dans un petit menu. La page affichée y
est cochée, et le bouton reste surligné.</p>
<p><b>Tableau de bord</b> — vue d'ensemble de la période choisie : la part de
soleil dans votre consommation (jauge), la production comparée à l'an passé
avec son meilleur jour, où va votre soleil et d'où vient votre électricité,
le bilan financier et où en est le remboursement de l'installation. Le
détail jour par jour est dans <b>Relevés journaliers</b>.</p>
<p><b>Saisie quotidienne</b> — pour entrer ou corriger les relevés d'un jour.</p>
<p><b>Relevés journaliers</b> — le journal détaillé, une ligne par jour, et
les totaux de la période en bas du tableau.</p>
<p><b>Répartition énergie</b> — diagramme de flux montrant d'où vient et où va
chaque kWh, avec le détail poste par poste et la comparaison avec l'an
dernier.</p>
<p><b>Synthèse financière</b> — vente, primes, économies et achat au réseau
depuis votre premier relevé, et le graphique du remboursement de l'installation : ce
qu'elle vous a rapporté face à ce qu'elle a coûté, avec l'année où elle sera
remboursée au rythme actuel. Cette année est une estimation : la phrase sous
le graphique dit ce qu'elle suppose. La courbe fait une marche, marquée d'un point,
à chaque versement de la prime à l'autoconsommation : {acheteur} la paie d'un
coup, à la date anniversaire du contrat. L'année du remboursement n'en dépend
pas, la prime étant déduite une fois pour toutes du coût à rembourser. Le
<b>bilan de l'installation</b> compte la vente, les économies et les primes,
moins le coût de l'installation ; l'achat au réseau n'y entre pas, puisque
vous le paieriez même sans panneaux.</p>
<p><b>{annees_oa}</b> — récapitulatif par cycle de contrat {cycle_notice}.</p>
<p><b>TVA autoconsommation</b> — pour qui est assujetti à la TVA : la base à
déclarer sur l'électricité autoconsommée, année civile par année civile. Sans
intérêt pour les autres : cet onglet n'apparaît dans le menu que si la
section <code>tva_lasm</code> de <code>config.yaml</code> est remplie.</p>
<p><b>Statistiques</b> — comparaison des années civiles et rendement. La
production mensuelle montre en jaune l'année choisie en haut à droite (la
plus récente, au départ), avec son chiffre à chaque mois, face aux autres
années : leur moyenne en tirets, et une zone grise qui va de la plus basse à
la plus haute. Passez la souris sur le graphique pour lire ces chiffres, mois
par mois. La tuile de rendement de l'année choisie porte un trait orange et la
mention « année choisie ». Les mois incomplets
(mise en service, mois en cours, jour sans relevé) ne sont pas tracés, et les
années partielles, y compris celles à qui il manque un jour de relevé (la
tuile dit combien), restent hors de la moyenne de rendement.</p>
<p><b>Comparer à l'an passé</b> — compare la période choisie en haut à droite
à la même période un an plus tôt : un mois au même mois de l'année d'avant,
une année à la précédente, une {annee_oa} à l'{annee_oa} précédente. Sur « Toute la
période », rien à comparer : l'onglet invite à choisir un mois ou une année.
Une période <b>en cours</b> est comparée aux <b>mêmes dates</b> de l'an passé :
septembre relevé jusqu'au 9 face à la période du 1<sup>er</sup> au 9 septembre de
l'année d'avant, et non au mois entier — les libellés l'indiquent, « (au 09/09) ».
Le bouton <b>Une journée précise</b> ouvre un calendrier pour comparer un jour
donné au même jour de l'an passé ; changer de période en haut le referme.</p>
<p><b>{comparaison}</b> — ce que votre contrat vous fait gagner (ou
perdre) par rapport au Tarif Bleu d'EDF, mois par mois. Cet onglet
n'apparaît que si votre fournisseur n'est
pas EDF : il compare votre contrat au Tarif Bleu d'EDF.</p>
<p><b>Paramètres</b> — récapitulatif de la configuration (tarifs, contrat), et
bouton <b>Modifier mes réglages</b> pour la changer. En bas de la page,
<b>Apparence</b> : thème <b>Clair</b> ou <b>Sombre</b>, proposé une première fois
au tout premier lancement. Un changement s'applique au
prochain démarrage de l'application, quel que soit le réglage de Windows.</p>
<p><b>À propos</b> — le bouton « À propos », en bas du bandeau de
gauche, à côté du numéro de version, ouvre la fenêtre « À propos » :
version, licence, et les boutons <b>Page du projet sur GitHub</b>
(ouvre la page du logiciel dans le navigateur, seulement à votre clic)
et <b>À propos de l'auteur</b>, qui présente l'auteur du logiciel.</p>
<p><b>Votre avis</b> — signaler un problème ou proposer une idée : ouvre un
court questionnaire dans votre navigateur, après avoir copié dans le
presse-papiers le numéro de version et celui de Windows, à coller dans la
réponse si vous le souhaitez. L'application, elle, n'envoie rien.</p>

<h3 style="color:#1F3A6B">Vos données sont-elles à jour ?</h3>
<p>Un bandeau en haut du <b>Tableau de bord</b> indique l'âge de chaque
grandeur : <i>Production il y a 2 jours · Injection il y a 2 jours…</i> Elles
n'avancent pas ensemble — la production vient de l'onduleur (disponible le
jour même), l'injection et la consommation du gestionnaire de réseau (deux
jours de retard environ), le détail heures creuses / pleines du fournisseur,
plus tard encore.</p>
<p>Si une grandeur dépasse <b>3 jours</b>, le bandeau devient orange : c'est
qu'un import a probablement été oublié. La barre d'état, en bas, rappelle la
date du dernier relevé quel que soit l'onglet affiché.</p>
<p>Si vous n'avez importé que la <b>production</b>, le tableau de bord le dit :
ces journées attendent le relevé du réseau (injection et achat), sans lequel
l'autoconsommation ne se calcule pas. Elles entrent dans les calculs dès qu'il
est importé.</p>

<h3 style="color:#1F3A6B">Votre installation produit-elle normalement ?</h3>
<p>Le même bandeau prévient, en orange, quand la production semble anormale.
<b>Production à 0\xa0kWh</b> deux jours de suite ou plus, dans les 30 derniers
jours, alors que les jours d'avant produisaient : vérifiez l'onduleur et son
disjoncteur.</p>
<p><b>Mois faible</b> : le dernier mois terminé a produit moins de 70\xa0% de la
moyenne du même mois les autres années. <b>Meilleure journée faible</b> : la
plus belle journée de ce mois a produit moins de 80\xa0% de celles des autres
années. Même un mois gris a presque toujours une belle journée : une baisse de
celle-ci trahit plutôt une panne partielle (panneau, câble, salissure) que la
météo. Ces deux contrôles demandent au moins une autre année de relevés : la
première année, ils ne disent rien.</p>
<p><b>Jour sans relevé de production</b> : il compte pour 0\xa0kWh tant qu'il
n'est pas saisi. Le bandeau le dit, et les Statistiques ne tracent pas ce
mois.</p>
<p>Ce sont des invitations à vérifier, pas des diagnostics : la neige ou une
longue période couverte peuvent aussi les déclencher. Dans les
<b>Statistiques</b>, une ligne signale enfin une <b>baisse lente</b>, quand les
meilleures journées de l'année produisent au moins 5\xa0% de moins que celles des
années précédentes, mois pour mois.</p>

<h3 style="color:#1F3A6B">Choisir une période</h3>
<p>La barre en haut à droite porte <b>‹ année mois ›</b> et filtre tous les
onglets. Les deux flèches reculent ou avancent d'un cran : d'un mois quand un
mois est affiché, d'une année quand c'est une année, d'une {annee_oa} quand
c'est une {annee_oa}. Elles se grisent quand il n'y a plus rien de ce côté.</p>
<p>Le menu des mois ne propose que les mois qui portent des relevés. Il se
grise sur <b>Toute la période</b> et sur une <b>{annee_oa}</b>, qui sont à
cheval sur les mois ; les dates exactes d'une {annee_oa} se lisent en survolant
son entrée dans le menu des années.</p>
<p>Le bouton <b>Ce mois-ci</b> ramène au mois en cours en un clic (ou au
dernier mois relevé, tant que le mois en cours n'a rien) ; il est grisé quand
vous y êtes déjà. Au clavier : <b>Ctrl+←</b> période précédente,
<b>Ctrl+→</b> période suivante, <b>Ctrl+Origine</b> mois en cours.</p>
<p>Sur <b>Statistiques</b>, le menu des mois disparaît et le bouton devient
<b>Cette année</b> : un mois n'y a pas de sens. Le menu ne propose que les
années civiles, et l'année choisie passe en jaune dans la production
mensuelle ; les flèches avancent d'une année. Le mois affiché sur les autres
onglets est gardé : depuis février 2026, choisir 2024 mène à février 2024 (ou
à l'année entière si ce mois n'a pas de relevé). <b>Cette année</b> ramène au
mois en cours. Le reste de l'onglet compare toujours toutes les années.</p>
<p>L'application s'ouvre <b>toujours sur le mois en cours</b> (ou sur toute
la période tant que ce mois n'a aucun relevé) : la période n'est pas
mémorisée d'une fois sur l'autre, pour ne pas retrouver au lancement suivant
les chiffres d'un mois passé consulté la veille.</p>

<h3 style="color:#1F3A6B">Saisir les relevés du jour</h3>
<p>1. Ouvrez <b>Saisie quotidienne</b>.<br>
2. La première ligne, sur fond jaune pâle, est prête avec la date attendue.<br>
3. Saisissez les valeurs dans ses cases encadrées de bleu (« à saisir »
tant qu'elles sont vides ; touche Tab pour changer de case). Une valeur qui
manque à un jour déjà enregistré (heures creuses et pleines pas encore
importées, par exemple) est encadrée de même.<br>
4. Cliquez sur <b>Enregistrer</b> : les autres onglets se mettent à jour.</p>
<p>Pour saisir un autre jour, changez la date de cette ligne. Elle s'écrit
05/11/2026, mais aussi 05-11-2026, 05.11.2026, 05/11/26 ou simplement 5/11
(année en cours) : la case la réécrit aussitôt en entier, vérifiez-la d'un
coup d'œil. Une date bien plus ancienne que votre premier relevé fait poser
une question avant l'enregistrement : c'est presque toujours une année mal
tapée. De même si une journée tapée se contredit : une injection plus grande
que la production (on n'injecte que le surplus), ou des heures creuses et
pleines qui ne font pas le total acheté, ou une seule des deux cases heures
creuses / heures pleines remplie. Corrigez, ou enregistrez quand même.</p>
<p>Une journée qui n'a encore que sa production (Enedis publie l'achat au
réseau et l'injection un jour plus tard), comme la journée en cours, est
<b>mise en attente</b> : elle n'entre dans aucun calcul tant que ses relevés
réseau ne sont pas arrivés, et le tableau de bord le signale. Elle revient
d'elle-même au prochain import.</p>
<p>Des valeurs tapées et <b>pas encore enregistrées</b> restent dans le tableau
si vous allez voir un autre onglet. Avant de fermer l'application, d'ouvrir
« Mes réglages », d'importer un fichier ou de faire une sauvegarde externe,
elle vous demande quoi en faire.</p>
<p>Les décimales s'écrivent avec une virgule (ex. 24,8). Les cases sans donnée
peuvent rester vides. Le bouton <b>+ Ajouter une ligne</b> permet de saisir
plusieurs jours d'un coup, jusqu'à aujourd'hui.</p>
<p>La <b>date s'écrit en entier</b> : 05/08/2026. Une date incomplète (« 2026 »,
« 08/2026 ») est refusée avec un message — auparavant elle était comprise comme
le 1<sup>er</sup> janvier et écrasait le relevé de ce jour-là. Sur une ligne
neuve, une date effacée ou mal écrite est aussitôt remplacée par la précédente :
vos valeurs tapées restent en place. La date d'un jour <b>déjà enregistré</b>
ne se modifie pas ; pour retirer ce jour, videz ses valeurs puis enregistrez.
Les valeurs
négatives et les dates futures sont refusées elles aussi ; dans un fichier
importé, elles sont écartées, et le récapitulatif de l'import les cite. Une
valeur négative laissée dans le fichier par une version plus ancienne est
signalée en tête du tableau de bord, et comptée comme une case vide. Une
journée qui manque entre deux lignes du fichier compte, elle aussi, comme une
journée aux cases vides. Une date écrite sur deux lignes (fichier retouché à la
main) est signalée en tête du tableau de bord et ici : seule la dernière ligne
du fichier compte dans les calculs ; dans ce tableau, c'est la plus haute des
deux.</p>
<p>Pour <b>effacer une journée</b>, videz toutes ses cases et enregistrez :
l'application demande confirmation, puis retire la ligne du fichier. L'ancienne
version reste dans le <code>.bak</code>. Si cette copie de secours ne peut pas
être faite (disque plein, dossier protégé), l'application vous le dit après
l'enregistrement : faites alors une sauvegarde externe.</p>

<h3 style="color:#1F3A6B">Importer achat au réseau et injection</h3>
<p>Le bouton <b>Importer achat au réseau / injection…</b> (onglet Saisie quotidienne)
charge d'un coup ce que votre compteur a échangé avec le réseau. Deux fichiers
sont utiles, et se complètent :</p>
<ul>
<li>chez votre <b>gestionnaire de réseau</b> (Enedis en France, quel que soit
le fournisseur), le <b>classeur Excel</b>
« Export_energie_Consommation-Production… » : consommation <b>et</b>
production/injection importées ensemble ;</li>
<li>chez votre <b>fournisseur</b>, le relevé de suivi de consommation (CSV
« suivi_conso… » chez Octopus, par exemple) : la consommation avec le <b>détail heures
creuses / heures pleines</b>, que le classeur Excel ne contient pas. Malgré
son nom de fichier, ce relevé vient bien du fournisseur — c'est d'ailleurs le
seul à porter des euros, que le gestionnaire de réseau ne connaît pas.
L'application les ignore.</li>
</ul>
<p><b>Vous n'êtes pas obligé d'être chez les mêmes que l'auteur.</b> Le format
est reconnu automatiquement, et tout export <b>« date + valeur »</b> passe :
dates françaises ou internationales, valeurs en Wh ou en kWh, point-virgule,
virgule ou tabulation. Deux exigences : <b>une valeur par jour</b> (une
courbe heure par heure ou à la demi-heure est refusée : téléchargez le relevé
quotidien), et un en-tête qui dise de quelle grandeur il s'agit — un mot comme
« consommation », « injection » ou « production » — car l'application refuse
de deviner dans quelle colonne ranger vos chiffres. Un fichier où la virgule
sert à la fois à séparer les colonnes et à écrire les décimales
(« 01/10/2026,12,571 ») est refusé : réenregistrez-le avec le point-virgule
(à l'import de la production, le récapitulatif le signale). Un ancien
classeur (<code>.xls</code>, <code>.xlsb</code>, <code>.ods</code>) n'est lu
par aucun des deux imports : enregistrez-le en <code>.xlsx</code>, ou
téléchargez-le en <code>.csv</code>.</p>
<p><b>Le détail heures creuses / heures pleines sans passer par votre
fournisseur.</b> Dans votre espace client <b>Enedis</b>, l'export des
<b>index quotidiens</b> (un fichier <code>Export_…_Index_….xlsx</code>)
contient ce détail pour tout le monde, quel que soit le fournisseur. Attention,
ce fichier ne donne pas des consommations mais des <b>index</b> : l'état du
compteur, qui ne fait que monter. L'application s'en charge — elle soustrait
chaque jour du précédent et range le résultat. Les colonnes utilisées sont
celles du <b>calendrier fournisseur</b> (« Heures Pleines (en kWh) »,
« Heures Creuses (en kWh) ») ; celles du calendrier distributeur, en saison
basse ou haute, découpent la même énergie autrement et sont ignorées. Un jour
sans relevé laisse un trou plutôt qu'une valeur double.</p>
<p>Si vous produisez, ce même fichier contient <b>en plus</b> une feuille
d'index de production : l'application y lit votre <b>injection</b>. Un seul
téléchargement remplit alors quatre colonnes — consommation réseau, heures
creuses, heures pleines et injection. Pour l'obtenir : espace client Enedis,
<b>Ma consommation ▸ Suivre ma consommation</b>, choisir <b>Mixte</b> dans le
menu du milieu (sans quoi la production manque) et <b>Index (kWh)</b> dans
celui de droite, puis <b>Télécharger le .xlsx</b>. Chaque feuille est reconnue
à son nom : si vous en renommez une, gardez « Consommation » ou
« Production » dans le nom, sinon l'import est refusé plutôt que de ranger des
chiffres au mauvais endroit.</p>
<p><b>Le dernier jour de l'export n'apparaîtra pas encore</b> dans vos
relevés, et c'est normal : la consommation d'un jour est l'index du lendemain
moins celui du jour, et Enedis publie l'index du lendemain un jour plus tard.
Il se complétera au prochain import, si l'export repart de ce jour-là ou
d'avant. L'application vous le rappelle après chaque import d'index.</p>
<p><b>Le détail heures creuses / heures pleines</b> demande deux colonnes
nommées, l'une pour les heures creuses, l'autre pour les heures pleines.
Plusieurs libellés sont acceptés : <code>Consommation HC (kWh)</code> et
<code>Consommation HP (kWh)</code> (ceux d'Octopus), <code>Heures creuses</code>
et <code>Heures pleines</code>, ou simplement <code>HC</code> et
<code>HP</code>. La date reste en <b>première colonne</b>, le séparateur est le
point-virgule (la virgule et la tabulation passent aussi), et une colonne de
consommation totale est facultative :</p>
<pre>Date;Consommation (kWh);Consommation HC (kWh);Consommation HP (kWh)
01/09/2026;12,3;5,1;7,2
02/09/2026;11,8;4,9;6,9</pre>
<p>Si le fichier ne porte <b>qu'une</b> des deux colonnes, l'application le dit
et n'importe rien, plutôt que de laisser ces kWh grossir l'achat au réseau
sans prévenir. Et pour quelques jours seulement, les colonnes <b>Heures creuses</b>
et <b>Heures pleines</b> se remplissent aussi à la main dans le tableau de l'onglet
Saisie quotidienne. Remplissez-les toujours <b>ensemble</b> : un jour qui n'en a
qu'une, sans total de consommation, compte comme un jour sans relevé de
consommation, et il est signalé comme tel.</p>
<p>L'import ne crée <b>jamais de doublon</b> : les jours nouveaux sont ajoutés,
les dates déjà présentes sont mises à jour (seule la colonne concernée est
remplacée — votre production n'est jamais touchée). Un récapitulatif
s'affiche avant d'appliquer, et l'état précédent est sauvegardé. Pour chaque
colonne, il donne le total lu en kWh, la moyenne par jour, la plus petite et
la plus grande valeur : comparez-les à votre facture avant d'appliquer.</p>
<p><b>Une valeur déjà enregistrée qui changerait de plus de {seuil_ecart}\xa0kWh</b> n'est
plus remplacée sans vous le montrer : le récapitulatif liste ces jours (date,
valeur enregistrée et valeur du fichier) et vous choisissez <b>Garder mes valeurs</b> (seul
le reste du fichier s'applique : jours nouveaux, cases vides, petits écarts
d'arrondi) ou <b>Remplacer aussi ces jours</b>. Le relevé quotidien d'un
fournisseur se trompe parfois d'un jour sur l'autre ; l'export d'index Enedis,
lui, donne les valeurs du compteur. C'est pourquoi « Garder » est proposé
d'office pour un fichier CSV, et « Remplacer » pour un classeur Enedis. En
cas de doute, importez l'export d'index Enedis en dernier.</p>
<p>Si le fichier ne dit pas clairement s'il contient de l'injection ou de la
consommation, l'application <b>refuse de deviner</b> plutôt que de risquer de
ranger vos chiffres dans la mauvaise colonne. De même, un fichier à plusieurs
colonnes de chiffres (heures creuses et pleines, couleurs Tempo) est refusé
avec le nom des colonnes trouvées : gardez-en une seule, ou nommez « HC » et
« HP » celles du détail. Une colonne en euros est ignorée. Un fichier de
puissance (en VA ou en W, comme la « puissance maximale » d'Enedis) est
refusé : ce n'est pas une énergie. Pour les deux imports, une date d'avant 2000
fait refuser le fichier, et une date à plus d'un an de tous vos autres relevés
(2006 pour 2026) déclenche une alerte en tête du récapitulatif : une année mal
tapée ajouterait des années de jours vides. Elle vérifie aussi que
l'injection ne dépasse pas la production du jour — impossible, puisqu'on
n'injecte que le surplus — et vous prévient avant d'appliquer.</p>

<h3 style="color:#1F3A6B">Importer la production</h3>
<p>Le bouton <b>Importer la production…</b> remplit la colonne Production sans
recopie à la main, à partir de l'export de votre onduleur. Avec un
<b>Enphase</b>, sur le site Enlighten : <b>Menu ▸ Système ▸ Rapports</b>,
choisissez <b>Énergie mensuelle</b> et le mois, puis <b>Rapport par email</b> ;
enregistrez la pièce jointe reçue et ouvrez-la avec ce bouton.</p>
<p>Une <b>autre marque d'onduleur</b> convient tout aussi bien : le lecteur ne
demande qu'un fichier « date + valeur », en Wh ou en kWh, quel que soit le
séparateur. Les dates doivent être écrites jour/mois/année ou année-mois-jour :
un fichier à l'américaine (mois/jour, reconnu à une date comme 10/13/2026) est
refusé, pour les deux imports, plutôt que de ranger des jours au mauvais mois.
Les relevés plus fins qu'une journée — toutes les 15 minutes chez
Enphase — sont <b>totalisés par jour</b>. La <b>journée en cours est
ignorée</b>, car l'export s'arrête à l'heure où vous l'avez demandé : elle
serait sous-évaluée. Un rapport qui donne une <b>puissance</b> (en W, en kW ou
en VA) au lieu d'une énergie est refusé : additionner ses valeurs compterait la
production deux à quatre fois. Un fichier qui ne parle que de consommation ou
d'injection est refusé aussi : il va au bouton du réseau. Et un fichier du
compteur Enedis (numéro PRM) est signalé dans le récapitulatif, car sa
« production » est en général votre injection. Un rapport qui donne deux fois
le même moment (un morceau copié deux fois) est refusé : sa production serait
comptée en double. Mêmes garanties que l'autre import : aucun doublon,
récapitulatif avant d'appliquer, sauvegarde <code>.bak</code>.</p>
<p>Pour les deux imports, le <b>récapitulatif dit aussi ce que l'application a
déduit ou écarté</b> : l'unité, quand l'en-tête du fichier ne la précise pas (Wh ou kWh,
d'après la grandeur des valeurs — vérifiez-les) ; les lignes datées sans valeur
lisible, ignorées ; les fichiers lus dans une archive <code>.zip</code>, qui le
sont tous. Si deux fichiers d'une archive donnent deux productions différentes
pour le même jour, rien n'est importé. Et des valeurs au-delà du maximum
vraisemblable (les mêmes limites qu'à la saisie) déclenchent une alerte en tête
du récapitulatif, avec « Annuler » proposé par défaut : c'est la trace typique d'une
unité mal lue.</p>
<p>Le même bouton accepte aussi le <b>classeur Excel</b> publié par le portail
de votre onduleur (« rapport de centrale » chez Huawei et semblables), une
ligne par jour. Celui-là apporte <b>plus que la production</b> : avant la mise
en service de votre compteur, votre gestionnaire de réseau n'a encore rien
relevé et l'application doit <b>estimer</b> votre autoconsommation. L'onduleur,
lui, mesurait déjà — ces journées cessent donc d'être estimées.</p>
<p>Vos relevés réseau restent protégés : l'injection et la consommation du
rapport <b>ne remplissent que les cases vides</b>. Là où Enedis a relevé
quelque chose, c'est lui qui fait foi et rien n'est remplacé — ces valeurs
servent de base à la TVA sur l'autoconsommation. Le récapitulatif vous dit
combien de journées ont été laissées telles quelles.</p>

<h3 style="color:#1F3A6B">L'ensoleillement du jour</h3>
<p>Une production faible ne dit rien seule : était-ce un jour couvert, ou un
souci sur l'installation ? L'application peut mettre en regard le
<b>soleil reçu</b> chaque jour.</p>
<p>1. Dans « Mes réglages », carte « Mon installation », tapez le nom de votre
<b>commune</b> puis cliquez sur <b>Rechercher</b> : sa position s'affiche.<br>
2. Dans l'onglet Saisie quotidienne, cliquez sur <b>Récupérer
l'ensoleillement</b>. Toutes les journées depuis la mise en service arrivent
d'un coup ; recommencez quand vous voulez, seules les journées manquantes
(et les trois derniers mois, dont les valeurs s'affinent encore) sont
redemandées.</p>
<p>Deux informations s'affichent alors, dans la Saisie quotidienne, les
Relevés journaliers et « Une journée précise ». La Saisie quotidienne ne
montre que les 30 derniers jours : pour un mois plus ancien, choisissez-le
dans le sélecteur de période et ouvrez les <b>Relevés journaliers</b>.</p>
<p><b>Le temps</b> : ☀️ Beau soleil, ⛅ Nuageux ou ☁️ Couvert, avec les heures
de soleil. Chaque jour est comparé aux plus beaux jours de la même saison :
2 heures de soleil font une belle journée en décembre, pas en juin.<br>
<b>La production attendue</b>, en kWh : ce que vos panneaux auraient dû
produire avec le soleil du jour. Elle se calcule d'après vos propres beaux
jours, et tient donc compte de l'inclinaison et de l'orientation de vos
panneaux. Une production nettement en dessous (moins de 70\xa0%) s'écrit en
rouge : panneaux sales, onduleur en défaut ou ombre. Sur le graphique de
production du tableau de bord, elle forme la ligne au-dessus des barres.</p>
<p>Le tableau de bord résume aussi le <b>soleil du mois</b> (ou de la période
choisie) : le jour le plus ensoleillé, les heures de soleil, le nombre de
beaux jours, et votre production face à l'attendue.</p>
<p>Les valeurs viennent d'Open-Meteo.com, gratuit et sans compte (licence
CC BY 4.0). Seule la position de l'installation est envoyée, et seulement à
votre clic. Elles sont rangées dans <code>Ensoleillement.csv</code>, à côté
de vos relevés, qui ne sont pas modifiés.</p>

<h3 style="color:#1F3A6B">D'où viennent les données</h3>
<p>Ci-dessous les sources de l'installation suivie ici ; les vôtres peuvent
être différentes, les imports s'en accommodent.</p>
<p><b>Production</b> : l'application ou le site de votre onduleur.<br>
<b>Injection et achat au réseau</b> : le gestionnaire de réseau, ici Enedis
(mon-compte-particulier.enedis.fr), grâce au compteur Linky — c'est la source
commune à tous les foyers français, quel que soit le fournisseur.<br>
<b>Heures creuses et heures pleines</b> : l'espace client du <b>fournisseur</b>
d'électricité. Tous ne publient pas ce détail jour par jour ; sans lui,
l'application estime la répartition, d'après vos jours qui ont ce détail, ou
à défaut d'après la durée de vos heures creuses.{source_vehicule}</p>

{rubrique_voiture}<h3 style="color:#1F3A6B">Si vous êtes assujetti à la TVA</h3>
<p>Cette partie ne concerne que les producteurs qui déclarent la TVA
(entreprise individuelle au régime réel simplifié). Si ce n'est pas votre
cas, l'onglet <b>TVA autoconsommation</b> ne vous servira à rien : laissez la
section <code>tva_lasm</code> de <code>config.yaml</code> en commentaire, et
il n'apparaîtra pas dans le menu.</p>
<p><b>Ce qui est taxable, et ce qui ne l'est pas.</b> L'électricité vendue à
{acheteur} ne vous fait rien collecter : c'est l'acheteur qui en déclare la TVA à votre
place — on dit qu'elle est <i>autoliquidée</i> — et la prime à
l'autoconsommation est hors champ. En revanche, l'électricité que vous
produisez <b>et</b> consommez vous-même est taxable : c'est une <b>livraison à
soi-même</b>, à porter <b>ligne 5A</b> de la déclaration annuelle
<b>CA12 / 3517-S</b>.</p>
<p><b>Comment la base est calculée.</b> Chaque kWh autoconsommé est valorisé
au prix auquel vous auriez acheté la même électricité : votre part fourniture
et acheminement hors taxes, plus l'accise. Sans la TVA, et <b>sans
l'abonnement</b>, qui n'est pas un prix au kWh. Le calcul se fait <b>jour par
jour</b>, au tarif en vigueur ce jour-là — une moyenne annuelle donnerait un
chiffre faux, les tarifs changeant en cours d'année alors que
l'autoconsommation se concentre sur l'été. Ces tarifs se relèvent sur vos
factures et se déclarent dans <code>config.yaml</code>, section
<code>tva_lasm</code> : <b>à compléter à chaque révision</b>, en général le
1<sup>er</sup> février et le 1<sup>er</sup> août.</p>
<p><b>Les quatre chiffres du haut de l'onglet.</b> De janvier à fin mai, ils
donnent l'année terminée, celle qui se déclare : ce sont les montants à
recopier sur le 3517-S. À partir de juin, la déclaration est faite : ils
passent à l'année en cours, <b>réalisée à ce jour</b> (jusqu'au dernier relevé
importé), avec l'estimation au 31 décembre en petit. Ces chiffres-là ne sont
pas à déclarer ; ils se figent une fois l'année terminée.</p>
<p><b>Le recoupement avec vos factures.</b> Sous le tableau, l'application
compare la somme de vos injections relevées aux kWh réellement facturés par
{acheteur}, année de contrat par année de contrat. C'est lui qui rend vos chiffres
défendables : ils se retrouvent sur un document que vous n'écrivez pas
vous-même. Un écart de moins de 1\xa0% est normal (en vert) ; au-delà (en rouge),
il reste à comprendre. Il suppose que les totaux de vos autofacturations soient déclarés
dans <code>config-local.yaml</code>.</p>
<p><b>Deux réserves, affichées en clair.</b> Les journées <b>sans relevé
d'injection</b> comptent toute leur production en autoconsommation, ce qui
majore la base : leur nombre est indiqué année par année. Et l'<b>année en
cours est une estimation</b>, prolongée jusqu'au 31 décembre d'après les
années passées — elle n'est pas à déclarer, elle se fige une fois l'année
terminée.</p>
<p>Les chiffres de cet onglet, et eux seuls, sont calculés sur vos relevés
<b>bruts</b>, sans le recalage sur factures appliqué ailleurs : une
déclaration doit reposer sur ce qui a réellement été relevé.</p>

<h3 style="color:#1F3A6B">Vos sauvegardes</h3>
<p>À chaque enregistrement, l'application met de côté la version précédente
de vos relevés, à trois endroits :</p>
<ul>
<li><code>Releves-pv.csv.bak</code> — juste avant le dernier enregistrement ;</li>
<li><code>backups/</code> — les <b>15 dernières versions</b>, horodatées ;</li>
<li><code>backups/</code> — la première de <b>chaque journée</b>, pour les 30
dernières journées d'utilisation.</li>
</ul>
<p>Les copies quotidiennes échappent à la rotation des 15 : vous pouvez donc
revenir plusieurs semaines en arrière. Pour restaurer, fermez l'application et
recopiez le fichier voulu sur <code>Releves-pv.csv</code>.</p>
<p>Vos réglages ont aussi leurs copies, dans <code>backups/</code> :
<code>config-local_jour_…</code>, une par journée d'utilisation (les 30
dernières), et <code>config_avant-reglages_…</code> /
<code>config-local_avant-reglages_…</code>, faites juste avant chaque
enregistrement de <b>Mes réglages</b> (les 30 plus récentes de chaque
sorte).</p>
<p><b>Sur une clé USB ou un disque externe.</b> Toutes ces copies restent sur
le même disque que vos données : si ce disque lâche, elles partent avec lui.
Le bouton <b>💾 Sauvegarde externe</b>, section <b>Mes données</b> du menu de
gauche, copie vos
relevés et vos réglages sur le support de votre choix, dans un dossier daté,
et vérifie chaque copie. Un fichier <code>LISEZMOI.txt</code>, déposé à côté,
explique comment la remettre en service. Faites-le de temps en temps, par
exemple après chaque import mensuel : au-delà de 30 jours sans sauvegarde
externe, le tableau de bord vous le rappelle.</p>

<h3 style="color:#1F3A6B">Bon à savoir</h3>
<p>Toutes les données restent sur votre ordinateur. Après chaque enregistrement, les
calculs et graphiques sont recalculés automatiquement.</p>
<p>L'application ne se connecte à Internet que si vous le lui demandez : la
seule connexion est la récupération de l'ensoleillement (bouton
<b>Récupérer l'ensoleillement</b> de la Saisie quotidienne, et
<b>Rechercher</b> la commune dans « Mes réglages »). Elle envoie la position
de l'installation (ou le nom de la commune), et rien d'autre. Données
d'ensoleillement : Open-Meteo.com (CC BY 4.0).</p>
<p>Pour savoir si une version
plus récente existe, cliquez sur <b>🔄 Mise à jour</b> : une fenêtre propose
de <b>voir les nouveautés</b> ou de <b>télécharger l'installeur</b>, dans votre
navigateur.</p>
"""

GLOSSAIRE_HTML = """
<p><b>kWh (kilowattheure)</b> — unité d'énergie. 1\xa0kWh correspond à 1\xa0000 watts
utilisés pendant une heure.</p>
<p><b>MWh (mégawattheure)</b> — 1\xa0000\xa0kWh.</p>
<p><b>kWc (kilowatt-crête)</b> — puissance maximale des panneaux dans des
conditions idéales. Votre installation fait {puissance}.</p>
<p><b>Production</b> — énergie produite par les panneaux solaires.</p>
<p><b>Autoconsommation</b> — part de la production consommée directement chez
vous, sans passer par le réseau.</p>
<p><b>Injection</b> — part de la production envoyée (et vendue) au réseau
électrique.</p>
<p><b>Achat au réseau</b> — électricité achetée au réseau quand les panneaux
ne suffisent pas (nuit, mauvais temps). Enedis l'appelle « soutirage » ou
« consommation ».</p>
<p><b>Consommation totale</b> — tout ce que vous consommez : autoconsommation
+ achat au réseau.</p>
<p><b>Taux d'autoconsommation</b> — part de la production que vous consommez
vous-même (autoconsommation ÷ production).</p>
<p><b>Taux d'autoproduction</b> — part de vos besoins couverte par le solaire
(autoconsommation ÷ consommation totale).</p>
<p><b>EDF OA (Obligation d'Achat)</b> — contrat par lequel EDF achète votre
surplus d'électricité (ou toute votre production) à un prix fixe garanti.
C'est l'acheteur le plus courant ; un autre se déclare dans <b>Mes
réglages</b>.</p>
<p><b>Année OA</b> — cycle annuel du contrat. {cycle_glossaire}</p>
<p><b>Vente du surplus</b> — revenu tiré de l'électricité injectée et vendue à
{acheteur}.</p>
<p><b>Prime à l'autoconsommation</b> — aide de l'État calculée selon la
puissance installée (€/kWc), versée en une seule fois pour les contrats
récents, sur cinq ans pour les plus anciens. Dans <b>Mes réglages</b>, vous
la saisissez comme vous l'avez reçue : <b>en tout</b>, le montant versé avec
votre première facture, ou <b>par kWc</b>. La ligne sous les cases affiche
l'autre valeur, pour vérification.</p>
<p><b>Autoliquidation</b> — mécanisme par lequel c'est l'acheteur, ici {acheteur},
qui déclare la TVA à votre place. Vous n'en collectez donc aucune sur vos
ventes de surplus.</p>
<p><b>Livraison à soi-même (LASM)</b> — le fait de consommer ce qu'on a
produit soi-même. Pour un producteur assujetti à la TVA, c'est la seule part
de sa production qui soit taxable.</p>
<p><b>Ligne 5A (CA12 / 3517-S)</b> — la case de la déclaration annuelle de TVA
où se reporte la base de la livraison à soi-même. C'est le montant que calcule
l'onglet TVA autoconsommation.</p>
<p><b>Accise sur l'électricité</b> — taxe au kWh (autrefois CSPE, puis TICFE)
comprise dans le prix payé au fournisseur. Elle entre dans la base de la
livraison à soi-même ; la TVA, elle, n'y entre pas.</p>
<p><b>Prix unique (type Tarif Bleu Base)</b> — le kWh est facturé au même
prix à toute heure. {phrase_prix_unique}</p>
<p><b>Heures pleines / heures creuses (HP/HC)</b> — l'électricité est facturée
moins cher pendant les heures creuses. {phrase_hphc}</p>
<p><b>Compteur Linky</b> — compteur communicant qui mesure l'énergie injectée
et soutirée.</p>
<p><b>Rendement spécifique</b> — production annuelle rapportée à la puissance
installée (kWh/kWc/an). Référence en France : 900 à 1\xa0200.</p>
<p><b>Économie d'autoconsommation</b> — argent économisé en consommant sa
propre production au lieu de l'acheter au réseau.</p>
<p><b>Bilan électricité</b> — vente + économies − achat au réseau (électricité
consommée + abonnement). C'est le même partout : Tableau de bord, Répartition énergie,
Comparer à l'an passé, Relevés journaliers et {annees_oa} (la prime y garde sa colonne). Autrement
dit : <b>ce que l'électricité vous coûte encore</b>, une fois compté tout
ce que le solaire vous rapporte ou vous évite. Il passe au vert le jour où
elle ne vous coûte plus rien.<br>
Attention à ne pas le confondre avec ce qui sort réellement de votre poche :
les économies ne sont pas encaissées. L'argent déboursé sur la période, c'est
l'achat au réseau moins la vente à {acheteur}. Les infobulles des quatre cartes du
tableau de bord donnent le détail, vos chiffres à l'appui.</p>
<p><b>Abonnement</b> — part fixe de la facture d'électricité, payée chaque
mois quelle que soit la consommation. Comptée dans l'achat au réseau.</p>
<p><b>Bilan de l'installation</b> — vente + économies + primes − coût de
l'installation (Synthèse financière) : où en est le remboursement. Vos
panneaux sont plus anciens que vos relevés (Enedis ne rend que 36 mois) ?
Indiquez dans « Mes réglages », case « Déjà récupéré avant le premier
relevé », vos ventes et économies d'avant, sans les primes : elles se
comptent d'après les dates du contrat.</p>
<p><b>Amortissement</b> — moment où les gains cumulés égalent le coût de
l'installation ({invest}).</p>
<p><b>Temps de retour</b> — durée estimée pour rembourser l'investissement
initial (on dit aussi « retour sur investissement »). Il ne s'affiche
qu'après un an de relevés : quelques mois d'été ou d'hiver, prolongés sur une
année, le fausseraient de plusieurs années.</p>
"""


class AideView(BaseView):
    """Notice d'utilisation et glossaire des termes."""

    utilise_periode = False  # contenu fixe

    def populate(self, period: str) -> None:
        # Tout ce qui decrit l'installation vient de config.yaml : une seule
        # source de verite, pas un chiffre fige dans le texte. La notice
        # decrivait sinon l'installation de son auteur a tous ses lecteurs.
        champs = self._champs_installation()
        # Pas de titre de section : « Notice d'utilisation — Comment utiliser
        # l'application » redisait le titre et le sous-titre de la page.
        # Une carte par rubrique, et un sommaire qui y mene : la notice etait
        # un seul long bloc de texte (audit du 14/09/2026).
        # Les titres de la notice sont ecrits en bleu nuit : en sombre, le bleu
        # clair de la marque (12/10/2026).
        nuit = self.theme["sb_brand"]
        rubriques = self._decouper(
            NOTICE_HTML.format(**champs).replace("#1F3A6B", nuit))
        self.layout_inner.addWidget(
            self._sommaire([titre for titre, _ in rubriques] + ["Glossaire"]))
        self._cibles = []
        for titre, corps in rubriques:
            # Titre dans le bandeau, retire du texte (30/09/2026).
            carte = self._carte(self._TITRE_RUBRIQUE.sub("", corps, count=1),
                                titre=titre)
            self._cibles.append(carte)
            self.layout_inner.addWidget(carte)
        # Titre dans le bandeau de la carte, comme dans Pecule (29/09/2026).
        glossaire = self._carte(
            GLOSSAIRE_HTML.format(**champs).replace("#1F3A6B", nuit),
                                titre="Glossaire",
                                sous_titre="Définitions des termes employés")
        self._cibles.append(glossaire)
        self.layout_inner.addWidget(glossaire)
        self.layout_inner.addStretch(1)

    _TITRE_RUBRIQUE = re.compile(r"<h3[^>]*>(.*?)</h3>", re.S)

    @classmethod
    def _decouper(cls, notice_html: str) -> list[tuple[str, str]]:
        """(titre, html) de chaque rubrique : une rubrique commence a chaque
        titre <h3>. Le texte lui-meme n'est pas modifie."""
        rubriques = []
        for morceau in re.split(r"(?=<h3)", notice_html):
            if not morceau.strip():
                continue
            trouve = cls._TITRE_RUBRIQUE.search(morceau)
            titre = (html.unescape(re.sub(r"<[^>]+>", "", trouve.group(1)))
                     if trouve else "")
            rubriques.append((titre.strip(), morceau))
        return rubriques

    def _sommaire(self, titres: list[str]) -> QFrame:
        """Les titres des rubriques, en liens : un clic fait defiler la page
        jusqu'a la rubrique."""
        # Titre dans le bandeau, comme les autres cartes (30/09/2026).
        card = Card(titre="Sommaire")
        v = card.corps
        v.setContentsMargins(24, 10, 24, 16)
        v.setSpacing(6)
        couleur = self.theme["primary"]
        liens = " &nbsp;·&nbsp; ".join(
            f'<a href="{i}" style="color: {couleur}; text-decoration: none;">'
            f"{html.escape(titre)}</a>"
            for i, titre in enumerate(titres))
        lbl = QLabel(liens)
        lbl.setTextFormat(Qt.RichText)
        lbl.setWordWrap(True)
        lbl.setMaximumWidth(780)     # comme le texte des rubriques
        lbl.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        lbl.setStyleSheet("font-size: 13px; line-height: 160%;")
        lbl.linkActivated.connect(self._aller_a)
        poser_texte_court(v, lbl)
        return card

    def _aller_a(self, lien: str) -> None:
        """Fait defiler la page jusqu'a la rubrique choisie au sommaire."""
        cible = self._cibles[int(lien)]
        self.scroll.verticalScrollBar().setValue(max(cible.y() - 8, 0))

    def _champs_installation(self) -> dict:
        """Les valeurs que la notice et le glossaire vont chercher en config.

        Le cycle OA se deduit de la date de debut du contrat : il court d'un
        anniversaire a la veille du suivant. La bascule vers les heures
        creuses vient de tarifs_reseau.bascule_hphc.
        """
        cout = self.data.cfg["installation"]["cout_total_eur"]
        # Sans contrat de vente, pas de cycle annuel a annoncer.
        if self.data.start_oa is not None:
            debut_oa = pd.Timestamp(self.data.start_oa)
            veille_oa = debut_oa - pd.Timedelta(days=1)
            cycle = f"du {debut_oa:%d/%m} au {veille_oa:%d/%m}"
            # Un contrat qui commence un 1er janvier finit le 31/12 de la
            # meme annee : « de l'année suivante » serait faux (30/09/2026).
            if (debut_oa.day, debut_oa.month) != (1, 1):
                cycle += " de l'année suivante"
            cycle_notice = f"({cycle})"
            cycle_glossaire = f"Le vôtre va {cycle}."
        else:
            cycle_notice = "(cet onglet n'apparaît qu'avec un contrat de vente)"
            cycle_glossaire = "Vous n'avez pas déclaré de contrat de vente."

        bascule = calc.CUTOFF_OCTOPUS
        veille = bascule - pd.Timedelta(days=1)
        # Un tarif a prix unique n'existe que s'il est declare : sinon toutes
        # les journees sont comptees en HP/HC, et le glossaire ne doit pas
        # inventer une date de fin a un contrat que l'utilisateur n'a jamais eu.
        bleu = (self.data.cfg.get("tarifs_reseau") or {}).get("bleu_base") or {}
        if bleu.get("prix_kwh_par_periode"):
            phrase_prix_unique = ("C'est ce qui s'applique à vos achats "
                                  f"jusqu'au {veille:%d/%m/%Y}.")
            phrase_hphc = ("C'est ainsi que vos achats sont comptés depuis "
                           f"le {bascule:%d/%m/%Y}.")
        else:
            phrase_prix_unique = ("Vous n'en avez déclaré aucun dans "
                                  "config.yaml : tous vos achats sont comptés "
                                  "en heures pleines / heures creuses.")
            phrase_hphc = "C'est ainsi que tous vos achats sont comptés."
        a_vehicule = "recharge_ve_kwh" in getattr(self.data.df, "columns", ())
        return {
            # Seuil au-dela duquel l'import montre une valeur qu'il changerait
            # (lu dans data_loaders : une seule source pour ce chiffre).
            "seuil_ecart": f"{dl.SEUIL_GROS_ECART_KWH:.2f}".replace(".", ","),
            # Echappe : un « & » dans un nom de dossier casserait le HTML.
            "dossier": html.escape(self.data.dossier_donnees
                                   or "le dossier de l'application"),
            "invest": f"{cout:,.0f}\xa0€".replace(",", "\xa0"),
            "puissance": fmt_kwc(self.data.puissance_kwc) or "puissance inconnue",
            "mise_en_service": fmt_date_fr(self.data.date_mise_en_service),
            "cycle_notice": cycle_notice,
            # « Années OA » ou « Années de contrat » selon l'acheteur.
            "annees_oa": mot_annee("pluriel"),
            "annee_oa": mot_annee("minuscule"),
            # A qui l'electricite est vendue : la notice disait « EDF OA » a
            # tous, meme a qui vend a un autre acheteur (28/09/2026).
            "acheteur": getattr(self.data, "acheteur", None) or "EDF OA",
            "cycle_glossaire": cycle_glossaire,
            "bascule": f"{bascule:%d/%m/%Y}",
            "veille_bascule": f"{veille:%d/%m/%Y}",
            "phrase_prix_unique": phrase_prix_unique,
            "phrase_hphc": phrase_hphc,
            # La voiture n'existe dans la notice que si ses recharges sont lues.
            "source_vehicule": (
                "<br>\n<b>Recharges du véhicule</b> : l'application "
                "<i>Recharges VE</i>, dont le fichier est simplement lu "
                "(jamais modifié)." if a_vehicule else ""),
            "rubrique_voiture": RUBRIQUE_VOITURE if a_vehicule else "",
            # Nom de la vue de comparaison, qui porte celui des deux offres.
            "comparaison": self.data.libelle_comparaison,
        }

    def _carte(self, html: str, titre: str = "",
               sous_titre: str = "") -> QFrame:
        card = Card(titre=titre, sous_titre=sous_titre)
        v = card.corps if titre else QVBoxLayout(card)
        v.setContentsMargins(24, 12 if titre else 18, 24, 22)
        lbl = QLabel(html)
        lbl.setTextFormat(Qt.RichText)
        lbl.setWordWrap(True)
        # Au plus 780 px : a 1280 px, les lignes faisaient ~170 signes, trop
        # longues pour suivre le texte d'un bout a l'autre (30/09/2026).
        lbl.setMaximumWidth(780)
        lbl.setStyleSheet(
            f"color: {self.theme['text_secondary']}; font-size: 13px;")
        poser_texte_court(v, lbl)
        return card
