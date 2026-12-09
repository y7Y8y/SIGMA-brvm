# Revue de copies PDF : identité BIDC et passif BOA Bénin

## Résultat et portée

Deux **copies tierces** ont été rendues visuellement localement. Elles ne sont pas les PDF officiels téléchargés directement, et leur identité binaire avec les versions BRVM n'est pas établie. Les empreintes garantissent la reproductibilité des copies, pas leur authenticité ni leur droit de réutilisation. Les droits restent à établir ; les copies et images restent dans `.sigma-data/`, hors Git. Aucun nouveau chiffre financier n'est importé dans SIGMA et aucune cellule n'est promue vérifiée.

La recherche de noms de fichiers exacts sur GitHub n'a retourné aucun résultat pour les documents CIE, SICABLE, BIIC, SERVAIR et TotalEnergies CI recherchés ; cette recherche n'est pas exhaustive, et l'absence dans ses résultats ne démontre pas l'absence de copies. Les PDF 2025 de ces sociétés n'ont pas été vérifiés visuellement ici.

## 1. Document nommé BICB mais affichant EBID

Le dépôt [medeacesar-spec/brvm-analyzer](https://github.com/medeacesar-spec/brvm-analyzer), commit `1a09eef32af537eaa6a2680e3e791f1c0d0a40cb`, contient `data/pdf_fondamentaux/BICB.bj_2024_20250627_-_etats_financiers_-_exercice_2024_-_bidc.pdf`. Malgré le préfixe `BICB.bj`, la page 1 de la copie indique visuellement **ECOWAS BANK FOR INVESTMENT AND DEVELOPMENT (EBID)** et « Annual Report 2024 » ; elle n'est donc pas une preuve d'états de BIIC Bénin. Le rendu web du [PDF BIDC sur BRVM](https://www.brvm.org/sites/default/files/20250627_-_etats_financiers_-_exercice_2024_-_bidc.pdf) présente les mêmes intitulés et chiffres clés ; cela corrobore le contenu sans prouver que les octets sont les mêmes. La [page BRVM BIIC](https://www.brvm.org/fr/rapports-societe-cotes/biic) a elle aussi proposé ce lien sous cette rubrique : ni nom de répertoire ni page de référencement ne suffisent à attribuer un document.

Copie téléchargée depuis GitHub : blob Git recalculé `8fe457e5354859546125164697aca17b3f85a2a9`, **1 552 689 octets**, SHA-256 `91732e2b594753948c7ce896083f9fc9d246b7dd6796c2a6a2f8c2121dc21e75`. Neuf pages ; la première a une couche texte, les pages 2–5 et 7 n'en ont pas. La page 1 affiche `UA` pour ses tableaux : ne pas supposer une valeur en FCFA. Elle porte le numéro imprimé 11 ; le PDF commence par cette page, donc numéro du PDF et numéro imprimé diffèrent. Il s'agit d'une comparaison d'identité, pas d'une validation de montants.

### Contrôle de contenu réutilisable

L'outil `identity_content_probe` examine les mots extraits d'une page **déjà enregistrée** et signale, pour `BICB.bj`, les jetons `EBID` ou `BIDC`. L'essai sur la première page de la copie trouve `ebid`, alors même que son titre d'enregistrement n'était pas utilisé pour la décision ; statut `conflit_potentiel_a_revoir`. La source du document et son empreinte sont conservées dans le résultat local.

```sh
PYTHONPATH=/tmp/sigma-ocr-deps:$PWD python -m sigma_documents.identity_content_probe \
  --storage .sigma-data/revue-identite-2024/registre --ticker BICB.bj \
  --source github-miroir --document-id copie-bidc-2024 --page 1 \
  > .sigma-data/revue-identite-2024/alerte-contenu.json
```

Il faut PyMuPDF, comme pour `pdf_layout` ; le chemin `/tmp` reflète seulement l'environnement de cet essai. L'outil vérifie l'empreinte de la copie enregistrée via l'extraction existante. Une simple mention d'EBID peut aussi apparaître dans un **benchmark ou une note** : l'alerte appelle une revue humaine, elle n'identifie pas automatiquement l'émetteur. Une page sans texte, une erreur ou l'absence d'alerte ne valident rien. Pas d'OCR dans ce contrôle, ni quarantaine automatique, ni modification des liens existants : pour des liens déjà créés, utiliser la revue manuelle ciblée décrite dans [la documentation des liens](revue-liens-document-2026-12.md).

## 2. BOA Bénin 2021 : passif et OCR

La [copie BOA Bénin 2021 déjà identifiée](ocr-boa-2021-premier-essai-2026-12.md) a été rendue visuellement page 2 à 200 DPI ; image SHA-256 `4527a7b600e67ad3cc6415f84ced8debeb4b44ba4e0aa1fc0954221112427b43`. Le tableau affiche les colonnes 31/12/2020 et 31/12/2021 ; cette page n'indique pas clairement unité et référentiel. Unité et identité complète restent à établir, et la copie n'est pas authentifiée comme originale BRVM.

Pour une revue ciblée non aléatoire de **5 lignes × 2 années** (dettes interbancaires, dettes clientèle, provisions, capitaux propres et ressources assimilées, total passif), l'image a été confrontée aux boîtes OCR : **4 cellules ont une boîte distincte exacte après suppression des espaces**, et **6 sont fusionnées deux par deux**. Les fusions concernent les boîtes 24, 27 et 86 ; la frontière approximative manuelle de 1 290 pixels signale chacune, sans les découper. Sur cette petite sélection, aucune cellule n'a été classée comme chiffre distinct erroné ; cela ne dit rien des cellules non examinées. Les scores élevés ne corrigent pas la fusion.

En ajoutant cet échantillon aux 18 cellules des pages 1 et 4 du précédent essai, le bilan est **17 cellules exactes sur 28**, une contaminée, dix fusionnées ; sélection manuelle non aveugle, pas une estimation générale de précision. Les images et JSON sont liés par empreinte et les traitements restent locaux. La lecture visuelle des chiffres sur une copie n'établit ni l'unité, ni les droits, ni la qualité ou l'authenticité du rapport.

## Prochaine action

Continuer la recherche autonome des originaux BIIC, SICABLE et CIE et des droits associés, puis contrôler leurs identités, unités et colonnes sur leurs propres pages. Une copie EBID étiquetée BIIC ne doit pas être reliée à BIIC ; l'incertitude de ce document ne doit pas bloquer les autres documents ou indicateurs de la banque.
