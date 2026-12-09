# Trois émetteurs supplémentaires : pilote transversal et exception CIE

## Résultat opérationnel

Trois fiches supplémentaires, 2024–2025, à partir des rendus de documents BRVM et du texte tiers du même document : [SERVAIR Abidjan](fiche-exploratoire-servair-abidjan.md), [Compagnie Ivoirienne d’Électricité (CIE)](fiche-exploratoire-cie-ci.md), [TotalEnergies Marketing Côte d’Ivoire](fiche-exploratoire-totalenergies-ci.md). Il y a **quatre séries séparées** car la CIE a des états personnels SYSCOHADA et consolidés IFRS. Le jeu contient **61 cellules numériques candidates** sur 62 positions pour les indicateurs retenus ; le résultat net consolidé 2025 de la CIE reste indisponible pour cause d'écart apparent. Ce n'est ni une mesure de couverture des besoins complets, ni 61 vérifications.

Les dates, unités, normes et périmètres sont ceux indiqués dans les documents tels que rendus. Les PDF n'ont pas été archivés ni contrôlés visuellement ; les deux rendus ne sont pas des sources financières indépendantes. Toutes les cellules restent **candidates non vérifiées**. Certaines unités du CSV tiers sont déduites, même quand les tableaux rendus indiquent explicitement des millions de FCFA. Un éventuel contrôle `concordant` du tiers ne valide pas SIGMA. Ces fiches expérimentales ne contiennent ni cours ni dividendes et ne constituent pas des recommandations.

Les sources : [SERVAIR](https://www.brvm.org/sites/default/files/20260427_-_etats_financiers_ifrs_-_exercice_2025_-_servair_abidjan_ci.pdf), [CIE](https://www.brvm.org/sites/default/files/20260520_-_etats_financiers_syscohada_et_ifrs_-_exercice_2025_-_cie_ci.pdf), [TotalEnergies CI](https://www.brvm.org/sites/default/files/20260331_-_etats_financiers_syscohada_-_exercice_2025_-_totalenergies_marketing_ci.pdf). Les états SERVAIR et TotalEnergies sont provisoires dans le rendu ; le statut actuel d'approbation reste à vérifier.

## CIE : même URL ne signifie pas même périmètre

En millions FCFA, pour 2025, le rendu et le texte tiers distinguent au moins :

| Section | Actif total | Autre exemple | Attention |
|---|---:|---|---|
| États personnels SYSCOHADA | 2 018 446 | CA 302 320 ; résultat 13 127 | Actif incluant une ligne « opérations actifs du secteur » gérée pour l'autorité concédante. |
| Tableau des actifs gérés pour l'autorité concédante | 1 469 825 | Trésorerie actif 157 261 | Partie détaillée de l'activité du secteur, pas le total actif général CIE. |
| États consolidés IFRS | 579 552 | Produits des activités ordinaires 306 786 | Périmètre différent ; résultat consolidé 2025 suspendu ci-dessous. |

Dans les **8 lignes CIE 2025** du CSV tiers, les valeurs `total_bilan=1 469 825` et `tresorerie_actif=157 261` proviennent du tableau de l'autorité concédante selon le texte tiers (page 2) et non du total général et de la trésorerie des états personnels (page 1). Le CSV ne précise pas cette distinction dans ses noms génériques. Quatre autres lignes pointent vers des éléments personnels SYSCOHADA et deux vers des lignes IFRS consolidées (capitaux propres **part groupe**, dette financière **courante**), selon leurs libellés et pages. Une paire CA/résultat et une URL uniques ne garantissent donc pas un bilan homogène ; même un montant correctement retranscrit peut être trompeur si son périmètre est perdu. Ces conclusions restent à vérifier sur l'original. Aucun remplacement automatique du CSV n'est effectué.

Le compte de résultat et le tableau de flux consolidés rendus indiquent **13 121**, contre **13 109** dans l'état des autres éléments du résultat global ; l'extraction web et le texte tiers montrent tous deux cet écart apparent. La cause peut venir du document ou de sa lecture. La fiche laisse donc le résultat consolidé 2025 indisponible et n'en calcule pas la marge, tout en conservant les autres candidats. De plus, le bilan consolidé affiche une trésorerie et équivalents de 190 158 alors que les flux affichent une trésorerie de clôture de 32 512 ; définitions et rapprochement inconnus. Aucune conclusion sur l'erreur ou la liquidité ne peut être tirée sans revue.

La première page comporte des tableaux juxtaposés : le lecteur web et le texte tiers attribuent des montants différents aux flux personnels. Par exemple, le lecteur web place **15 043** sur le flux opérationnel, tandis que le texte tiers place **43 912** sur cette ligne et **15 043** sur la variation de BFR. Les flux personnels restent indisponibles jusqu'à examen de l'image originale, malgré une arithmétique cohérente dans le texte tiers. C'est une erreur de lecture possible, pas une preuve de la bonne valeur.

## Suivi de collecte et garde-fou

La file `annual_work_queue` signale désormais la présence explicite d'**IFRS et SYSCOHADA** dans un titre ou une URL, sans attribuer de norme à des cellules ni choisir de document. Dans le même instantané tiers pour 2025, cette règle fait remonter **un groupe CIE** : la revue des alertes passe de 5 à 6 groupes, les préparations extraction de 45 à 44, sur 73 groupes au total. Ce filtre n'identifie pas tous les multi-périmètres et une absence d'alerte ne valide rien ; il ne modifie pas le registre. L'alerte concerne une revue documentaire, pas un blocage de toutes les données de la société.

Pour reproductibilité : textes tiers archivés hors Git au commit `5137d388a606af9aa7c3eb102e6cc415b6dfd9b8` avec manifestes SERVAIR `884a6f46f362dc79f4cb80663f81a2d142059a4b23654132a62e32a20893995d`, CIE `71e08eb912d007bbe2cb1dac0db2aadfe1248316ccaadbab01c62133f75ac6c9` et TotalEnergies CI `d5bf624cca3d41bbfd63ef5449f15e5a2f380fdccb93a41fff4c63d66a506158`. Empreintes des textes respectivement `51cf1dbf77259b789ede37cd9bf9e478565328a3b12a13fca661320807807703`, `1ebc8db5d6894b1b28e6fc1e7779f38577c7cb7b6df4f0cf0d8277f2b9c26347` et `85f2ed27d4e5e597055e794649e168518f218050830c9c281ff2dec12d05007b`. Les droits de réutilisation restent à établir.

Les fiches sont reconstruites à partir de `docs/recherche/donnees/pilote-transversal-servair-cie-total.json`, sans accès réseau. Par exemple :

```sh
python -m sigma_documents.manual_sample --data docs/recherche/donnees/pilote-transversal-servair-cie-total.json --issuer cie-ci
python -m sigma_documents.annual_work_queue --directory .sigma-data/coverage-source --year 2025
```

Les tests couvrent la conservation des deux séries, l'absence de la cellule litigieuse, l'indépendance des cellules manquantes et l'alerte multi-référentiel. Prochaine étape : acquérir légalement les originaux et contrôler visuellement ces cellules, tout en poursuivant la recherche des rapports manquants pour le reste du catalogue ; pas de demande de document à l'utilisateur.
