# SIGMA BRVM

Prototype local d'un registre documentaire. Il conserve un original, sa provenance
et ses versions. Il permet aussi de relever manuellement des fragments de texte,
mais ne transforme pas automatiquement ces observations en données financières
validées et ne formule aucune recommandation d'investissement.

Le cahier des charges de référence est dans `docs/` ; il décrit une cible, pas une
preuve que les fonctions décrites sont implémentées ou validées.

L'[audit initial des sources et méthodes](docs/recherche/audit-sources-methodes-2026-12.md)
précise les pistes réelles, les droits à clarifier et les étapes sectorielles :
il ne constitue pas encore une collecte ni une validation financière.
Le [pilote sectoriel expérimental](docs/recherche/pilote-sectoriel-experimental.md)
teste deux opérations distinctes sur données synthétiques ; il ne doit pas être
utilisé pour investir et n'établit pas la justesse économique des entrées.
La [préparation aux données réelles](docs/recherche/preparation-donnees-reelles-2026-12.md)
précise les sources, risques, demandes de droits et contrôles à réaliser.
La [recherche historique et l'extraction géométrique](docs/recherche/historique-et-extraction-2026-12.md)
décrivent les archives repérées et un premier outil pour examiner les colonnes PDF.
Une [première lecture manuelle BIIC et SICABLE](docs/recherche/premiere-lecture-reelle-biic-sicable.md)
présente des comptes réels et leurs limites ; elle ne constitue pas une validation financière.
Un [complément multi-sources](docs/recherche/complement-multisources-biic-sicable.md)
présente notamment les publications directes de BIIC et un rapport SICABLE sur un site tiers.
Un [historique SICABLE 2019–2025](docs/recherche/sicable-historique-ifrs-2019-2025.md)
est extrait d'un texte tiers : résultats candidats, non vérifiés sur le PDF original.
Une [première collecte automatisée de textes tiers](docs/recherche/collecte-texte-tiers-2026-12.md)
est testée sur deux fichiers ; elle ne récupère pas les PDF originaux et ne valide pas les comptes.
Un [premier jeu réel structuré](docs/recherche/jeu-manuel-et-fiches-2026-12.md)
génère deux fiches exploratoires : [BIIC](docs/recherche/fiche-exploratoire-biic.md)
et [SICABLE](docs/recherche/fiche-exploratoire-sicable.md). Relevés manuels,
PDF non archivés, aucune validation financière ni recommandation.
Le [suivi des publications](docs/recherche/suivi-autonome-2026-12.md) couvre aussi
les neuf mois 2026 et un exemple concret de confusion entre émetteurs.
Une [revue ciblée des liens](docs/recherche/revue-liens-document-2026-12.md)
permet d'invalider manuellement des associations existantes, sans quarantaine automatique.
Une [aide expérimentale à la revue manuelle de cellules PDF](docs/recherche/historique-et-extraction-2026-12.md#complément--préparation-manuelle-à-la-revue-des-cellules)
émet des avertissements géométriques sans valider les données financières.

## Prérequis et tests

Python 3.10 ou supérieur. Le registre et les sauvegardes utilisent la bibliothèque
standard ; l'extraction PDF nécessite l'option `pdf`. Pour les tests et l'extraction,
installer les dépendances dans un environnement virtuel :

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test,pdf]'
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



## Maquette interactive mobile

Une proposition distincte permet d'examiner l'interface mobile inspirée du CDC
et des références de design :

```sh
python -m sigma_documents.mobile_prototype
# Ouvrir http://127.0.0.1:8766 sur la même machine.
```

Les onglets Accueil, Décisions, Portefeuille et Marché sont navigables. **C'est
une maquette sans données** : elle ne lit ni ne modifie le registre, et les fonctions
financières sont à venir. Une démonstration peut être exposée temporairement avec
`--host 0.0.0.0 --allow-host NOM_D_HOTE_EXACT` ; elle ne contient pas de données
utilisateur. Le design, ses licences et les tests encore nécessaires sont décrits
dans [docs/design/maquette-mobile.md](docs/design/maquette-mobile.md).

Le tableau de bord documentaire historique ci-dessous reste une interface
séparée de cette maquette ; aucun branchement entre les deux n'est implicite.

## Tableau de bord local en lecture seule

Une interface web simple permet de parcourir les émetteurs candidats, leurs liens,
les citations, les versions documentaires et les normalisations enregistrées :

```sh
# Démonstration entièrement fictive, sans registre ni fichiers créés :
python -m sigma_documents.dashboard --demo
# Ouvrir http://127.0.0.1:8765 dans le navigateur de cette même machine.

# Pour lire un registre existant à jour (chemin à adapter) :
python -m sigma_documents.dashboard --storage .sigma-data
```

Arrêter avec `Ctrl+C`. Le port peut être changé avec `--port`. Le mode registre ne
crée pas de registre et ne migre pas les anciens schémas : sauvegarder d'abord, puis
migrer avec une commande normale si nécessaire. Il ouvre la base en lecture seule ;
SQLite peut créer des fichiers techniques de journalisation. L'interface ne permet
pas d'ajouter, modifier, invalider ou supprimer des données ; ces opérations restent
dans la CLI. Elle ne dépend pas de PyMuPDF pour consulter des données déjà extraites.

Les liens invalidés restent visibles et signalés ; les compteurs comptent des liens,
non des valeurs distinctes. Les normalisations sont toutes affichées sans en choisir
une, et une absence n'est pas un zéro. La dernière version enregistrée d'identité
n'est pas nécessairement son état réel actuel. Les citations et champs affichés sont
des candidats, pas des données ou conseils financiers validés. La vue sélectionnée
utilise un instantané SQLite ; la liste latérale est lue séparément et peut différer
si le registre change simultanément. Les originaux ne sont pas relus et les rapports
de diagnostic ne sont pas affichés : utiliser les commandes dédiées pour ces contrôles.

**Sécurité : prototype local sans authentification ni chiffrement.** Un registre réel
n'écoute que sur `127.0.0.1` ; ne pas l'exposer via un proxy ou un tunnel. Les noms
d'hôte acceptés sont limités pour réduire les risques de rebinding DNS. Seul le mode
`--demo`, constitué de données fictives en mémoire, autorise `--host 0.0.0.0` pour
un aperçu réseau ; un nom d'hôte supplémentaire exact peut être autorisé avec
`--allow-host`. N'utiliser cet aperçu qu'avec des données fictives. Ce prototype
n'est pas un serveur de production et n'offre pas de contrôle d'accès.

## Extraction de texte PDF (optionnelle)

Après l'installation de l'option `pdf` (`python -m pip install -e '.[pdf]'`),
extraire le texte brut d'un PDF déjà enregistré :

```sh
python -m sigma_documents extract-text --source emetteur-exemple --document-id rapport-2025
# Pour une version antérieure : ajouter par exemple --version 1.
```

La commande écrit un résultat JSON sur la sortie standard : identité et version du
document, empreinte de l'original, métadonnées enregistrées, méthode et version de
l'outil, date d'extraction UTC, et texte par page numérotée à partir de 1. Elle vérifie
l'empreinte de l'original avant traitement. Sans `--version`, elle utilise la dernière
version enregistrée. Un PDF protégé par mot de passe ou illisible est refusé.

Le résultat est **extrait, non validé** : la commande ne fait ni OCR, ni validation
financière, ni exécution d'instructions trouvées dans un document. Une page sans
texte est signalée `texte_absent_a_examiner` ; cela ne prouve pas qu'elle est scannée.
Une page contenant du texte peut malgré tout être incomplète. L'ordre de lecture,
les tableaux et les colonnes peuvent être déformés ; le résultat exige une revue
humaine. Un PDF réparé par le moteur est signalé et nécessite également un examen.

`extract-text` affiche l'extraction sans la conserver. Pour enregistrer explicitement
une extraction brute dans le registre local, puis la retrouver :

```sh
python -m sigma_documents extract-save --source emetteur-exemple --document-id rapport-2025
python -m sigma_documents list-extractions --source emetteur-exemple --document-id rapport-2025
# Remplacer l'identifiant par celui renvoyé lors de l'enregistrement :
python -m sigma_documents show-extraction --id IDENTIFIANT
```

Chaque `extract-save` ajoute un enregistrement distinct avec son identifiant, sa
version d'origine, ses empreintes et ses dates. L'extraction reste non validée et
le PDF original n'est pas modifié. Les extractions enregistrées sont stockées dans
la base locale et incluses dans les sauvegardes du registre. Les fichiers créés
manuellement par redirection restent sous votre responsabilité et ne sont pas
sauvegardés par SIGMA ; la redirection peut écraser un fichier existant.

Le registre passe automatiquement des schémas 1 à 8 au schéma 9 à sa prochaine
ouverture. La migration est transactionnelle et conserve les documents et extractions
existants ; faites une sauvegarde avant toute mise à jour. Les sauvegardes des
schémas 1 à 8 restent vérifiables et restaurables par cette version ; une ancienne
version du logiciel ne sait pas nécessairement utiliser un registre migré. L'historique
est préservé par les commandes du prototype, mais n'est pas protégé contre une
modification directe de la base par un autre programme.

PyMuPDF est une dépendance optionnelle distribuée sous licence AGPL ou commerciale ;
ses conditions doivent être examinées avant toute distribution ou mise en ligne.
Le prototype charge le PDF en mémoire et utilise une bibliothèque native : il est
réservé à des fichiers locaux de confiance, sans limite de ressources ni isolation
de sécurité actuellement testées. L'OCR et le traitement robuste de documents non
fiables restent à concevoir.

## Observations textuelles à vérifier

Après avoir enregistré une extraction, il est possible de relever **manuellement**
un fragment de texte. Exemple fictif : si la page 1 contient exactement
`Revenue 2025 : 1 234 millions XOF consolide`, utiliser l'identifiant de l'extraction :

```sh
python -m sigma_documents observe-add --extraction-id IDENTIFIANT --page 1 \
  --quote 'Revenue 2025 : 1 234 millions XOF consolide' --label 'Revenue' \
  --value '1 234' --unit-text 'millions XOF' --period-text '2025' --scope-text 'consolide'
python -m sigma_documents list-observations --extraction-id IDENTIFIANT
python -m sigma_documents show-observation --id IDENTIFIANT_OBSERVATION
```

La citation doit correspondre exactement à une occurrence unique sur la page
extraite ; le libellé, la valeur et les contextes facultatifs doivent y figurer
exactement. La valeur doit être unique dans la citation. Les positions sont des
indices de caractères Python dans le texte extrait, pas des coordonnées PDF.
Le système refuse aussi de couper une suite de chiffres contigus ; ce contrôle
simple ne garantit **pas** que la valeur complète a été sélectionnée.

Le résultat est une **observation textuelle à vérifier**, pas une donnée financière
validée. Le logiciel ne vérifie pas si le libellé et la valeur correspondent réellement
entre eux, ni leur signification économique ; la mise en page et les tableaux peuvent
être mal extraits. La valeur reste une chaîne de caractères : aucune conversion, unité,
devise, période ou périmètre n'est inventé. Les champs de contexte non renseignés
restent `null` ; un zéro littéralement présent est distinct d'une donnée manquante.
Une vérification humaine avec le document original reste indispensable.

Chaque observation conserve une empreinte et les références du document, de sa
version, de l'extraction, de la page et de la citation. Un ajout identique répété
ne crée pas de doublon ; aucune édition ni suppression d'observation n'est proposée
par le prototype. Les observations sont incluses dans la sauvegarde du registre.
Les empreintes détectent certaines incohérences mais ne constituent pas une preuve
d'authenticité face à quelqu'un capable de modifier la base et les empreintes.

## Normalisation numérique explicite

Pour une observation contenant uniquement une valeur numérique compatible, un
utilisateur peut déclarer explicitement le séparateur décimal et le séparateur de
milliers. Par exemple, pour la valeur textuelle fictive `1 234,50` :

```sh
python -m sigma_documents normalize-add --observation-id IDENTIFIANT_OBSERVATION \
  --decimal-separator virgule --group-separator espace
python -m sigma_documents list-normalizations --observation-id IDENTIFIANT_OBSERVATION
python -m sigma_documents show-normalization --id IDENTIFIANT_NORMALISATION
```

Le résultat est `1234.50`, conservé sous forme de chaîne décimale exacte avec ses
zéros fractionnaires, sans nombre flottant ni arrondi. Les deux séparateurs sont
obligatoires : aucun format n'est deviné. Choix décimaux : `aucun`, `point`,
`virgule`. Choix de groupement : `aucun`, `point`, `virgule`, `espace`, `insecable`
ou `fine-insecable`. Si plusieurs interprétations sont possibles, elles restent des
hypothèses distinctes à examiner, jamais une valeur automatiquement validée.

La méthode vérifie la syntaxe, les groupements et certains signes ou fragments
numériques visiblement omis. Elle refuse les formats non pris en charge, notamment
les valeurs entre parenthèses, la notation scientifique et les symboles inclus dans
la valeur. Ces contrôles sont prudents et peuvent aussi refuser des textes ambigus ;
ils ne prouvent pas que le chiffre extrait est complet ou exact. Maximum : 256
chiffres par valeur. Les signes `+` et `-` font partie du texte à sélectionner.

La normalisation est liée à l'observation et à sa source, historisée et incluse dans
les sauvegardes. Elle reste `a_verifier` : aucune conversion de devise, de pourcentage
ou d'échelle (« milliers », « millions ») n'est effectuée ; aucun contexte manquant
n'est inventé. Il faut vérifier le document, le format, l'unité, le périmètre et la
période avant toute utilisation financière. Il n'existe pas encore de validation D1
complète ni de calcul de ratios.

## Référentiel candidat des émetteurs

Le prototype permet d'enregistrer manuellement une **identité candidate**, liée à
une extraction, une page et une citation exacte. Exemple fictif, après avoir importé
et extrait un document dont la page 1 contient exactement la citation indiquée :

```sh
python -m sigma_documents issuer-add --key alpha-local --name 'ALPHA SA' \
  --extraction-id IDENTIFIANT_EXTRACTION --page 1 \
  --quote 'Entreprise ALPHA SA publie un resultat : 100'
python -m sigma_documents list-issuers
python -m sigma_documents issuer-history --key alpha-local
```

La clé est un identifiant **local choisi par l'utilisateur**, unique dans ce registre ;
ce n'est ni un identifiant officiel ni un symbole boursier. Les espaces de début et
de fin sont supprimés et la clé reste sensible à la casse. Chaque émetteur reçoit
aussi un identifiant stable généré par SIGMA. Deux clés différentes peuvent désigner
la même entreprise : aucun rapprochement automatique des doublons réels n'est fait.
Aucune entreprise réelle n'est préchargée.

Le nom doit figurer exactement dans une citation unique de la page extraite, et
l'empreinte du document original est contrôlée avant l'enregistrement. La présence
d'un nom dans une citation ne prouve toutefois pas l'identité légale de l'émetteur,
l'autorité de la source ou sa cotation à la BRVM : le statut reste `a_verifier` et
la cotation `non_evalue`. La clé, le nom et la citation ne sont pas des validations
métier. Les périodes de validité sont inconnues ; `recorded_at` indique seulement
quand SIGMA a enregistré cette version.

Une correction nécessite la commande `issuer-revise` avec toutes les mêmes options ;
elle ajoute une version sans effacer l'ancienne. Une répétition identique ne crée
pas de nouvelle version. Les versions et leurs références sont incluses dans les
sauvegardes. Le registre ne gère pas encore les titres, les ISIN, les symboles ou
les radiations.

## Rattachement manuel d'observations

Après avoir créé l'émetteur candidat et l'observation, choisir **explicitement** la
version de l'émetteur et l'identifiant d'observation :

```sh
python -m sigma_documents issuer-link-add --key alpha-local --issuer-version 1 \
  --observation-id IDENTIFIANT_OBSERVATION
# Si identité et observation proviennent de versions documentaires distinctes :
python -m sigma_documents issuer-link-add --key alpha-local --issuer-version 1 \
  --observation-id IDENTIFIANT_OBSERVATION --allow-cross-document
python -m sigma_documents list-issuer-links --key alpha-local
python -m sigma_documents list-issuer-links --key alpha-local --issuer-version 1
python -m sigma_documents show-issuer-link --id IDENTIFIANT_LIEN
# En cas d'attribution erronée (action irréversible dans cette version) :
python -m sigma_documents issuer-link-invalidate --id IDENTIFIANT_LIEN \
  --reason 'Motif de la remise en cause'
```

Ce rattachement est une déclaration humaine, toujours `a_verifier`, et non une
validation. Par défaut, l'identité candidate et l'observation doivent provenir de la
**même version du même document** (source, identifiant, version et empreinte), même
si leurs extractions sont différentes. Pour associer des documents différents, ou
des versions différentes d'un même document, il faut autoriser explicitement le
rattachement avec `--allow-cross-document`, y compris en cas de répétition.
Cette option ne vérifie pas que les deux citations concernent la même entreprise.

Le lien enregistre les identifiants et empreintes de la version d'émetteur et de
l'observation, la date UTC et sa méthode. Un lien interdocuments (format 2) contient
séparément `issuer_document` et `observation_document`, chacun avec source,
identifiant, version, empreinte d'original, extraction et page. Les champs
`source`, `document_id`, `document_version` et `original_sha256` à la racine du lien
continuent de désigner le document de l'observation. Les liens historiques et les
nouveaux liens provenant d'une même version documentaire restent au format 1 sans
être réécrits. Les citations et leurs positions restent consultables par
`issuer-history` et `show-observation` et sont contrôlées par la chaîne de provenance.
Les deux originaux doivent être présents et intacts au moment de l'ajout, y compris
lors d'une répétition. Une répétition de la même association est sans effet ; les
liens existants ne changent pas lorsqu'une nouvelle version d'émetteur est créée.
Plusieurs émetteurs candidats peuvent être associés à une observation : le système
ne choisit pas le bon.

La présence dans le même document **ne prouve pas** que la valeur concerne cet
émetteur (filiales, comparaisons ou tableaux peuvent prêter à confusion), ni que sa
période ou son périmètre conviennent. Aucun contrôle financier ni validation humaine
de l'association n'est enregistré. L'absence de lien ne signifie ni valeur nulle ni
absence de données.

L'invalidation est une déclaration humaine avec un motif obligatoire, une date UTC,
un identifiant et une empreinte propres ; elle référence l'identifiant et l'empreinte
du lien d'origine, conservé sans modification. L'original archivé n'a pas besoin
d'être disponible pour invalider un lien, mais la chaîne de provenance enregistrée
doit être lisible et cohérente. La consultation et la liste affichent toujours le lien,
y compris invalidé : utiliser **`current_status`** (`a_verifier` ou `invalide`). Le
champ `link.status`, lui, décrit le statut initial historique et reste `a_verifier` ;
il ne doit pas être interprété comme l'état actuel. Le champ `invalidation` fournit
l'événement et son motif, ou `null` s'il n'y en a pas.

L'invalidation ne supprime ni ne modifie l'observation ou l'émetteur et ne met pas à
jour les diagnostics, notamment les rapports déjà enregistrés : ils n'évaluent pas
l'état de ce lien. Le motif est une déclaration libre, non une preuve ni un contrôle
financier. Aucune identité d'auteur n'est authentifiée. Éviter les données sensibles
dans le motif : il est stocké en clair et inclus dans les sauvegardes.

Dans cette version, **l'invalidation est irréversible par les commandes** : une
répétition avec le même motif ne crée pas de nouvel événement ; un autre motif est
refusé. Il n'y a ni modification du motif, ni réactivation, ni suppression, ni
recréation du même triplet émetteur/version/observation. Pour une attribution corrigée,
il faut créer un autre lien avec les références correctes ; ne pas contourner cela
en modifiant directement la base. Les
dates indiquent les enregistrements selon l'horloge locale et ne prouvent pas quand
l'erreur est apparue. Les empreintes détectent certaines corruptions, pas une
falsification coordonnée ; le registre reste destiné à un environnement local de
confiance.


## Vue descriptive d'un émetteur

Pour consulter ensemble les versions d'une identité candidate et ses liens :

```sh
python -m sigma_documents issuer-view --key alpha-local
# Limiter explicitement à une version de l'identité :
python -m sigma_documents issuer-view --key alpha-local --issuer-version 1
```

La sortie JSON présente les versions sélectionnées, puis chaque lien avec son
`current_status`, son invalidation éventuelle, l'observation complète (citation,
page et références de document) et toutes ses normalisations enregistrées. Les
liens invalidés sont **inclus**, pas présentés comme valides ; le filtre par version
ne les masque pas. Une même observation liée à plusieurs versions apparaît plusieurs
fois, une par lien. Aucune observation non liée n'est supposée appartenir à cet
émetteur. Une liste vide de normalisations signifie qu'aucune n'est enregistrée,
pas que la valeur est nulle ; un zéro textuel reste distinct d'une absence.

