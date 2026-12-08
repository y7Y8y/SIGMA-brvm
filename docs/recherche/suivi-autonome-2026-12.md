# Suivi autonome : nouvelles publications et piège d'identité

**Travail exploratoire, non destiné à une décision d'investissement.** L'utilisateur
n'a pas à fournir les documents : la recherche doit s'appuyer sur les sources
accessibles. Les rapports ci-dessous ont été consultés dans un lecteur web ; ils
n'ont pas été téléchargés dans le registre ni vérifiés visuellement par SIGMA.
Les chiffres peuvent encore souffrir d'erreurs de transcription ou de colonne.

## BIIC : opinion d'audit 2025 et neuf mois 2026

Le [rapport des commissaires aux comptes sur les états IFRS 2025](https://www.brvm.org/sites/default/files/20260619_-_rapport_des_commissaires_aux_comptes_sur_les_etats_financiers_annuels_-_exercice_2025_-_biic.pdf),
consulté sur la BRVM, concerne la **BIIC SA** et porte la date du 15 juin 2026.
Dans la partie « Opinion », les commissaires déclarent que les états financiers
annuels IFRS donnent une image fidèle ; l'opinion lue ne comporte pas de réserve.
Ils mentionnent un bénéfice 2025 de **36 237 millions FCFA**, comme le rapport annuel
déjà étudié. Ils identifient comme points clés le risque de crédit et les
provisions, les systèmes informatiques et la première application des IFRS ; ils
précisent ne pas exprimer une opinion séparée sur ces points. Leur opinion porte
sur les états financiers pris dans leur ensemble, **pas sur les autres informations
du rapport de gestion**. Une opinion d'audit n'est ni une garantie d'absence de toute
erreur ni une validation de notre transcription ; le lien exact avec la version
publiée du rapport d'activités reste à contrôler sur les originaux.

Dans le [rapport d'activité T3 2026 BIIC](https://www.brvm.org/sites/default/files/20261110_-_rapport_dactivites_-_3e_trimestre_2026_-_biic_bn.pdf),
les chiffres de résultat sont **cumulés de janvier à septembre** : en millions FCFA,
PNB **45 265** contre **35 720** pour la même période 2025 (+26,72 % calculés) et
résultat net **21 203** contre **12 963** (+63,57 %). Le bilan compare au contraire
septembre 2026 à décembre 2025. Le document précise que ces informations sont **non
certifiées par les commissaires aux comptes**. Ne pas les traiter comme un trimestre
isolé, une année complète ou comme les comptes annuels audités. La direction avance
des explications et perspectives qui restent distinctes des chiffres.

## SICABLE : neuf mois 2026, activité et rentabilité divergent

Le [rapport T3 2026 de SICABLE](https://www.brvm.org/sites/default/files/20261030_-_rapport_dactivites_-_3e_trimestre_2026_-_sicable_ci.pdf),
identifié sur sa [page BRVM](https://www.brvm.org/fr/sicable-ci-rapport-dactivites-3e-trimestre-2026),
donne les montants suivants pour **janvier–septembre**, en millions FCFA :

| Indicateur | 9 mois 2025 | 9 mois 2026 | Variation calculée |
|---|---:|---:|---:|
| Chiffre d'affaires | 16 630,0 | 17 566,9 | +5,63 % |
| Résultat net | 1 329,5 | 141,9 | −89,33 % |

La direction attribue notamment la progression des ventes au négoce ; elle évoque
maintenance, congestion portuaire et hausse des matières premières pour expliquer
les difficultés de rentabilité. Ces commentaires sont ceux de la société, non une
cause vérifiée par SIGMA. Le résultat net cumulé est redevenu positif après la perte
rapportée au premier semestre 2026, mais reste très inférieur au cumul de 2025.
Cela ne démontre pas une amélioration durable ; le statut de vérification et le
référentiel du rapport trimestriel restent à confirmer. Ne pas additionner les
chiffres S1 et 9 mois : le cumul à septembre inclut déjà le premier semestre.

## Une erreur concrète à éviter : BIIC n'est pas la BIDC

Le dépôt public tiers [DylaneTrader/Scraper-BRVM](https://github.com/DylaneTrader/Scraper-BRVM)
contient au moment de la consultation un fichier extrait classé sous
[`textes/BICB_bj/20250627_-_etats_financiers_-_exercice_2024_-_bidc.txt`](https://github.com/DylaneTrader/Scraper-BRVM/blob/main/data/rapports_societes/textes/BICB_bj/20250627_-_etats_financiers_-_exercice_2024_-_bidc.txt).
Or son en-tête ainsi que le [PDF BRVM correspondant](https://www.brvm.org/sites/default/files/20250627_-_etats_financiers_-_exercice_2024_-_bidc.pdf)
identifient l'**ECOWAS Bank for Investment and Development (EBID/BIDC)**, et non la
BIIC Bénin. Le tableau utilise des unités UA, pas les millions FCFA du bilan BIIC.
Ce constat concerne **ce fichier et son classement**, pas nécessairement tous les
fichiers ni tous les jeux de données du projet. Nous n'avons pas établi l'origine
exacte de cette attribution ni importé ses chiffres.

Conséquence pour SIGMA : le ticker ou dossier d'une source secondaire ne suffit pas
à rattacher automatiquement un document. Il faut vérifier le nom de l'émetteur dans
le document, l'identifiant quand disponible, le pays, les autres métadonnées et
l'unité ; en cas de conflit, isoler le document et demander une revue, sans bloquer
les autres documents de l'émetteur. Cette comparaison manuelle n'est **pas encore**
un contrôle automatisé. Aucune licence explicite du dépôt tiers n'a été confirmée ;
aucun code ni jeu de données de ce dépôt n'est copié dans SIGMA.

## Prochain travail

Continuer à chercher des originaux et des alternatives d'accès sans faire intervenir
l'utilisateur ; utiliser les extractions tierces comme indices, pas comme originaux.
Tester l'import et les cellules sur les PDF réels dès que les fichiers sont
récupérables, conserver sources, périodes, référentiels et statut d'audit, puis
mesurer les erreurs de rattachement et de lecture. Pas de connecteur multi-source
ni de validation de production à ce stade.
