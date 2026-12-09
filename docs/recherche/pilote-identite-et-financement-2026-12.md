# Pilote BIIC/SICABLE : contrôle d'identité et anomalie de financement

**État : recherche exploratoire, aucune cellule validée.** Les pages BRVM et le rendu textuel de PDF sont consultables avec le lecteur web, mais les fichiers PDF originaux ne sont pas archivés dans SIGMA et leur mise en page n'a pas été contrôlée visuellement. Les droits d'archivage et de réutilisation ne sont pas établis. Aucun chiffre ici ne doit servir à une décision d'investissement.

## 1. BIIC / BIDC : l'erreur remonte aussi à la page BRVM

La [page BRVM des rapports BIIC](https://www.brvm.org/fr/rapports-societe-cotes/biic) présente une entrée intitulée « BANQUE INTERNATIONALE POUR L'INDUSTRIE ET LE COMMERCE DU BENIN : Etats financiers - Exercice 2024 » qui pointe vers le [PDF `...2024_-_bidc.pdf`](https://www.brvm.org/sites/default/files/20250627_-_etats_financiers_-_exercice_2024_-_bidc.pdf). Or le rendu de ce document identifie **ECOWAS Bank for Investment and Development**, Lomé, et présente ses tableaux en UA : ce n'est pas BIIC. La même page propose séparément un [PDF `...2024_-_biic_bn.pdf`](https://www.brvm.org/sites/default/files/20250626_-_etats_financiers_-_exercice_2024_-_biic_bn.pdf), dont le rendu indique « ETABLISSEMENT : BIIC » et des montants en millions de FCFA.

C'est un élément nouveau par rapport au [suivi précédent](suivi-autonome-2026-12.md) : **le lien et l'intitulé contradictoires existent aussi sur la page officielle**, et pas seulement dans le dépôt tiers. Il est plausible que celui-ci ait reproduit ce lien mais l'origine et la chronologie exactes ne sont pas établies. Une source officielle peut donc contenir un lien mal associé ; le nom du fichier seul n'est pas non plus une preuve d'identité. L'identité du contenu, le pays, les dates et les unités doivent être confrontés à l'original, sans rattacher automatiquement le PDF incriminé à un autre émetteur coté.

La ligne correspondante figure dans le catalogue tiers fixé au commit `5137d388a606af9aa7c3eb102e6cc415b6dfd9b8` : ligne CSV 94, ticker déclaré `BICB.bj`. Le fichier `documents.csv` a une entrée pour cette URL, mais `chiffres.csv` n'en contient aucune à cet instantané. Aucun lien ou chiffre réel n'a été importé, supprimé ou invalidé dans SIGMA à cette étape.

### Petit contrôle automatisé, volontairement limité

```bash
python -m sigma_documents.identity_probe --catalogue .sigma-data/coverage-source/catalogue.csv > .sigma-data/coverage-source/identity-probe.json
```

Sur les 3 633 lignes de cet instantané, **une alerte** est produite : `BICB.bj` et jeton `bidc` dans le nom de fichier URL. C'est une aide ciblée à la revue, **pas une quarantaine automatique** : elle ne détecte que les jetons `BIDC` ou `EBID` dans le titre ou le nom de fichier d'une ligne `BICB.bj`. Elle ne lit pas le PDF, ne valide jamais les autres lignes et peut produire des faux positifs. Les résultats restent en stockage local ignoré ; ils ne modifient ni le registre ni la couverture. Empreinte du catalogue : `5adb4e0a1fbb1f2fb2466a43e6aedc2beaf343bd5ffa91bd11c60e97af91d888`.

## 2. SICABLE : l'incohérence de signe se répète sur sept années

Dans le rendu textuel des [états IFRS 2025 SICABLE](https://www.brvm.org/sites/default/files/20260311_-_etats_financiers_ifrs_-_exercice_2025_-_sicable_ci.pdf), les remboursements sont affichés entre parenthèses tandis que le sous-total financement par capitaux étrangers est positif de même montant. Le même motif apparaît sur chaque colonne 2019–2025. Le texte tiers archivé, déjà utilisé pour l'historique, permet maintenant de contrôler séparément les sous-totaux ; ce n'est **pas** une seconde source indépendante du PDF.

| Exercice présenté dans la publication 2025 | Remboursements | Autres dettes | Sous-total capitaux étrangers | Sous-total moins somme des deux lignes | Total financement moins ses deux sous-totaux |
|---|---:|---:|---:|---:|---:|
| 2019 | −17 770 | 0 | +17 770 | +35 540 | 0 |
| 2020 | −14 262 | 0 | +14 262 | +28 524 | −1 |
| 2021 | −14 053 | 0 | +14 053 | +28 106 | −1 |
| 2022 | −14 351 | 0 | +14 351 | +28 702 | 0 |
| 2023 | −17 414 | 0 | +17 414 | +34 828 | 0 |
| 2024 | −16 365 | 0 | +16 365 | +32 730 | 0 |
| 2025 | −15 254 | 0 | +15 254 | +30 508 | 0 |

Montants candidats en **milliers FCFA** ; les parenthèses sont interprétées comme des signes négatifs, conformément au rendu. Les écarts de −1 peuvent provenir d'arrondis mais leur cause n'est pas établie. Le total de financement suit le sous-total positif à 0 ou 1 millier près : un contrôle sur le seul total aurait donc pu manquer l'anomalie de détail. Nous ne savons pas si elle provient de la convention du tableau, du rendu ou d'une erreur de publication ; ne pas la corriger automatiquement.

### Comparaison indicative avec SYSCOHADA : ne pas mélanger les normes

Le rendu de la [publication SYSCOHADA 2025](https://www.brvm.org/sites/default/files/20260310_-_etats_financiers_syscohada_-_exercice_2025_-_sicable_ci.pdf) donne les flux en FCFA, donc convertis ci-dessous en milliers pour comparaison descriptive avec les valeurs IFRS arrondies. Il s'agit de documents et référentiels différents ; aucune conclusion sur l'origine de l'écart sans notes et vérification visuelle.

| 2025 | IFRS, milliers FCFA | SYSCOHADA, milliers FCFA (conversion) |
|---|---:|---:|
| Flux opérationnel | −819 664 | −804 410,373 |
| Flux de financement | −743 098 | −758 352 |
| Variation de trésorerie | −1 725 806 | −1 725 806,327 |

Les différences sur opérationnel et financement sont presque opposées, tandis que la variation est proche après conversion ; **cela ne résout pas** l'anomalie ni ne démontre une reclassification. Le SYSCOHADA indique zéro remboursement et zéro sous-total de financement par capitaux étrangers en 2025 et 2024, au lieu des montants IFRS ci-dessus. Les deux états ne peuvent pas être fusionnés sous une même étiquette.

Reproduction de la vérification sur le texte tiers déjà archivé hors Git :

```bash
python -m sigma_documents.sicable_financing_probe \
  --manifest 86954bcce1332545c4df70b3adb91a272751e4a69043a9c3e4373eaedbe36739 \
  > .sigma-data/sicable-financement-candidat.json
```

L'extraction refuse les années ambiguës et signale une ligne manquante sans masquer les autres contrôles. Elle ne lit pas le PDF original ; elle ne valide ni le signe ni la convention comptable.

## Étape suivante

Obtenir légalement et archiver les originaux dans un environnement autorisé, vérifier visuellement les colonnes et les notes, puis lever chaque anomalie avec preuve ou conserver le statut « à vérifier ». Pour BIIC, traiter séparément le bon document 2024 et le comparatif IFRS 2024 retraité de la publication 2025 ; pour SICABLE, ne pas confondre le projet de résolutions avec la preuve que l'AGO les a effectivement adoptées.