La vue ne choisit pas entre plusieurs interprétations numériques, ne fait aucun
calcul financier et ne comporte pas les diagnostics techniques historiques. Elle
ne prouve pas l'identité, la cotation ou l'attribution ; `financial_validation` reste
`non_evaluee`. Les liens interdocuments nécessitent une autorisation explicite,
comme expliqué ci-dessus. Cette commande ne crée pas de rapport sauvegardé : elle
compose les données dans **un seul instantané de lecture SQLite** ; `generated_at`
indique la fin de sa production, pas l'heure à laquelle l'information était connue.
Un changement ultérieur n'apparaît qu'en relançant la commande.

Les empreintes et références des éléments affichés sont contrôlées, mais la vue ne
relit pas l'original archivé et n'atteste ni son état actuel, ni l'authenticité des
données. Elle peut donc afficher une référence même si le fichier original a depuis
disparu ; utiliser les contrôles et sauvegardes dédiés pour examiner les originaux.
Le JSON peut contenir des citations ou motifs sensibles : protéger tout fichier
créé par redirection, qui n'est pas sauvegardé automatiquement par SIGMA.

## Diagnostic technique préliminaire

Pour une normalisation déjà enregistrée :

```sh
python -m sigma_documents quality-check --normalization-id IDENTIFIANT_NORMALISATION
```

