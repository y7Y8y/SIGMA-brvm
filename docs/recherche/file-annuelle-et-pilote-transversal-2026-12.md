# File annuelle et pilotes Sonatel / BOA Bénin

## Organisation concrète de la collecte

Un outil construit une file locale à partir du [catalogue tiers déjà audité](couverture-candidate-2025-2026-12.md), sans télécharger de document ni importer de chiffres. Il conserve toutes les variantes documentaires : un document IFRS et un document SYSCOHADA ne sont pas fusionnés et aucun n'est automatiquement préféré.

```bash
python -m sigma_documents.annual_work_queue \
  --directory .sigma-data/coverage-source --year 2025 \
  > .sigma-data/coverage-source/annual-work-queue-2025.json
```

Les deux CSV sont identifiés par leur SHA-256 dans le JSON. Celui-ci est ignoré par Git : licence du catalogue et droits des documents non établis. L'outil s'applique à tout exercice donné ; il ne requiert pas `chiffres.csv` et ne publie aucune valeur financière.

### Résultat sur l'instantané du tiers

| File de revue annuelle 2025 | Nombre de groupes ticker–URL |
|---|---:|
| Revue d'une alerte détectée | 6 |
| Vérifier accès / traitement faute d'entrée de traitement correspondante | 7 |
| Préparer extraction texte et revue visuelle, nature déclarée texte | 44 |
| Préparer OCR et revue visuelle, nature déclarée scan | 16 |
| **Total** | **73** |

Ces catégories décrivent une **proposition technique**, pas l'existence réelle d'un original accessible ni sa qualité : nature et période sont celles du tiers. Un document étiqueté « texte » peut nécessiter OCR ou correction, et un scan peut bénéficier d'un autre rendu. Les 73 groupes concernent 44 des **49 tickers historiques du catalogue**, et non 49 sociétés cotées aujourd'hui. Les 5 tickers sans entrée annuelle 2025 dans ce catalogue sont placés séparément en recherche : cela ne démontre pas qu'aucun document n'existe ailleurs.

Le regroupement exige un même ticker, une même année, une même période et une URL identique pour rapprocher catalogue et traitement ; les doublons, plusieurs tickers pour une même URL, URL invalides et divergences de métadonnées demandent une revue. Une mention d'annulation/remplacement est signalée, mais l'outil ne désigne pas automatiquement la bonne version et ne supprime pas la précédente. Un contrôle supplémentaire signale **9 écarts potentiels sur toutes les années** entre l'exercice déclaré et un motif `exercice_YYYY` dans le nom du fichier ; le nom n'est qu'un indice, pas une preuve de période. Une alerte qui concerne l'exercice demandé passe en revue prioritaire. Une mention conjointe IFRS et SYSCOHADA dans le titre ou l’URL génère désormais une alerte de revue supplémentaire : cas CIE, voir [le pilote transversal](pilote-trois-emetteurs-cie-2026-12.md). Le même document peut contenir plusieurs périmètres même sans cette mention. Aucune absence d'alerte ne valide le document, son identité ou ses droits. Les règles d'identité sont limitées au cas connu BIIC/BIDC.

La file ne constitue pas une liste boursière, une couverture de fiches, ni un système complet de quarantaine. Elle n'écrit pas dans le registre, n'assigne pas de secteur et ne résout ni périmètre ni normes. Une confirmation sur originaux reste obligatoire.

## Deux recherches qui changent la priorisation

### SICOR : un nom de fichier trompeur, pas un rapport 2025 identifié

