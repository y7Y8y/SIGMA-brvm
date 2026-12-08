# Historique et extraction des rapports : première étape

## Repérage concret

La [chronologie officielle de la BRVM](https://www.brvm.org/fr/historique) indique
un démarrage de ses activités le 16 septembre 1998. On peut chercher des comptes
d'entreprises antérieurs à cette date, mais ils ne sont pas des cotations BRVM.
L'ancienneté d'une société, des comptes, de sa cotation et des historiques de prix
sont des choses distinctes.

La [dernière page de l'archive SICABLE sur la BRVM](https://www.brvm.org/fr/rapports-societe-cotes/sicable?page=4)
liste, entre autres, des rapports annuels de 1999 à 2004 et des états financiers
normalisés pour 1998. Les [états 1998](https://www.brvm.org/sites/default/files/20090530_-_efn_-_sicable_ci_-_exercice_1998.pdf)
et les [états provisoires 2004](https://www.brvm.org/sites/default/files/20090918_-_efp_-_sicable_ci_-_exercice_2004.pdf)
ont été consultés via le lecteur web, **pas importés ni traités par le code SIGMA**.
La lecture textuelle du document 1998 indique un exercice précédent de 15 mois et
l'exercice 1998 de 12 mois : vérifier visuellement l'original avant d'en déduire quoi
que ce soit. Si confirmé, comparer directement les montants ou une croissance annuelle
sans tenir compte de cette durée peut être trompeur. Le document 2004 présente des
colonnes de plusieurs exercices, des parenthèses pour des pertes et des tableaux côte
à côte. La sortie du lecteur web peut elle-même comporter des erreurs de transcription.

Autre exemple : une [page de rapport CIE](https://www.brvm.org/fr/rapport-annuel-exercice-2000-cie-ci)
annonce l'exercice 2000 avec une date de publication affichée en 2009. La date de
publication, l'année du rapport et la disponibilité historique ne sont pas équivalentes.
Aucune couverture globale des sociétés ni des prix n'a été mesurée. Les dates dans
le nom de fichier ou la page doivent être contrôlées par rapport au document.

## Fonction créée : conserver la géométrie des mots

`sigma_documents.pdf_layout` lit un PDF **déjà enregistré localement** et restitue
les mots et leurs rectangles, avec la page, les indices d'extraction, la rotation,
la version du document et son empreinte. Les positions sont exprimées en points
selon le système non tourné de PyMuPDF ; `page_rect_rotated` est le rectangle de
la page après rotation et ne doit pas être superposé sans transformation. L'ordre
d'extraction peut être différent de l'ordre visuel. L'original est vérifié avec son
empreinte et la base est ouverte en lecture seule par la commande ; aucun résultat
n'est enregistré dans le registre.

```sh
python -m sigma_documents.pdf_layout --storage .sigma-data \
  --source SOURCE --document-id IDENTIFIANT --page 1 --page 2
```

Exige l'option Python `[pdf]` (PyMuPDF, licence à vérifier avant distribution).
La sortie JSON peut contenir tout le texte des pages demandées : protéger tout fichier
redirigé et ne pas committer de copies de rapports ni de données sensibles. Préférer
une sélection limitée de pages pour les documents volumineux.

Ce module n'est **pas encore un parseur universel** : il ne reconstruit ni tableaux,
ni associations ligne/colonne, ni valeurs par année ; il ne normalise pas les signes,
ne fait pas d'OCR et ne valide pas les concepts financiers. Une page sans mots est
signalée, sans présumer qu'il s'agit d'un scan. Un document dont le texte a déjà été
reconnu par OCR peut contenir des erreurs même si des mots sont extraits. Le
pilote de ratios ne consomme pas ces coordonnées et peut encore associer la mauvaise
colonne : ne pas utiliser ses résultats pour investir.

## Tests et prochaines améliorations

Les tests synthétiques vérifient en particulier que les coordonnées distinguent deux
années même quand l'ordre d'extraction est inversé, que les pages sans texte sont
signalées, que la rotation et l'empreinte de l'original sont conservées et qu'aucune
période n'est inférée. Ces tests **ne prouvent pas** l'extraction correcte des archives
réelles. Les exigences CDC p. 8 et 27 sur les exercices de durée différente, les
scans et les tableaux multipages restent à implémenter et tester.

Prochaines tranches : jeux de référence sur rapports de formats et d'époques variés ;
repérage de tableaux et associations de colonnes avec ambiguïtés ; prise en charge
configurable de l'OCR, des signes et des séparateurs ; conservation de la durée des
exercices, des normes et des révisions ; mesure de couverture et tests sur échantillons
réels. Le statut des documents publiés, leur disponibilité ainsi que les conditions
de stockage et de redistribution restent propres à chaque source ; ne pas présumer
qu'une publication accessible équivaut à une licence générale d'exploitation.

## Complément : préparation manuelle à la revue des cellules

Le module expérimental `sigma_documents.pdf_cell_review` permet de sélectionner
**manuellement**, sur une même page d'un original enregistré, les indices de mots
d'un libellé de ligne, d'un en-tête de colonne et d'une valeur. Il restitue les mots,
leurs rectangles et leur ordre choisi, ainsi que la version du document et son
empreinte. Il émet quelques avertissements géométriques simples (ligne sans
chevauchement vertical, en-tête hors colonne ou pas au-dessus de la valeur, rotation).
Une disposition légitime peut déclencher un avertissement ; à l'inverse, **une
mauvaise sélection peut n'en déclencher aucun**. Une table imbriquée, un texte OCR
incorrect, un titre trompeur ou une autre année à la même position ne sont pas
résolus. Il faut toujours examiner visuellement l'original, les unités, les notes,
les périodes et le périmètre. Aucun de ces contrôles ne vaut validation financière.

Exemple à adapter : après avoir enregistré un PDF local et obtenu ses indices avec
`pdf_layout`, un opérateur peut choisir ses propres indices (ici fictifs) :

```sh
python -m sigma_documents.pdf_layout --storage .sigma-data \
  --source fictif --document-id table --page 1
python -m sigma_documents.pdf_cell_review --storage .sigma-data \
  --source fictif --document-id table --page 1 \
  --label 3 --header 2 --value 4
```

Les options `--label`, `--header` et `--value` se répètent pour sélectionner plusieurs
mots, dans l'ordre souhaité. Un indice ne peut servir à plusieurs rôles. La commande
vérifie l'empreinte, lit la base en lecture seule, ne corrige pas les données et ne
persiste ni la sélection ni les alertes. Elle ne rattache pas non plus la géométrie
au moteur de ratios : **le risque de mauvaise colonne du pilote sectoriel demeure**.
Les sorties peuvent contenir des extraits des documents et doivent rester protégées.

Tests uniquement sur PDF synthétiques : deux colonnes dans un ordre d'extraction
inversé, erreurs de ligne et colonne, alignement trompeur, rotation, sélection et
intégrité. Aucun taux de réussite sur documents réels n'a été mesuré. Le 7 décembre
2026, la tentative de téléchargement direct du PDF BIIC depuis cet environnement
avec `curl` a échoué ; la consultation web de son texte ne fournit pas le fichier
original au registre. Il est donc incorrect d'affirmer que les PDF réels ont été
importés ou examinés par ce module. Pour les essais réels, enregistrer les originaux
localement, puis mesurer les divergences par rapport à une référence visuellement
contrôlée sur plusieurs formats et périodes ; documenter les cas non traités.
