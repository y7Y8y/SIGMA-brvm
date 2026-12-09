# Premier jeu réel structuré et fiches expérimentales

**Livré :** un petit [jeu de relevés manuels](donnees/echantillon-biic-sicable.json)
et deux fiches produites à partir de ce jeu : [BIIC](fiche-exploratoire-biic.md) et
[SICABLE](fiche-exploratoire-sicable.md). Les sources sont le site de BIIC et la
BRVM, chacune liée à la série correspondante. Les chiffres ont été relevés depuis le
texte d'un lecteur web, pas par le parseur SIGMA. Les fichiers contiennent une
sélection réduite de données et d'annotations, pas les rapports intégraux.

Ce jeu est une **transcription manuelle exploratoire**, pas une copie authentifiée
de l'original, ni une ingestion dans le registre documentaire. La consultation web
n'a pas mis les PDF à disposition du système de fichiers du registre dans cet
environnement. Les montants, les en-têtes, les signes, les dates et les périmètres
restent à vérifier visuellement et comptablement. Ne pas utiliser ces fiches pour
investir ; il n'y a ni cours, ni dividendes, ni valorisation ou analyse complète.

## Utilisation

```sh
python -m sigma_documents.manual_sample \
  --data docs/recherche/donnees/echantillon-biic-sicable.json --issuer biic-benin
python -m sigma_documents.manual_sample \
  --data docs/recherche/donnees/echantillon-biic-sicable.json --issuer sicable-ci
```

La commande valide la structure du jeu, les dates de périodes comparables, le secteur
déclaré, les montants décimaux, l'URL et les champs de provenance. Elle calcule les
variations et ratios au sein de chaque paire de périodes et du même document. Les
valeurs manquantes ne bloquent que les calculs concernés ; une base de croissance
nulle ou négative est non calculable. Les montants restent dans l'unité d'origine,
et les montants négatifs de frais bancaires sont inversés pour le coefficient.
Les comptes annuels et les neuf mois, les émetteurs et les unités de séries
séparées ne sont pas fusionnés. Les dates identiques d'une année sur l'autre sont une
condition technique, **pas une preuve** d'identité de périmètre ou de norme.

La version 2 du jeu ajoute pour BIIC les prêts nets et dépôts clientèle, et pour
SICABLE les stocks, créances et emplois assimilés, trésorerie-actif et flux
opérationnel. Les soldes de bilan apparaissent à une **date de clôture** et les
flux sur une **période**. Le rapport crédits/dépôts n'est pas un ratio prudentiel
complet. Les huit nouvelles valeurs SICABLE ont été comparées à un texte tiers du
même rapport ; ce n'est pas une vérification indépendante ni visuelle : voir la
[collecte](collecte-texte-tiers-2026-12.md).

Les fiches sont générées à partir du jeu ; un test vérifie qu'elles restent
synchronisées. Les tests couvrent notamment calculs, erreurs de structure, mauvaises
périodes, signes, absence d'indicateur et texte hostile. Ce n'est pas une mesure
de performance des parseurs sur PDF réels, ni un contrôle indépendant des chiffres.
Les éléments qualitatifs sont explicitement des hypothèses ou explications de la
société et non une analyse causale établie par SIGMA.

Le CDC a été relu pour les formules, unités, périodes et retraitements (p. 8), les
adaptations banque/industrie (p. 10), la séparation faits/interprétations (p. 13)
et les tests de données (p. 27). Ces fiches ne constituent pas la validation des
méthodes D1–D5 ni une interface produit finalisée.

## Suite

Poursuivre la recherche autonome d'accès aux PDF ; dès que possible les archiver et
comparer aux relevés manuels, mesurer les erreurs de colonnes et de signes, puis
les intégrer au registre traçable sans transformer ce jeu en faux original. Étendre
progressivement les périodes et les sources. Ajouter cours datés, dividendes,
liquidité et valorisation seulement après avoir établi leurs sources, leur fraîcheur
et leurs règles de calcul.