Parmi les cinq tickers sans entrée annuelle 2025, `SICC.ci` a dans le catalogue un [document dont le nom de fichier mentionne 2025](https://www.brvm.org/sites/default/files/20260612_-_rapport_dactivites_annuel_et_etats_financiers_-_exercice_2025_-_sicor_ci.pdf), mais l'[intitulé de la page BRVM](https://www.brvm.org/fr/sicor-ci-rapport-dactivites-annuel-et-etats-financiers-exercice-2024) dit **exercice 2024**. Le rendu textuel de la couverture et du rapport de gestion dit aussi **2024**. Le catalogue le classe en 2024 : il ne faut donc pas requalifier automatiquement ce rapport en 2025 d'après le nom de fichier. La rubrique « période » de la page indique 2025, ce qui ajoute une contradiction de métadonnées. Statut : rapport 2024 probable d'après le texte, identité et période à confirmer sur l'original ; pas de conclusion générale sur la disponibilité de 2025 ailleurs.

### MOVIS : l'univers historique contient une radiation

Le rendu de l'[avis BRVM n°142-2025](https://www.brvm.org/sites/default/files/20250625_-_avis_ndeg142_brvmdg_-_radiation_movis_ci_1.pdf) annonce que MOVIS CI (`SVOC`) sera radiée le 26 juin 2025 à l'issue de la séance. Sa présence parmi les 49 tickers historiques ne justifie donc pas de la traiter comme une société actuellement cotée : vérifier les dates effectives dans un référentiel de cotation daté. Cela illustre pourquoi le dénominateur de 49 ne peut pas être présenté comme une liste actuelle des sociétés. La file générique conserve néanmoins le ticker historique et ne modifie pas automatiquement son statut.

## Extension du pilote à deux profils

### BOA Bénin : banque, document déclaré scan

Le catalogue tiers classe les [états annuels 2025 BOA Bénin](https://www.brvm.org/sites/default/files/20260415_-_etats_financiers_-_exercice_2025_-_boa_bn.pdf) comme scan ; le lecteur web restitue néanmoins des tableaux, avec des colonnes 2024 à gauche et 2025 à droite. Le texte mentionne Bénin et BANK OF AFRICA BENIN. Il donne des pistes pour PNB, coût du risque, résultat, créances et dépôts, mais la qualité du rendu, l'unité des montants et le référentiel précis doivent être vérifiés sur le PDF. Ne pas déduire une anomalie de crédit ou un ratio prudentiel de cette seule lecture.

Autre piège : la [page de communication financière de BOA Bénin](https://www.boabenin.com/institutionnels/communication-financiere/) lie un [« rapport annuel 2025 »](https://www.boabenin.com/wp-content/uploads/2026/08/BOA-RA-25_BN.pdf) dont le sommaire et le début portent sur **BOA Group / BOA West Africa**, avec plusieurs pays et des comptes consolidés ou sociaux d'autres entités. Le rattacher en bloc aux seuls comptes de BOA Bénin serait erroné ; rechercher explicitement les pages et le périmètre de la filiale avant toute extraction. L'accès du lecteur web à ce long document est limité aux 30 premières pages.

### Sonatel : non bancaire, périmètre consolidé et parts minoritaires

Le rendu des [états financiers et de l'attestation Sonatel 2025](https://www.brvm.org/sites/default/files/20260216_-_etats_financiers_2025_et_attestation_des_cac_-_sonatel_sn.pdf) présente un compte de résultat **consolidé** en millions FCFA. Pour 2025, il distingue notamment résultat net de l'ensemble consolidé **413 588**, attribuable aux propriétaires de la maison mère **341 963**, et attribuable aux participations ne donnant pas le contrôle **71 625**. La somme des deux derniers correspond au premier dans le rendu. Le [communiqué de Sonatel](https://sonatel.sn/resultats-consolides-du-groupe-sonatel-senegal-mali-guinee-guinee-bissau-sierra-leone-au-31-decembre-2025/) reprend un résultat net consolidé arrondi de 413,6 milliards ; ce n'est pas une validation indépendante des cellules et ce n'est pas le résultat part du groupe.

Le lecteur web sépare visuellement certaines étiquettes de leurs colonnes ; l'original et les pages sont à contrôler. Le périmètre consolidé ne doit pas être confondu avec les comptes sociaux de Sonatel Sénégal ; l'EBITDAAL et le CAPEX définis par la société ne sont pas nécessairement interchangeables avec d'autres flux comptables.

## Suite à exécuter

1. Définir le référentiel de cotation officiel daté et les exceptions historiques, notamment MOVIS, sans effacer le passé.
2. Pour BIIC, SICABLE, BOA Bénin et Sonatel : obtenir et archiver légalement les PDF, contrôler identité, page, période, unité et périmètre ; lever les divergences par cellule.
3. Pour les cinq absents et les documents à alerte : chercher d'autres sources et versions, sans inférer une indisponibilité générale. Conserver les valeurs non vérifiées hors production.
4. Mesurer par lot les documents effectivement obtenus, les cellules vérifiées et les exceptions ; ne jamais compter l'étiquette d'un fichier comme une validation.