Ce rapport vérifie notamment les liens entre normalisation, observation, extraction
et document ; l'empreinte actuelle de l'original ; les métadonnées, dates et contextes
renseignés ; les versions plus récentes et les autres interprétations enregistrées.
Il indique séparément ce qui est `conforme` à un contrôle technique, `renseigne`,
`non_renseigne`, `a_examiner`, `echec` ou `non_evalue`. Une information optionnelle
non renseignée n'est pas automatiquement une erreur ou une faiblesse économique.

**Ce n'est ni le moteur D1 complet, ni une validation financière, ni un score, ni
une recommandation.** Un contrôle technique `conforme` ne prouve pas l'authenticité
de la source, l'exactitude du PDF, l'association entre le libellé et le chiffre,
l'unité, la période ou la pertinence de la méthode. La qualification globale reste
`non_evaluee`. La fraîcheur, la qualité comptable et la revue humaine ne sont pas
évaluées ; aucun seuil ou score non calibré n'est appliqué.

`quality-check` décrit l'état observé au moment des contrôles, sans lecture atomique
de tous les éléments. Il n'enregistre pas le rapport. Pour conserver explicitement
un diagnostic et le consulter plus tard :

```sh
python -m sigma_documents quality-save --normalization-id IDENTIFIANT_NORMALISATION
python -m sigma_documents list-quality --normalization-id IDENTIFIANT_NORMALISATION
python -m sigma_documents show-quality --id IDENTIFIANT_RAPPORT
```

