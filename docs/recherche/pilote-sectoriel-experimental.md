# Pilote sectoriel : méthodes et limites

État : **expérimental**, à ne pas utiliser pour investir. Le CDC (p. 8, 10, 22–23,
27) exige des méthodes sectorielles distinctes et des cas banque/industrie ; ses
formules sont un point de départ, pas une validation financière. Ce document décrit
une première vérification technique, **pas le moteur D1, D2 ou D3**.

## Sources candidates et droits

Deux pages officielles ont été consultées pour repérer des publications :

- [BIIC Bénin — rapport annuel et états financiers IFRS 2025](https://www.brvm.org/fr/biic-bn-rapport-dactivites-annuel-et-etats-financiers-ifrs-exercice-2025) :
  la page indique un document, une date de publication et une période. Cela ne
  confirme pas le périmètre ou la définition de ses indicateurs.
- [SICABLE — liste de rapports](https://www.brvm.org/fr/rapports-societe-cotes/sicable) :
  elle distingue notamment deux publications 2025 présentées sous IFRS et sous
  SYSCOHADA. Ces documents ne doivent pas être fusionnés par nom de rubrique.

La [page des mentions légales BRVM](https://www.brvm.org/fr/node/405) évoque une
restriction sur la reproduction et l'exploitation. Les droits de collecte automatisée,
conservation, traitement, affichage et redistribution ne sont pas encore établis ;
aucune autorisation ni aucun tarif n'a été obtenu. **Aucun PDF ou chiffre réel n'a
été importé, testé ou commité pour ce pilote.** Les exemples et tests sont synthétiques.
Consulter un spécialiste pour les conditions applicables, et choisir un accès autorisé.

## Deux formules candidates indépendantes

| Identifiant expérimental | Profil déclaré | Opération et limites |
|---|---|---|
| `marge_nette_experimentale_v1` | `non_financiere` | Résultat net déclaré / chiffre d'affaires déclaré. Un résultat négatif est possible ; chiffre d'affaires nul ou négatif refusé dans ce pilote. Résultat net, périmètre et définition du chiffre d'affaires restent à valider. |
| `coefficient_exploitation_experimental_v1` | `banque` | Charges d'exploitation déclarées / produit net bancaire déclaré ; charges demandées en montant positif et dénominateur strictement positif. Composition, signes et exclusions doivent être spécifiés pour chaque référentiel avant usage. |

Le profil et les rôles numérateur/dénominateur sont **déclarés par l'utilisateur** ;
le code ne sait pas vérifier que la banque, l'étiquette, les charges, le résultat,
le chiffre d'affaires ou le PNB sont économiquement corrects. Il ne valide ni
reclassements, revenus exceptionnels, normes comptables, devise ou multiplicateurs.
Aucun seuil, comparaison inter-entreprises, classement, score ni interprétation
favorable/défavorable n'est produit. Les méthodes doivent être revues et validées
sur des données réelles autorisées par une personne compétente avant usage financier.

## Garde-fous du prototype

Le calcul non persistant est exécuté depuis une lecture SQLite cohérente et exige :

1. deux observations et normalisations distinctes, reliées à la **même version
   candidate d'émetteur** ; les liens invalidés et les chaînes corrompues sont refusés ;
2. la même version de document pour les deux observations ; les deux originaux
   (identité et observation) doivent être lisibles et intacts au moment du contrôle ;
3. une seule normalisation pour chaque observation ; plusieurs interprétations
   bloquent ce pilote, faute de mécanisme de résolution humaine ;
4. des chaînes textuelles d'unité, période et périmètre toutes présentes et identiques,
   tirées des citations. Une égalité textuelle **ne prouve pas** une égalité réelle ;
5. les profils et méthodes explicitement choisis et les contraintes de signe ci-dessus.

Aucune correspondance économique n'est inférée à partir du libellé. Le calcul utilise
des fractions exactes, sans flottant, puis un pourcentage arrondi à deux décimales
selon `demi_pair`. Le ratio exact et les références, citations et empreintes sont
restitués. Les originaux et la base ne sont pas un instantané atomique commun si un
programme externe modifie les fichiers. Un rapport obtenu reste un **instantané** ;
une invalidation ou modification après lecture n'est pas reflétée rétroactivement.
Le prototype n'enregistre aucun rapport ni validation et n'empêche pas une entrée
mal attribuée ou frauduleuse. L'historique des rapports et l'admissibilité restent à
concevoir. Aucun résultat ne doit être utilisé pour une décision d'investissement.

Un [test sur tableau synthétique](preparation-donnees-reelles-2026-12.md#limite-démontrée-par-un-test-synthétique)
montre qu’une valeur de la mauvaise année peut passer malgré une période textuelle
identique. Le prototype ne détecte pas cette erreur de colonne.

## Tester localement avec un registre synthétique uniquement

Après création de deux liens et normalisations du registre synthétique, passer leurs
identifiants exacts (les caractères ci-dessous sont des indications, pas des valeurs) :

```sh
python -m sigma_documents.sector_pilot --storage CHEMIN_REGISTRE_SYNTHETIQUE \
  --profile banque --method coefficient_exploitation_experimental_v1 \
  --numerator-link LIEN_CHARGES --numerator-normalization NORMALISATION_CHARGES \
  --denominator-link LIEN_PNB --denominator-normalization NORMALISATION_PNB
```

Pour l'autre exemple : `--profile non_financiere --method marge_nette_experimentale_v1`,
avec des liens résultat net et chiffre d'affaires. La commande ouvre la base en lecture
seule, ne migre pas de schéma ancien et ne l'enregistre pas. Le JSON contient les
citations, potentiellement sensibles si utilisé avec des données privées : ne pas le
publier et protéger toute redirection. Les tests automatisés ne sont pas des tests
comptables sur une vraie banque et ne prouvent aucune rentabilité ni conformité.

## Étapes nécessaires avant emploi sur données autorisées

Clarifier les droits ; obtenir les sources nécessaires hors dépôt public ; préciser
les définitions bancaires et non financières avec un expert ; construire des jeux de
référence réels et leurs corrections ; gérer différences d'unités et de périmètres,
annotations et qualifications humaines ; tester périodes, retraitements et normes ;
puis rendre les résultats utilisables uniquement selon des critères explicites.
