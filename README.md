# PipouMoney

Suivre les étrennes de calendriers d'une tournée, d'une année sur l'autre, sans tableur compliqué.

## Ce qu'il fait

- **Tableau de bord** : total encaissé, bénéfice, évolution par année et par secteur, clients à revoir.
- **Saisie de la tournée** : un montant, Entrée, client suivant. Absent, à repasser ou refus en un clic.
- **Comparatif** : une ligne par client, toutes les années côte à côte.
- **Clients** : fiche, historique, statut (sur la tournée, radin, hors tournée), fusion des doublons.
- **Secteurs** : renommer un secteur, déplacer plusieurs clients d'un coup.
- **Frais et bénéfice** : calendriers, cartes, étrennes aux rouleurs.
- **Imprimer / Exporter** : feuille de tournée, bilan, classeur Excel, sauvegardes.

Un ancien classeur Excel peut être repris : un onglet par année (secteur, nom, montant), plus un onglet « Comparatif » facultatif.

## Tes données

Tout reste sur ton PC, dans `Documents\PipouMoney`, avec une sauvegarde automatique par jour d'utilisation. PipouMoney n'envoie rien sur Internet.

## Pour les développeurs

Il faut Windows 10 ou 11, avec Python 3.

- Fabriquer `dist\PipouMoney.exe` : `powershell -ExecutionPolicy Bypass -File fabriquer.ps1`
- Tester : `.venv\Scripts\python.exe tests\test_donnees.py`

PipouMoney est un projet personnel, sans lien avec La Poste.