Chaque `quality-save` crée un rapport distinct avec son identifiant, ses dates,
la méthode, ses contrôles, les références et les empreintes de la chaîne. Une version
ou une interprétation ajoutée plus tard ne réécrit pas le rapport historique.
`show-quality` restitue le rapport enregistré sans refaire les contrôles ; utiliser
`quality-check` pour examiner l'état actuel. Les rapports enregistrés sont inclus
dans les sauvegardes, et leur intégrité et leurs références sont contrôlées lors
de la vérification. Ils restent `non_evaluee` même si certains contrôles réussissent.

Pendant `quality-save`, les écritures du registre utilisant SQLite sont bloquées
jusqu'à la fin du contrôle et de l'enregistrement. Cela ne protège pas contre un
programme externe modifiant directement les fichiers : le rapport reste le relevé
des contrôles effectués, pas un instantané complet ni une preuve d'authenticité.
Aucune édition ni suppression de rapport n'est proposée par le prototype. Une
modification directe de la base et de ses empreintes n'est pas empêchée.

Le code de sortie `0` de `quality-check` ou `quality-save` signifie seulement que
le rapport a été produit ou enregistré : il peut contenir des contrôles en `echec`.
Une chaîne illisible ou incohérente interrompt la commande. Si vous redirigez du
JSON vers un fichier, protégez et sauvegardez ce fichier séparément.

