# SIGMA BRVM

Prototype local d'un registre documentaire. Il conserve un original, sa provenance
et ses versions. Il ne valide pas le contenu, n'extrait pas de données financières
et ne formule aucune recommandation d'investissement.

Le cahier des charges de référence est dans `docs/` ; il décrit une cible, pas une
preuve que les fonctions décrites sont implémentées ou validées.

## Prérequis et tests

Python 3.10 ou supérieur. Le registre utilise uniquement la bibliothèque standard.
Pour les tests, installer les dépendances de développement dans un environnement
virtuel :

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test]'
python -m pytest
```

## Utilisation locale

Depuis la racine du projet, avec un fichier dont l'utilisation est autorisée :

```sh
python -m sigma_documents register /chemin/rapport.pdf \
  --source emetteur-exemple --document-id rapport-2025 \
  --title 'Rapport annuel 2025' --acquired 2026-01-15 \
  --published 2026-01-10 --period-start 2025-01-01 --period-end 2025-12-31
python -m sigma_documents list
python -m sigma_documents show --source emetteur-exemple --document-id rapport-2025
```

Les dates et identifiants ci-dessus sont des exemples fictifs. Les dates de
publication et de période sont facultatives : ne les renseigner que si elles sont
connues. La période est fournie avec ses deux bornes ou omise entièrement.

Pour corriger des métadonnées ou conserver un nouveau fichier, reprendre **toutes**
les options de l'enregistrement en utilisant `revise` à la place de `register`.
Une modification avec `register` est refusée ; une répétition identique ne crée
pas de nouvelle version. La sortie est du JSON. `show` retourne toutes les versions.
Le statut `enregistre` signifie uniquement archivé, et non vérifié ou validé.

Le répertoire `.sigma-data/` est créé localement et exclu de Git : `registry.sqlite3`
contient les métadonnées et `objects/<sha256>` les originaux. Le paramètre global
`--storage /chemin/du/repertoire`, placé **avant** la commande, permet de choisir
un autre emplacement ; si ce chemin est dans le dépôt, il faut aussi l'exclure de
Git soi-même. Ne jamais utiliser ce prototype avec des documents sensibles sans
évaluer les permissions, le chiffrement et les sauvegardes. Ne pas mettre en ligne
le répertoire de données. Vérifier les droits d'utilisation des documents.

## Limites de ce premier lot

- Stockage sur une machine locale de confiance, sans authentification ni chiffrement.
- Une version enregistrée indique quand SIGMA l'a enregistrée (`recorded_at`, UTC),
  en plus de la période et de la date d'acquisition déclarées. Cela ne prouve pas
  l'heure à laquelle l'information était connue avant son import.
- Une transaction SQLite empêche la publication d'une version partielle en cas
  d'erreur ordinaire ; une interruption brutale peut laisser un fichier temporaire
  ou un objet non référencé. Aucune restauration après sinistre n'a été validée.
- Pas d'extraction, OCR, analyse D1–D5, données de marché, portefeuille, interface
  web, API, sauvegarde automatique ou mise en production.
