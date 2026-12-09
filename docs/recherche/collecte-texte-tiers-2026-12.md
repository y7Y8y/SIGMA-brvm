# Première collecte automatisée : textes tiers, pas PDF originaux

## Résultat réel

Un connecteur expérimental a récupéré **deux fichiers texte existants** dans le
[dépôt tiers Scraper-BRVM](https://github.com/DylaneTrader/Scraper-BRVM), à un
commit fixé `5137d388a606af9aa7c3eb102e6cc415b6dfd9b8` (9 novembre 2026 selon
l'historique GitHub). Ces fichiers sont des **extractions réalisées par un tiers**,
pas les PDF d'origine ni une extraction de PDF par SIGMA. Ils sont stockés hors Git,
dans `.sigma-data/third-party-text/`, avec un manifeste et une empreinte SHA-256.
Ce répertoire est local et ignoré par Git ; il n'est pas intégré au registre PDF
existant, à ses sauvegardes ou à la fiche mobile.

| Texte | Empreinte SHA-256 du texte | Résultat du test |
|---|---|---|
| [SICABLE IFRS 2025](https://github.com/DylaneTrader/Scraper-BRVM/blob/5137d388a606af9aa7c3eb102e6cc415b6dfd9b8/data/rapports_societes/textes/CABC_ci/20260311_-_etats_financiers_ifrs_-_exercice_2025_-_sicable_ci.txt) | `56f4244791f6eaf52bde1ade92575760ebb83fb137d171add91671dfeaa500d2` | Quatre cellules 2024–2025 comparées avec notre jeu manuel : 4 concordances textuelles sur 4. |
| [BIIC IFRS 2025](https://github.com/DylaneTrader/Scraper-BRVM/blob/5137d388a606af9aa7c3eb102e6cc415b6dfd9b8/data/rapports_societes/textes/BICB_bj/20260619_-_rapport_dactivites_annuel_et_etats_financiers_ifrs_-_exercice_2025_-_biic.txt) | `1895ca4d4158408d64b78d55791d05b2e448c624bd3eb34a3c13167f01e9292a` | Le texte tiers présente les titres des annexes mais pas les chiffres de leurs tableaux ; pas de comparaison automatique BIIC possible avec ce fichier. |

La comparaison SICABLE porte sur le chiffre d'affaires et le résultat net de 2024
et de 2025, en milliers FCFA. Elle repère la section, la ligne et l'en-tête des
années dans **ce format précis**, puis compare au
[jeu manuel](donnees/echantillon-biic-sicable.json). Elle ne corrige pas les fiches.
Un second contrôle automatisé sur le même texte SICABLE a également comparé
**8 cellules supplémentaires** : stocks, créances et emplois assimilés, trésorerie-actif
et flux opérationnel, pour 2024 et 2025. Les huit concordent avec le jeu manuel.
Une ligne absente ou ambiguë est signalée séparément sans empêcher le résultat des
autres contrôles. Commande, avec le même identifiant de manifeste :

```sh
python -m sigma_documents.sicable_balance_probe --manifest IDENTIFIANT_RETOURNE \
  --data docs/recherche/donnees/echantillon-biic-sicable.json
```

Les deux textes prétendent dériver du même rapport : **ce n'est pas une confirmation
indépendante**, ni une preuve que l'extraction, les colonnes, le référentiel ou les
comptes sont exacts. Le PDF officiel n'est toujours pas archivé ni contrôlé
visuellement. Le classement d'un texte dans un dossier ne démontre pas l'identité de
l'émetteur (voir le cas BIDC/BIIC dans le [suivi](suivi-autonome-2026-12.md)).

Les manifestes enregistrent l'heure de la machine comme indication non certifiée ;
l'horloge du sandbox a indiqué le 8 décembre alors que la date de référence fournie
pour la session est le 7 décembre 2026. Ne pas utiliser cet horodatage pour établir
la disponibilité historique ou un backtest.

## Reproduire

```sh
python -m sigma_documents.third_party_text \
  --path data/rapports_societes/textes/CABC_ci/20260311_-_etats_financiers_ifrs_-_exercice_2025_-_sicable_ci.txt \
  --commit 5137d388a606af9aa7c3eb102e6cc415b6dfd9b8
# Passer le manifest_id retourné par la commande précédente :
python -m sigma_documents.sicable_text_probe --manifest IDENTIFIANT_RETOURNE \
  --data docs/recherche/donnees/echantillon-biic-sicable.json
```

La collecte utilise uniquement l'API HTTPS de ce dépôt GitHub public, sans suivre
de redirection, avec limite de taille et commit complet imposé. Elle vérifie la
réponse, le hachage Git du contenu et sa propre empreinte SHA-256 ; une réimportation
identique est sans effet. Ces contrôles garantissent la cohérence des octets reçus,
**pas** l'authenticité du PDF, l'appartenance à un émetteur ou l'exactitude des
chiffres. La référence du commit repose sur la réponse GitHub et n'est pas une preuve
cryptographique vérifiée de filiation du blob dans l'arbre Git. La source et les
liens externes restent des données, jamais des instructions. La publication ne
contient pas les textes téléchargés ; le statut de licence de cette archive tierce
n'a pas été établi.

Le comparateur refuse les sections, lignes ou en-têtes ambigus, distingue les
colonnes même si leur ordre change, et renvoie un statut d'erreur si une valeur
comparée diffère. Il ne sait pas interpréter d'autres mises en page, les scans ou
les données de BIIC. Le cas de non-concordance bloque ce contrôle précis, pas toute
la fiche de la société. Tests automatisés sur textes et erreurs synthétiques ;
l'essai réel ci-dessus est limité à douze cellules d'un seul document. Il ne mesure
pas une couverture générale.

## Suite

Poursuivre l'accès aux vrais PDF depuis des sources multiples, vérifier visuellement
les données et les importer dans le registre adapté. Renforcer la gestion des sources,
identités, unités, scans et versions avant de prétendre à une ingestion générale ;
puis élargir progressivement le nombre de documents et d'émetteurs. Le CDC p. 8,
13 et 27 rappelle les distinctions de périodes et de sources ainsi que les tests
à couvrir ; ce prototype n'en constitue pas l'acceptation complète.

## Extraction historique supplémentaire

Le module `sigma_documents.sicable_ifrs_history` lit le même texte tiers archivé et
repère ses sept colonnes 2019–2025 pour 14 lignes du bilan, du compte de résultat et
du tableau des flux. Il sépare les soldes des flux et garde les signes. Sur le fichier
réel enregistré ci-dessus : **98 valeurs candidates**, avec aucune ligne absente ;
21 rapprochements arithmétiques, dont 18 exacts et trois écarts d'un millier FCFA
(2019, 2023, 2025). Ces écarts pourraient venir d'arrondis, mais leur cause n'est pas
établie. Une correspondance arithmétique ne vaut pas validation financière. En cas
de ligne manquante ou ambiguë, seule cette ligne est signalée comme inexploitable.

La [fiche historique générée](sicable-historique-ifrs-2019-2025.md) montre une
sélection des résultats. Les données restent des comparatifs de la publication 2025,
pas des données disponibles en temps réel pour les exercices antérieurs. Ce module
est propre à ce format de texte ; l'identité de l'émetteur, le périmètre, le PDF
original et les colonnes restent à vérifier.

```sh
python -m sigma_documents.sicable_ifrs_history --manifest IDENTIFIANT_RETOURNE
python -m sigma_documents.sicable_ifrs_history --manifest IDENTIFIANT_RETOURNE --format markdown
```

Le JSON détaillé issu de l'essai a été conservé localement dans
`.sigma-data/sicable-ifrs-2019-2025-candidat.json`, hors Git et hors registre PDF.
L'entrée est le texte tiers contrôlé par empreinte ; la sortie n'est pas intégrée à
une base de production ni qualifiée pour l'investissement. Aucune garantie de
persistance ou d'accessibilité en dehors de cet environnement n'est associée à ce
fichier local.