`quality-check`, `list-quality`, `show-quality`, `list-issuers`, `issuer-history`,
`list-issuer-links`, `show-issuer-link` et `issuer-view` ouvrent le registre en lecture seule ;
SQLite peut créer des fichiers techniques de journalisation selon sa configuration.
Ils refusent un ancien schéma plutôt que de le migrer : sauvegarder d'abord le registre,
puis utiliser une commande normale de la version actuelle pour déclencher la migration.

## Sauvegarde et restauration locales

Les sauvegardes contiennent les documents, leurs métadonnées, les extractions,
les observations, les normalisations, les diagnostics, les émetteurs candidats
avec leurs versions, les liens manuels et leurs invalidations : les conserver
à un emplacement protégé, **hors du dépôt Git**, idéalement sur un support distinct.
Elles ne sont ni chiffrées ni automatiques. Le répertoire parent doit exister et
chaque destination doit être un nouveau répertoire, jamais un registre existant.

```sh
# Les chemins ci-dessous sont des exemples ; adapter le nom de la sauvegarde.
mkdir -p "$HOME/sigma-sauvegardes"
python -m sigma_documents backup "$HOME/sigma-sauvegardes/copie-01"
python -m sigma_documents verify-backup "$HOME/sigma-sauvegardes/copie-01"
python -m sigma_documents restore "$HOME/sigma-sauvegardes/copie-01" "$HOME/sigma-restaure-01"
python -m sigma_documents --storage "$HOME/sigma-restaure-01" list
```

