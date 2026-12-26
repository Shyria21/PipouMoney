<img src="app/logo-blanc.png" width="96" alt="">

# PipouMoney

Suivre les étrennes de calendriers d'une tournée, d'une année sur l'autre, sans tableur compliqué.

## [Télécharger PipouMoney](https://github.com/Shyria21/PipouMoney/releases/latest/download/PipouMoney.exe)

Pour Windows 10 et 11 (64 bits). Ouvre le fichier téléchargé, puis clique sur « Installer » : aucun droit administrateur n'est nécessaire. Ensuite, PipouMoney te prévient quand une nouvelle version sort et l'installe en un clic, en gardant tes données.

Pour le retirer : Paramètres de Windows, Applications installées, PipouMoney. Tes clients et tes montants restent dans `Documents\PipouMoney`.

## Ce qu'il fait

- **Tableau de bord** : total encaissé, bénéfice, évolution par année et par secteur, clients à revoir.
- **Saisie de la tournée** : un montant, Entrée, client suivant. Absent, à repasser ou refus en un clic.
- **Comparatif** : une ligne par client, toutes les années côte à côte.
- **Clients** : fiche, historique, statut (sur la tournée, radin, hors tournée), fusion des doublons.
- **Secteurs** : renommer un secteur, déplacer plusieurs clients d'un coup.
- **Frais et bénéfice** : calendriers, cartes, étrennes aux rouleurs.
- **Design** : 12 designs au choix, appliqués en un clic.
- **Imprimer / Exporter** : feuille de tournée, bilan, classeur Excel, sauvegardes.

Un ancien classeur Excel peut être repris : un onglet par année (secteur, nom, montant), plus un onglet « Comparatif » facultatif.

## Tes données

Tout reste sur ton PC, dans `Documents\PipouMoney`, avec une sauvegarde automatique par jour d'utilisation. PipouMoney n'envoie tes données nulle part. Il demande seulement à GitHub si une nouvelle version existe, ce qui se désactive en cliquant sur le numéro de version, en bas du menu.

## Si Windows affiche un avertissement

Au premier lancement, Windows peut afficher « Windows a protégé votre ordinateur ». PipouMoney n'est pas signé par un certificat, donc Windows ne connaît pas son éditeur.

1. Vérifie que tu l'as bien téléchargé depuis cette page.
2. Clique sur « Informations complémentaires », puis sur « Exécuter quand même ».

Si ton antivirus signale un virus, ne force pas l'ouverture.

## Pour les développeurs

Il faut Windows 10 ou 11, avec Python 3.

- Fabriquer `dist\PipouMoney.exe` : `powershell -ExecutionPolicy Bypass -File fabriquer.ps1`
- Tester : `.venv\Scripts\python.exe -m unittest discover -s tests`
- Publier : changer `VERSION` dans `app\version.py` et la liste de `NOUVEAUTES.md`, puis envoyer sur GitHub. Le .exe y est testé, fabriqué et mis en téléchargement.

PipouMoney est un projet personnel, sans lien avec La Poste.
