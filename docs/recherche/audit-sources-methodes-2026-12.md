# SIGMA BRVM — Audit initial des sources et méthode de travail

État : **exploratoire**, 7 décembre 2026. Objet : préparer un premier essai sur
une banque et une entreprise non financière, pas fournir une analyse ou un
conseil d'investissement. Les recherches ci-dessous portent sur des pages et
métadonnées publiques ; aucune chaîne d'acquisition de données réelles n'a été
construite ni aucune couverture exhaustive mesurée. Les coûts, contrats et droits
sont à confirmer auprès des titulaires et, si nécessaire, d'un professionnel.

## 1. Référence de travail et gouvernance

Le CDC maître présent dans `docs/` est un point de départ, pas une preuve que
les méthodes sont correctes ou mises en œuvre. Relire les parties concernées pour
chaque lot, relever les hypothèses et comparer à des sources faisant autorité ainsi
qu'aux données publiées. Une règle du CDC qui semble erronée ou insuffisante doit
être signalée, examinée et, si nécessaire, remplacée par une décision traçable :
ancien comportement, sources, raison, périmètre, impact sur les résultats, risques,
tests, responsable et statut. Les changements importants de méthode ou de risque
sont soumis à l'arbitrage de l'utilisateur et à une validation métier lorsque
nécessaire ; aucune source ni agent IA ne fait autorité à lui seul.

Le CDC, pages 8, 10, 13, 22–23 et 27, rappelle notamment la comparabilité, les
méthodes sectorielles et le test banque/industrie. Les pages 3 et 29 indiquent que
certaines définitions ne sont pas retrouvées intégralement : ne pas les inventer.
Vérifier aussi l'actualité des réglementations et référentiels ; leur présence dans
le CDC ne prouve pas leur application à un émetteur, un document ou une période.

## 2. Inventaire initial : faits, inconnues et prochaines vérifications