`backup` utilise le registre `.sigma-data/` par défaut ; pour un autre registre,
placer `--storage /chemin/registre` avant `backup`. L'opération prend un instantané
SQLite cohérent et copie les originaux référencés par les versions, tout en
bloquant les écritures du registre pendant la copie. Les fichiers temporaires et
objets non référencés ne sont pas sauvegardés. Un manifeste et les empreintes
SHA-256 permettent de détecter des corruptions ; ils ne prouvent pas l'authenticité
si quelqu'un peut modifier à la fois les fichiers et le manifeste.

`verify-backup` contrôle le manifeste, la base, les extractions, les observations,
les normalisations, les diagnostics, les versions d'émetteurs, leurs liens, les
invalidations et leurs ancrages, ainsi que les originaux, sans restaurer ni réexécuter les diagnostics historiques.
`restore` vérifie la sauvegarde, la copie, revérifie la copie et la publie dans un
nouveau répertoire. Les erreurs ordinaires ne doivent pas laisser de destination
partielle ; un arrêt brutal peut laisser un répertoire temporaire ou une
destination réservée vide. Les opérations supposent un stockage local de confiance :
elles ne protègent pas contre les modifications directes par d'autres programmes,
ni contre les pannes du support.
La restauration a été testée avec des données synthétiques sous Linux ; cela ne
constitue pas une validation complète de reprise après sinistre.

## Limites de ce premier lot

- Stockage sur une machine locale de confiance, sans authentification ni chiffrement.
- Une version enregistrée indique quand SIGMA l'a enregistrée (`recorded_at`, UTC),
  en plus de la période et de la date d'acquisition déclarées. Cela ne prouve pas
  l'heure à laquelle l'information était connue avant son import.
- Une transaction SQLite empêche la publication d'une version partielle en cas
  d'erreur ordinaire ; une interruption brutale peut laisser un fichier temporaire
  ou un objet non référencé. Aucune restauration après sinistre n'a été validée.
- Pas d'OCR, d'analyse D1–D5, de données de marché, de portefeuille, d'API,
  d'interface web d'écriture, de sauvegarde automatique ou de mise en production.
