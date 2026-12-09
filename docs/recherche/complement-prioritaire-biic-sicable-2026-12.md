# Complément ciblé BIIC et SICABLE : risque, dette et investissements

Les deux [fiches exploratoires BIIC](fiche-exploratoire-biic.md) et [SICABLE](fiche-exploratoire-sicable.md) sont enrichies à partir de relevés manuels et restent **candidates, non vérifiées et non utilisables pour investir**. Le lecteur web donne du texte de PDF ; aucun des deux PDF originaux n'a été archivé ni contrôlé visuellement. Le rapprochement avec un texte tiers du même document n'est pas une source indépendante. Pas d'import au registre, pas de données de marché ni de dividendes.

## BIIC : postes demandés

La source est le [rapport IFRS 2025 publié par la BRVM](https://www.brvm.org/sites/default/files/20260619_-_rapport_dactivites_annuel_et_etats_financiers_ifrs_-_exercice_2025_-_biic.pdf), comparatif 2024 retraité ; périmètre à confirmer. Les annexes rendues par le lecteur web déclarent l'unité millions FCFA et les colonnes 2025 puis 2024. Le texte tiers archivé de ce document contient les commentaires mais **pas les tableaux d'annexes**, donc ne les valide pas. En plus du PNB, des frais, du résultat, des crédits et des dépôts déjà présents, les fiches ajoutent :

| Poste | Type | 2024 retraité | 2025 | Source dans le rendu |
|---|---|---:|---:|---|
| Coût du risque, signe comptable | Flux annuel | −198 | +5 075 | Compte de résultat, annexe |
| Provisions au passif | Solde | 3 454 | 2 360 | Situation financière, annexe |
| Capitaux propres totaux | Solde | 114 620 | 135 118 | Situation financière, annexe |
| Total actif | Solde | 1 516 850 | 1 844 600 | Situation financière, annexe |
| Trésorerie et équivalents | Solde | 30 060 | 41 067 | Situation financière, annexe |

Le poste de provisions au passif n'est pas assimilé aux pertes attendues IFRS 9. Le commentaire du rapport indique par ailleurs solvabilité totale 2025 **19,64 %**, actifs liquides nets / ressources courtes **11,03 %** en 2025 contre **12,35 %** en 2024 ; ce sont des indicateurs **déclarés et non reconstitués**, à ne pas confondre avec le rapport crédits nets/dépôts, ni considérer automatiquement comme ratios réglementaires. Leurs définitions, dates et statut doivent être vérifiés sur les documents et textes applicables.

### Exception isolée : composition du PNB

Sur la page physique 9 du texte tiers, le commentaire cite pour 2025 une marge nette d'intérêts de **40,1 milliards FCFA** et des commissions nettes de **11,3 milliards**. Le rendu web des annexes du même rapport donne respectivement **40 814** et **10 587 millions FCFA**, soit 40,814 et 10,587 milliards. À un chiffre après la virgule, cela ferait 40,8 et 10,6 : l'écart apparent excède un simple arrondi à 0,1 milliard. Vérifier visuellement les deux parties et leurs définitions avant de conclure à une erreur du rapport ; le lecteur web pourrait lui-même se tromper. Les composantes contradictoires ne sont pas intégrées à la fiche, mais le PNB et les autres postes restent candidats et visibles. L'autre écart déjà constaté sur le coefficient d'exploitation 2024 reste ouvert.

## SICABLE : dette et investissements

Dans le [rendu des états IFRS provisoires 2025](https://www.brvm.org/sites/default/files/20260311_-_etats_financiers_ifrs_-_exercice_2025_-_sicable_ci.pdf), unité **milliers FCFA**, les nouveaux postes sont :

| Poste | Type | 2024 | 2025 |
|---|---|---:|---:|
| Dettes financières et ressources assimilées | Solde au 31 décembre | 427 574 | 417 601 |
| Décaissements liés aux acquisitions corporelles | Flux annuel | −203 616 | −156 847 |
| Flux des activités d'investissement | Flux annuel | −196 116 | −163 044 |

Le flux d'investissement comprend d'autres mouvements que les acquisitions corporelles. La dette retenue n'est pas nécessairement exhaustive. Le [sous-total du financement a une anomalie de signe](pilote-identite-et-financement-2026-12.md) et n'est pas ajouté à la fiche : ceci ne bloque pas les autres postes. Les résultats provisoires publiés et les comparatifs IFRS ne sont pas mélangés aux états SYSCOHADA.

## Utilisation et contrôles

Jeu `docs/recherche/donnees/echantillon-biic-sicable.json`, identifiant v3. Recréer les fiches avec :

```sh
python -m sigma_documents.manual_sample --data docs/recherche/donnees/echantillon-biic-sicable.json --issuer biic-benin
python -m sigma_documents.manual_sample --data docs/recherche/donnees/echantillon-biic-sicable.json --issuer sicable-ci
```

Les soldes sont datés au 31 décembre ; les flux couvrent l'exercice. Une cellule absente n'empêche pas l'affichage des autres ; les bases négatives ne donnent pas de pourcentage d'évolution. Étape suivante : obtenir légalement les originaux, vérifier identité, colonne, unités et signes sur les pages, puis traiter chaque exception documentée. Ces fiches ne constituent pas une couverture vérifiée des sociétés BRVM.
