# Premier essai OCR sur un PDF financier BOA Bénin 2021

## Source et limites

Premier essai sur un vrai document, **pas le rapport 2025** : copie tierce de quatre pages disponible dans le dépôt public [brvm-analyzer](https://github.com/medeacesar-spec/brvm-analyzer), commit `1a09eef32af537eaa6a2680e3e791f1c0d0a40cb`, chemin `data/pdf_bilans/BOAB.bj_2021_20220322_-_etats_financiers_exercice_2021_-_boa_bn.pdf`. Blob Git `3249ef51775bc2b03d11af3cb6a5e6a870fcb88f`, 316 824 octets ; contenu vérifié par calcul du blob et SHA-256 `68ce47427e5e7b79bd564edd73b6a87daf4a1d4b0bd7776c1141fd72a8fa7708`. Il est conservé localement hors Git. Cela garantit l'identité de la copie téléchargée avec ce blob, **pas son authenticité ni son identité binaire avec le document officiel**. Pas de licence de réutilisation identifiée pour le dépôt tiers ; droits de conservation, réutilisation et diffusion à vérifier. Les données issues du PDF ne sont ni publiées en bloc ni importées dans le produit.

La première page affiche « ETAT : BENIN », « ETABLISSEMENT : BANK OF AFRICA » et deux colonnes 31/12/2020 et 31/12/2021. Le [rendu textuel BRVM](https://www.brvm.org/sites/default/files/20220322_-_etats_financiers_exercice_2021_-_boa_bn.pdf) présente les mêmes en-têtes et les lignes échantillonnées ; cela corrobore le contenu, mais le PDF officiel n'a pas été téléchargé pour comparer ses octets. Une revue d'identité plus complète reste nécessaire. Les deux pages examinées n'indiquent pas clairement l'unité monétaire, le référentiel ni le périmètre : ne pas les déduire. Le document n'a pas de texte extractible par PyMuPDF sur ses quatre pages ; il n'y détecte pas non plus d'images incorporées. Par conséquent on parle ici de **PDF sans texte extractible**, pas d'un scan photographique avéré.

## Mesure ciblée, pas une précision générale

Pages 1 et 4 rendues à 200 DPI (1 654 × 2 339 pixels), OCR RapidOCR 1.4.4. Les images produites ont été examinées visuellement puis confrontées aux boîtes OCR. Échantillon choisi pour couvrir des postes importants et des anomalies observées : cinq lignes du bilan page 1 (caisse, effets publics, créances interbancaires, créances clientèle, total actif) et quatre lignes du compte de résultat page 4 (PNB, charges générales, coût du risque, résultat net), chaque fois 2020 et 2021 : **18 cellules**. Ceci est un contrôle manuel non aveugle sur un choix non aléatoire, sans extrapolation statistique.

Règle stricte de comptage : une cellule est exacte seulement si une boîte distincte attribuable visuellement à sa colonne reproduit son nombre et son signe après suppression des espaces. Les formats des nombres ne sont pas utilisés pour deviner une découpe. Résultat : **13/18 exactes**, 1/18 contaminée par un chiffre de la colonne voisine, 4/18 non séparées car fusionnées en deux boîtes. Les 8 cellules sélectionnées page 4 sont exactes selon cette règle ; 5 sur 10 page 1. Le chiffre de 2021 d'une paire contaminée peut avoir sa propre boîte exacte et reste ici compté comme tel, malgré le chevauchement de cette boîte avec sa voisine. Les espaces ont souvent disparu ou été irrégulièrement conservés. Ces résultats ne vérifient ni unité, ni attribution économique, ni cohérence des autres postes.

Exemples :

- Page 1, effets publics 2020 : l'image montre `295 010 334 028` ; la boîte 25 contient `2950103340283`, avec un « 3 » contaminant venu de la colonne 2021. La boîte 26 contient séparément `305259732459`, mais chevauche la boîte 25. Score de la boîte erronée : environ 0,999.
- Page 1, créances clientèle : l'image montre `402 567 669 124` et `395 861 521 329` ; une seule boîte 33 donne `402567669124395861521329`. Total actif : même fusion en boîte 75, malgré un score proche de 0,999. Ces quatre cellules ne sont pas automatiquement séparées.
- Page 4 : PNB et résultat net sont correctement reproduits pour les deux années dans cet échantillon ; le coût du risque négatif 2020 et positif 2021 conserve ses signes. Cela ne valide pas le reste de la page ni les valeurs financières dans SIGMA.

## Aide de revue géométrique

La commande suivante, hors ligne et sans dépendance OCR supplémentaire, lit le JSON de la page 1 déjà produite ; la frontière approximative `1290` a été relevée manuellement sur l'image 200 DPI, pas inférée par l'outil :

```sh
python -m sigma_documents.ocr_column_warnings .sigma-data/ocr-boa-2021/p1.json --boundary 1290 > .sigma-data/ocr-boa-2021/alertes-p1.json
```

Elle signale les boîtes d'apparence numérique dont le rectangle englobant traverse la frontière, et les paires numériques dont les rectangles se chevauchent. Dans cet essai : boîtes 25, 33, 71, 75 franchissant la frontière et paire 25–26 en chevauchement. La boîte 71 paraît correcte à la lecture et ne dépasse la frontière choisie que d'environ un pixel : **faux positif possible**. Page 4, frontière approximative 1081, boîtes 46, 85 et 93 signalées, elles aussi proches de la frontière. L'outil ne découpe ni ne corrige les nombres, n'attribue aucune année et n'enregistre aucune observation ; il limite la sortie des chevauchements à 10 000 paires et indique explicitement la troncature. Les rectangles peuvent dépasser le texte et la frontière peut être mal placée. Les dates et boîtes non numériques sont ignorées ; d'autres erreurs de lecture ou cellules manquantes restent possibles sans alerte. Il faut toujours revoir l'image originale et documenter unité, source, identité et période.

Les sorties locales OCR et alertes, ainsi que le registre expérimental, restent sous `.sigma-data/ocr-boa-2021/` ignoré par Git. Les PNG sont liés au JSON par empreinte SHA-256. L'essai ne démontre ni couverture des 49 sociétés, ni accès au PDF BOA Bénin 2025, ni capacité de traitement sans revue humaine.

**Suite :** la [revue du passif page 2](revue-copies-bidc-boa-2026-12.md) ajoute dix cellules et documente trois nouvelles fusions OCR. Le PDF demeure une copie tierce non authentifiée.
