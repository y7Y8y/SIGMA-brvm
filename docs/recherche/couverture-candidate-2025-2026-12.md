# Couverture candidate 2025 : diagnostic et plan d'industrialisation

## Décision

**Ne pas confondre les 49 tickers du catalogue tiers avec 49 sociétés couvertes.** Le catalogue indique des pistes documentaires, pas des fiches vérifiées. Priorité : faire passer un petit pilote transversal d'états annuels originaux à des données vérifiables, puis industrialiser par lots. Les anomalies d'une cellule doivent bloquer cette cellule, pas toute la fiche ; elles restent visibles, sans estimation inventée.

## Mesure reproductible

Source : [`DylaneTrader/Scraper-BRVM`](https://github.com/DylaneTrader/Scraper-BRVM), instantané Git `5137d388a606af9aa7c3eb102e6cc415b6dfd9b8`. Son catalogue n'est ni une liste officielle actuelle ni une preuve de droits de réutilisation. Les données ci-dessous sont des **déclarations du tiers**, ni des comptes validés ni une estimation de couverture effective de la BRVM. Une erreur réelle de rattachement BIDC/BIIC a déjà été constatée dans ce dépôt. Pas d'import des chiffres tiers en production.

| Étape pour l'exercice déclaré annuel 2025 (`periode=A`) | Résultat | Ce qui est effectivement mesuré |
|---|---:|---|
| Univers du catalogue, toutes années confondues | 49 tickers | Identifiants syntaxiquement reconnus, pas émetteurs vérifiés |
| Catalogue 2025 annuel | 44 tickers | Au moins une entrée, document non nécessairement récupéré |
| Fichier documents 2025 annuel | 43 tickers | Au moins une entrée de traitement déclarée, pas une validation |
| Chiffres 2025 annuels | 273 lignes, 30 tickers | Lignes déclarées, y compris valeur non disponible |
| Valeurs numériques finies avec URL HTTPS | 255 lignes, 28 tickers | Candidats bruts uniquement ; aucune confirmation du PDF ou de son unité |
| Résultat net et CA **ou** PNB, même URL | 18 tickers | Paire de candidats, sans validation de secteur, période réelle, colonne, norme ou périmètre |

Parmi les candidats numériques avec URL, on trouve un CA pour 16 tickers, un PNB pour 6 et un résultat net pour 22. Ces ensembles se chevauchent : pas d'addition, et CA ou PNB n'est pas automatiquement le revenu pertinent pour chaque secteur. Ces résultats ne sont **pas** des taux de couverture fiables. Les 30 tickers avec lignes incluent ceux dont toutes les valeurs sont vides ; les 28 exigent au moins une valeur finie et une URL HTTPS.

Les 65 lignes de documents 2025 déclarent 48 documents texte et 17 scans ; ce classement ne prouve pas la qualité d'extraction. Parmi les 273 lignes de chiffres, les contrôles tiers déclarent 175 `non_controle`, 55 `concordant`, 22 `colonne_supposee`, 12 `devise_etrangere`, 6 `unite_inconnue` et 3 `ecart`. Les 12 devises étrangères et 6 unités inconnues ont des valeurs converties vides. `concordant` est un contrôle tiers contre des fondamentaux Sikafinance, **pas** une validation SIGMA, ni forcément une source indépendante du document.

Les unités déclarées déduites représentent 206 lignes (82 millions, 76 FCFA, 40 milliards, 8 milliers) et 4 autres unités sont inférées par ordre de grandeur ; ce ne sont pas des preuves d'unité. Les montants en USD ne sont pas convertis ici. Aucune répétition du même indicateur sur la même URL n'apparaît en 2025 dans ces lignes ; 62 groupes ticker–indicateur numériques apparaissent sur plusieurs URL. Zéro conflit détecté *à URL et indicateur identiques* ne signifie pas absence d'écarts entre documents ou normes. Par exemple, SICABLE a des résultats candidats différents en IFRS et SYSCOHADA, et la ligne IFRS est signalée `ecart` par le tiers ; cela n'autorise aucune correction automatique. BIIC n'a pas de paire candidate 2025 dans ces CSV, malgré d'autres lectures exploratoires déjà documentées dans SIGMA.

Les deux tickers sans aucune ligne de chiffres dans l'ensemble de cet instantané sont `BOAN.ne` et `SICC.ci` : absence dans ce fichier seulement, pas preuve d'absence de documents ou de données ailleurs. Une ligne du catalogue, une URL ou un statut ne vérifie ni l'identité, ni les droits, ni le contenu du PDF.

### Reproduction locale

Les CSV et le JSON de sortie restent dans `.sigma-data/`, ignoré par Git : la licence du dépôt tiers et les droits sur les documents sous-jacents ne sont pas établis. L'outil n'accède pas au réseau et n'ingère rien dans le registre de production. Sous réserve d'accès et de droits applicables, les fichiers analysés ont été obtenus avec `gh` au commit ci-dessus :

```bash
set -o pipefail
mkdir -p .sigma-data/coverage-source
for name in catalogue documents chiffres; do
  gh api --method GET "repos/DylaneTrader/Scraper-BRVM/contents/data/rapports_societes/$name.csv" \
    -f ref=5137d388a606af9aa7c3eb102e6cc415b6dfd9b8 --jq .content | base64 -d > ".sigma-data/coverage-source/$name.csv"
done
python -m sigma_documents.coverage_audit --directory .sigma-data/coverage-source --year 2025 > .sigma-data/coverage-source/coverage-2025.json
```

Empreintes SHA-256 attendues :

- `catalogue.csv` : `5adb4e0a1fbb1f2fb2466a43e6aedc2beaf343bd5ffa91bd11c60e97af91d888`
- `documents.csv` : `6ec7090d35c4ca61dad53203327866bcc990ac55490c59edbe18dc1c9ee83434`
- `chiffres.csv` : `0e833134c492c4540d807c24ebe243081bc027ee4de76a015ff77f755852e26a`

Le JSON restitue les empreintes et des drapeaux techniques par ticker, sans montants ; ceux-ci ne doivent pas être interprétés comme des fiches. L'outil ne vérifie pas qu'une URL pointe vers un PDF, ni l'identité de son titulaire ; sa présence est une condition minimale de comptage seulement. `annual_documents_with_conflicting_values` porte sur des valeurs numériques distinctes d'un indicateur au sein d'une même URL, pas sur la réconciliation entre documents. Les lignes hors des tickers syntaxiquement reconnus du catalogue ne comptent pas dans les mesures annuelles. Tests synthétiques : `PYTHONPATH=/tmp/sigma-test-deps:$PWD python -m pytest -q tests/test_coverage_audit.py`.

## Plan d'action priorisé

1. **Identité et droits d'abord.** Constituer un référentiel émetteur/ticker à partir d'une liste officielle datée, avec historique des changements et preuves ; vérifier l'accès et les droits d'archivage/réutilisation des PDF et des extraits. Un lien suspect est quarantainé, pas automatiquement rattaché. Critère : chaque document accepté a un émetteur et une source confirmés ; BIDC ne peut pas entrer chez BIIC.
2. **Pilote annuel transversal, pas 49 fiches d'un coup.** Démarrer avec SICABLE et BIIC, puis ajouter au moins une société non bancaire d'un autre secteur et une banque dont le document est un scan, après confirmation des identités et droits. Rechercher les PDF sans solliciter l'utilisateur ; conserver provenance, empreinte et page. Pour chaque cellule : période et clôture, unité/devise, norme, périmètre, valeur et statut ; vérifier visuellement les colonnes et signes sur l'original. Réconcilier les comparatifs seulement à normes et périmètres compatibles. Critère : un tableau traçable des indicateurs disponibles/manquants, vérifiés/candidats/anormaux, dont CA ou PNB et résultat par année ; aucun chiffre invérifié présenté comme validé.
3. **Extraction et contrôles par indicateur.** SICABLE : CA, résultat, dette, trésorerie, stocks, créances, flux et investissements ; BIIC : PNB, frais, résultat, crédits, dépôts, coût du risque, provisions, capitaux, solvabilité et liquidité. Séparer flux, soldes, données de marché et dividendes. Prévoir OCR pour les scans ; conserver chaque exception et son origine. Critère : tests de colonne, signe, unité, comparatifs et conflits ; une cellule incertaine reste indisponible ou candidate sans masquer les cellules déjà vérifiées.
4. **Passage en lots mesuré.** Une fois le pilote contrôlé, traiter les autres émetteurs par lots selon l'existence d'états annuels accessibles et la faisabilité d'extraction ; réserver une file de revue aux scans, unités déduites, périodes douteuses et conflits. Critère : tableau daté par émetteur, année et indicateur indiquant séparément document repéré, extrait candidat, valeur vérifiée et absence/motif. Les nombres de couverture validée ne seront calculés qu'après création du référentiel et contrôle des cellules.

Prochaine priorité concrète : vérifier les originaux et les droits pour les deux pilotes connus, en commençant par l'identité BIIC et l'anomalie de signe SICABLE, puis sélectionner les deux profils complémentaires. Les vérifications existantes entre textes issus du même document ne remplacent pas une lecture visuelle du PDF.
