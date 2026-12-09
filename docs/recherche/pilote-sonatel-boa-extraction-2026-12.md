# Pilote de données : Sonatel et BOA Bénin

**Candidats exploratoires, pas des données validées ou utilisables pour investir.** Les PDF n'ont pas été archivés ni contrôlés visuellement. Les rendus textuels peuvent déplacer des colonnes, perdre des caractères ou altérer les signes. Les droits d'archivage et de réutilisation restent à établir ; ces données ne sont pas importées en production.

## Sonatel : sélection explicite de 32 cellules

Un [texte tiers Sonatel 2025](https://github.com/DylaneTrader/Scraper-BRVM/blob/5137d388a606af9aa7c3eb102e6cc415b6dfd9b8/data/rapports_societes/textes/SNTS_sn/20260216_-_etats_financiers_2025_et_attestation_des_cac_-_sonatel_sn.txt), associé au [PDF BRVM déclaré](https://www.brvm.org/sites/default/files/20260216_-_etats_financiers_2025_et_attestation_des_cac_-_sonatel_sn.pdf), a été archivé localement et contrôlé par empreinte : SHA-256 `dcd1e2ba4b5d61532450163307ce37f16cabc5e36ec4eb0ace5cf2b8dad71eb9`. Il ne s'agit pas du PDF. L'horloge du sandbox diffère de la date de référence ; ne pas utiliser son horodatage comme preuve de disponibilité historique.

L'extraction de **16 lignes × 2 années** a nécessité une sélection manuelle explicite de chaque fragment 2025 et 2024 : l'espacement du texte coupe les nombres en groupes irréguliers. L'outil vérifie la page du texte tiers, l'en-tête et la reconstruction de chaque ligne entière. Il ne devine pas la séparation des colonnes. Une ligne incertaine devient indisponible sans empêcher les autres ; ces contrôles ne prouvent pas qu'une séparation choisie est celle du PDF.

Les résultats ci-dessous sont des **candidats**, en millions FCFA selon les en-têtes du texte, sur le périmètre **consolidé groupe** déclaré ; les soldes sont à la clôture, les autres montants couvrent l'exercice. Les numéros de pages sont ceux du texte tiers, non vérifiés sur le PDF.

| Indicateur | 2024 | 2025 | Page texte |
|---|---:|---:|---:|
| Chiffre d'affaires | 1 776 443 | 1 923 122 | 20 |
| Résultat d'exploitation | 619 523 | 669 792 | 20 |
| Résultat net de l'ensemble consolidé | 393 662 | 413 588 | 20 |
| Résultat net attribuable à la maison mère | 328 750 | 341 963 | 20 |
| Résultat net des participations sans contrôle | 64 911 | 71 625 | 20 |
| Stocks | 25 321 | 26 127 | 22 |
| Créances clients | 245 489 | 243 228 | 22 |
| Disponibilités et quasi-disponibilités | 460 360 | 536 105 | 22 |
| Total actif | 3 105 287 | 3 270 175 | 22 |
| Capitaux propres attribuables à la mère | 1 050 347 | 1 160 715 | 23 |
| Capitaux propres totaux | 1 274 638 | 1 399 263 | 23 |
| Total passif et capitaux propres | 3 105 287 | 3 270 175 | 23 |
| Flux de trésorerie des activités d'exploitation | 659 991 | 681 606 | 24 |
| Acquisitions d'immobilisations corporelles et incorporelles | −300 900 | −289 218 | 24 |
| Flux de trésorerie de financement | −196 947 | −297 966 | 25 |
| Variation nette de trésorerie | 60 336 | 75 744 | 25 |

Vérifications indicatives : actif = passif et capitaux propres pour les deux années ; le résultat net total 2025 est égal à la somme part mère + minoritaires, avec un écart de **1 million** en 2024. La trésorerie de clôture 2025 moins celle de 2024 vaut 75 745 millions, contre une variation nette affichée de 75 744 millions : écart de **1 million**. Causes non établies, arrondis possibles ; ces contrôles arithmétiques ne valident rien. La part de résultat attribuable à la mère n'est pas le résultat consolidé total.

Le rendu web du PDF présente des valeurs correspondantes mais provient du même document : ce n'est pas une preuve indépendante de leur exactitude. L'attestation incluse indique notamment que les notes annexes ne font pas partie des informations présentées ; ne pas confondre cette attestation avec une vérification SIGMA cellule par cellule.

### Un défaut réel dans les chiffres tiers

Comparaison exacte des candidats sélectionnés ci-dessus avec `chiffres.csv` du même dépôt et même PDF déclaré ; selon le tiers, `valeur` est convertie en millions FCFA :

| 2025, millions FCFA | Sélection de la ligne complète | CSV tiers | CSV moins sélection | Contrôle déclaré par le tiers |
|---|---:|---:|---:|---|
| Chiffre d'affaires | 1 923 122 | 1 923 000 | −122 | `concordant` |
| Résultat net consolidé | 413 588 | 413 000 | −588 | `concordant` |
| Total actif | 3 270 175 | 3 270 000 | −175 | `non_controle` |
| Capitaux propres part mère | 1 160 715 | 1 160 000 | −715 | `non_controle` |

Le texte source coupe par exemple les groupes numériques par des espaces multiples ; le CSV associe ces quatre lignes à une unité « milliards déduite ». L'écart est **compatible avec une perte de groupes de chiffres**, mais le mécanisme exact n'est pas établi ici. Les deux cellules marquées `concordant` ne sont pas exactes par rapport à cette sélection : un contrôle de tolérance tiers ne remplace ni lecture des colonnes ni validation. Les deux approches portent sur le même document, donc pas de vérification indépendante, et aucune valeur n'est corrigée automatiquement.

Les fichiers de sélection, résultats détaillés et comparaison sont dans `.sigma-data/`, ignoré par Git. Les reproduire sur cet espace :

```sh
python -m sigma_documents.sonatel_manual_cells \
  --manifest b1e13eedb33ab7779c983073d7e762f65cd4f869e6caf0259e74e8757cb8dd11 \
  --selections .sigma-data/sonatel-selections.json > .sigma-data/sonatel-2025-candidat.json
python -m sigma_documents.sonatel_candidate_comparison \
  --candidate .sigma-data/sonatel-2025-candidat.json \
  --chiffres .sigma-data/coverage-source/chiffres.csv > .sigma-data/sonatel-comparaison-candidats.json
```

Le manifeste fixe le commit tiers `5137d388a606af9aa7c3eb102e6cc415b6dfd9b8` et vérifie les octets à chaque lecture. Les sélections sont des entrées locales préparées pour ce texte, pas un extracteur universel ; en cas de modification du texte ou d'en-tête, l'outil refuse les lignes concernées. Le comparateur exige ticker, année, période, URL et libellé identiques ; les doublons sont refusés, pas résolus arbitrairement. Il compare des montants candidats, pas des sources indépendantes, et ne modifie pas les fiches.

## BOA Bénin : scan, premier relevé et contrôle ciblé

Le tiers signale que les [états 2025 BOA Bénin](https://www.brvm.org/sites/default/files/20260415_-_etats_financiers_-_exercice_2025_-_boa_bn.pdf) sont un scan de quatre pages sans texte exploitable dans son traitement ; aucune ligne BOA Bénin 2025 n'apparaît dans son fichier de chiffres. Le lecteur web restitue néanmoins des tableaux : il s'agit d'un **rendu de scan**, pas d'un PDF contrôlé visuellement ni d'une extraction OCR implémentée par SIGMA.

Dans ce rendu, les colonnes sont étiquetées 2024 puis 2025. Résultat net candidat 2025 : **20 107 229 743**, repris au passif et au compte de résultat. Un autre document, le [projet de résolutions de BOA Bénin](https://www.brvm.org/sites/default/files/20260415_-_projet_de_resolutions_-_assemblee_generale_ordinaire_-_boa_bn.pdf), indique le même bénéfice en **FCFA** ; c'est un recoupement documentaire, pas la preuve d'une adoption effective des résolutions ni une vérification visuelle du scan. Pour les autres lignes, l'unité des tableaux du rendu doit encore être confirmée sur l'original.

Le rendu donne aussi un PNB 2025 de **51 273 938 002** et 2024 de **46 526 723 396**, sans unité explicite détectée dans le texte consulté. L'addition des neuf lignes de produits et charges bancaires qui précèdent redonne exactement ces deux nombres, signes compris. Ce contrôle arithmétique détecte certains défauts, mais pas une colonne mal attribuée ou une unité erronée. La nature comptable, les droits et le PDF restent à vérifier ; pas de normalisation en millions par supposition.

## Suite utile

1. Vérifier visuellement les 32 cellules Sonatel et la position de leurs en-têtes dans un original accessible et autorisé ; examiner le signe et les éventuels arrondis.
2. Équiper le traitement de scan BOA d'OCR avec conservation d'image, coordonnées et révision manuelle, puis confirmer unité, référentiel, période et identité.
3. Étendre les tests de regroupement des chiffres et la distinction part mère / résultat total aux autres formats ; ne jamais promouvoir `concordant` du tiers au rang de validation SIGMA.