| Source identifiée | Ce qui est observable | Utilité envisagée | Statut et limites |
|---|---|---|---|
| [BRVM — bulletins officiels de la cote](https://www.brvm.org/fr/bulletins-officiels-de-la-cote) | Une page répertorie des bulletins datés à télécharger. | Identifier les séances et tester l'extraction de cours/volumes. | Couverture historique, formats, droits d'extraction, stockage et rediffusion à vérifier. Aucun bulletin n'a été ingéré dans SIGMA lors de cet audit. |
| [BRVM — rapports de sociétés](https://www.brvm.org/fr/rapports-societes-cotees) | Répertoire de rapports ; les pages sociétés listent plusieurs publications. | États financiers et informations émetteurs. | Couverture, normes, périodes, périmètres et droits à vérifier document par document. Présence en ligne ne veut pas dire extraction autorisée. |
| [BRVM — données historiques](https://www.brvm.org/fr/donnees-historiques) | La BRVM indique proposer des données historiques sur demande. | Option officielle pour combler ou vérifier un historique. | Étendue, format, délai, conditions et coût inconnus ; aucune demande n'a été faite. |
| [BRVM — flux en temps réel](https://www.brvm.org/fr/flux-en-temps-reel) | La BRVM décrit des flux destinés notamment à des structures. | Piste future si un flux s'avère nécessaire. | Éligibilité, contrat, coût, délais et droits inconnus ; ne pas promettre un accès. |
| [BRVM — mentions légales](https://www.brvm.org/fr/node/405) | La page formule des restrictions sur la reproduction et l'exploitation des éléments du site, avec autorisation écrite préalable. | Apprécier les conditions avant collecte, conservation ou diffusion. | Ce constat n'est pas un avis juridique. La consultation n'établit pas un droit de scraper, copier, conserver ou redistribuer. Vérifier les conditions applicables et obtenir les autorisations nécessaires. |
| [BRVM — base de données financières, contrat](https://bfin.brvm.org/contrat_abonnement.aspx) | Un service et un contrat d'abonnement sont décrits ; des accès personnels sont mentionnés. | Piste contractuelle complémentaire. | Coûts actuels, accès, automatisation et droits inconnus. Aucun compte ni abonnement créé ; ne pas partager de secrets. |
| [BCEAO — plan comptable bancaire révisé](https://www.bceao.int/sites/default/files/2017-12/annexe_a_la_decision_no357.pdf) | Le document décrit un référentiel pour des établissements assujettis, avec bilan, hors-bilan et annexes. | Piste primaire pour concevoir le profil bancaire UMOA. | Vérifier les textes applicables et leur version par entité et période ; ne pas supposer que chaque publication utilise ce seul référentiel. |
| [Code communautaire `sahi-mfg/brvm-cours`](https://github.com/sahi-mfg/brvm-cours) | Le dépôt indique une chaîne d'extraction de bulletins. L'API GitHub indique une licence MIT pour le dépôt de code. | Étudier les approches et cas limites, sans intégration automatique. | Les affirmations de couverture et de contrôle du dépôt ne sont pas vérifiées ici ; la licence du code ne démontre pas les droits sur les données sous-jacentes. Aucune donnée ni code de ce dépôt n'a été intégré. |

La page du [contrat BRVM](https://bfin.brvm.org/contrat_abonnement.aspx) et les
[mentions légales](https://www.brvm.org/fr/node/405) ne doivent pas être traitées
comme interchangeables ; déterminer les conditions propres à chaque source et usage
(personnel, automatisé, stockage, affichage, redistribution). Sans clarification,
ne pas lancer de scraping massif ni publier des copies dans le dépôt public.

## 2 bis. Élargissement aux sources directes des émetteurs

La BRVM n'est **ni la seule source ni un passage obligé** pour les rapports. La
recherche doit partir aussi des sites des émetteurs, rubriques investisseurs et
rapports, des groupes et filiales, des autorités, des SGI et d'autres archives ;
choisir selon la donnée, sa provenance et ses conditions d'utilisation. Ne pas
restreindre la recherche à un échantillon ou à une liste de domaines préétablie.
La publication d'un groupe n'est toutefois pas interchangeable avec les comptes
d'une filiale cotée : identifier entité et périmètre pour chaque document.

Premiers repérages supplémentaires, **aucune ingestion automatique** :

- **Sonatel (télécoms)** : sur son propre site, la [lettre du président du rapport
  annuel 2024](https://sonatel.sn/rapport-annuel/lettre-du-president/) contient un
  lien vers le PDF ; le téléchargement du PDF a renvoyé HTTP 500 lors de cet essai,
  donc son contenu et son caractère complet ne sont pas confirmés. Le site présente
  aussi un [communiqué de résultats consolidés 2024](https://sonatel.sn/resultats-consolides-du-groupe-sonatel-senegal-mali-guinee-guinee-bissau-sierra-leone-au-31-decembre-2024/)
  consultable en HTML, avec des données d'activité et des tableaux. C'est un communiqué
  de l'émetteur, pas un substitut automatique aux états et notes audités. Périmètre :
  groupe consolidé tel qu'indiqué sur la page.
- **Coris Bank International SA (banque)** : sa [fiche BRVM](https://www.brvm.org/fr/emetteurs/societes-cotees/coris-bank-international)
  indique le site de la banque au Burkina Faso. Un moteur de recherche indexe une
  [rubrique de rapports](https://burkina.coris.bank/rapports-dactivites/) et un
  rapport 2024 sur ce domaine ; les deux accès ont échoué avec notre lecteur web.
  La liste des années et le contenu ne sont donc **pas vérifiés directement**.
  Distinguer Coris Bank International SA des entités d'autres pays du groupe.
- **BIIC Bénin** : la recherche élargie a identifié et ouvert la [rubrique
  informations financières de la banque](https://www.biic-bank.com/fr/informations-financieres.html),
  avec des états 2022–2024 et des rapports IFRS 2025 et S1 2026. Plusieurs PDF ont
  été consultés par le lecteur web ; aucune ingestion automatique. Voir le
  [complément multi-sources](complement-multisources-biic-sicable.md).
- **SICABLE** : le [rapport annuel 2023 diffusé par Sika Finance](https://pro.sikafinance.com/api/infofi/GetRapport?pdfId=4482)
  et un [article de FGI Bourse](https://www.fgi-bourse.com/en/sicable-ci-annonce-un-resultat-net-de-143-milliards-fcfa-en-2023/)
  ont été consultés ; ce sont des canaux tiers, pas le site propre de SICABLE. La
  recherche d'une source financière publiée directement par SICABLE se poursuit ;
  ne pas utiliser les données d'un groupe comme si elles étaient celles de la
  société cotée.

Pour chaque candidat : distinguer repéré par un moteur, page ouverte, document
ouvert, données extraites et données contrôlées. Conserver adresse, auteur,
publication, exercice, type, référentiel, périmètre et, lorsque le document est
acquis, empreinte et page. Comparer versions et dates sans effacer les divergences.
Une copie du même document sur deux sites n'est pas une validation indépendante.
Cet élargissement est un plan de collecte, pas encore un connecteur multi-source.

## 3. Échantillon proposé, non analysé

- **Banque candidate : BIIC Bénin.** La BRVM liste un [rapport d'activité annuel
  et des états financiers IFRS 2025](https://www.brvm.org/fr/biic-bn-rapport-dactivites-annuel-et-etats-financiers-ifrs-exercice-2025).
  Vérifier identité et périmètre, référentiel réellement utilisé dans ce document,
  publication, période, nature individuelle/consolidée et droits avant ingestion.
- **Entreprise non financière candidate : SICABLE Côte d'Ivoire.** Sa [page de
  rapports](https://www.brvm.org/fr/rapports-societe-cotes/sicable) liste notamment
  des documents SYSCOHADA et IFRS pour 2025. Vérifier chaque document et ne pas
  mélanger les normes ou périmètres sans justification.

Ce sont des **candidats de test technique**, non des recommandations. Leur choix
peut être changé. La présence des liens ne prouve ni disponibilité continue, ni
exhaustivité, ni autorisation de réutilisation, ni qualité financière. Les extraits
et chiffres issus de moteurs de recherche n'ont pas été intégrés comme données.

## 4. Approche technique et contrôles à développer

1. **Catalogue et autorisations** : consigner source, URL, type, référentiel, droits,
   fréquence, coût et statut de vérification ; choisir API/export autorisés avant
   une extraction automatisée ; limites de débit, reprises, identité et respect des
   conditions explicites. Ne pas contourner une barrière d'accès.
2. **Échantillon restreint** : choisir une publication bancaire et une industrielle
   accessibles avec les droits adaptés ; enregistrer les métadonnées et l'original
   si cela est autorisé. Ne pas verser ces originaux ni des données privées dans le
   dépôt public. Conserver un jeu de référence vérifié séparément.
3. **Extraction** : gérer texte, tableaux et pages image selon les besoins ; conserver
   page, citation, unité, période et périmètre ; comparer un échantillon à la source
   d'origine. Ne pas présumer que l'OCR ou l'ordre des colonnes est correct.
4. **Dictionnaire et profils** : définir pour chaque indicateur les concepts, unités,
   conventions, période et périmètre. Banques, sociétés non financières, assurances
   et holdings demandent des adaptations ; une même étiquette ne suffit pas à établir
   l'équivalence. Aucune formule industrielle généralisée aux banques par défaut.
5. **Tests avant usage** : cas normaux, zéro, absence, dénominateur nul/négatif,
   normes ou périodes incompatibles, révisions, doublons, OCR ambigu, liquidité et
   cours ancien ; contre-exemples banque/industrie, validation métier, calculs
   indépendants et retour à la source. Un test technique vert ne suffit pas à
   certifier l'exactitude financière. Ne pas construire un score opaque ni choisir
   de seuils sans calibration.
6. **Livraison utile** : afficher ce qui est exploitable avec son contexte et ses
   réserves ; bloquer uniquement les conclusions dont les entrées essentielles ou
   méthodes sont inadéquates. Ne pas convertir une absence en zéro ou en certitude.
   Prévoir des statuts qualifiés : non encore implémentés dans le prototype actuel.

## 5. Mesures de couverture à instrumenter

Pour chaque source, société, période et concept : distinguer identifié, accessible,
utilisable avec droits clarifiés, acquis, extrait, contrôlé et utilisable pour un
usage précis. Compter les éléments attendus et observés avec un dénominateur explicite,
les dates et exceptions ; distinguer non publié, non applicable, manquant et zéro.
Le nombre de sociétés, l'historique complet et les pourcentages ne sont **pas encore
mesurés**. Mesurer les écarts à la source, les échecs d'extraction, les délais de
mise à jour et le travail humain requis ; ne pas fixer d'objectif chiffré sans base.

## 6. Sécurité et limites actuelles

Le dépôt est public. N'y placer ni relevés SGI, positions, données personnelles,
clés ni identifiants, et ne pas les envoyer aux services d'aperçu. Le registre et
les sauvegardes actuels ne sont pas chiffrés et le tableau de bord local n'a pas
d'authentification : ils ne conviennent pas en l'état pour exposer un portefeuille.
Ne pas demander de mot de passe SGI et ne pas connecter ou exécuter d'ordre sans
conception de sécurité, droits et autorisation explicite. Un résultat SIGMA reste
une aide à la décision, pas une garantie, une validation réglementaire ou une
certitude sur le prix réellement exécutable.

## 7. Prochaine porte de sortie

Avant la première fiche réelle : clarifier les droits des sources et choisir les
publications ; documenter le périmètre pilote ; concevoir deux schémas de données
sectoriels ; disposer d'une référence vérifiée et de tests d'extraction/calcul.
Une fiche pilote ne sera présentée comme telle que si ses données, méthodes, dates,
réserves et résultats de tests sont identifiables. La validation comptable et les
cas réels restent à réaliser.
