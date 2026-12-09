# OCR local sur une page PDF : prototype de revue

## Ce qui fonctionne

SIGMA peut désormais, **sur demande explicite et une page à la fois**, rendre en image un PDF enregistré dans son registre local, puis lancer un OCR local expérimental. L'outil vérifie l'empreinte de l'original, ne modifie ni le document ni le registre, et renvoie les blocs reconnus avec leurs polygones dans les pixels de l'image rendue. Une image PNG de revue peut être enregistrée à part ; son empreinte permet de la rapprocher du résultat OCR. Elle peut contenir des informations sensibles.

Le résultat inclut la version de PyMuPDF, la version et l'empreinte des modèles OCR, l'empreinte de leur configuration et les versions des dépendances. Les coordonnées sont relatives à l'image rendue, orientation affichée, origine en haut à gauche — **pas** aux coordonnées non tournées de `pdf_layout`. Le score est une sortie du moteur, pas la probabilité qu'une donnée financière soit correcte. Le moteur peut filtrer des résultats à faible score et réduire les images ; une boîte manquante n'est pas une preuve d'absence de donnée.

L'outil ne reconstitue pas les tableaux, ne décide pas quelle colonne correspond à quelle année, ne détermine ni unité ni identité et ne crée aucune observation. Tout reste `non_evaluee` même si le score est élevé ; un humain doit vérifier le PDF original visuellement. Des limites de taille du PDF, de pixels et de nombre de résultats réduisent les risques de ressources excessives ; elles ne constituent pas un bac à sable pour documents malveillants.

## Essai réel, mais uniquement synthétique

L'essai réalisé ici a utilisé un PDF **entièrement fictif**, obtenu en transformant une page de test en image puis en l'insérant dans un nouveau PDF sans couche texte. À 144 DPI, l'OCR a retrouvé les deux en-têtes d'année et les six nombres des trois lignes fictives, avec leurs parenthèses. Il a néanmoins supprimé les espaces internes de certains nombres et fusionné les mots de deux titres ; un score élevé n'a pas évité cette perte de structure. C'est une observation sur une seule page propre, **pas une mesure de précision générale**, ni un essai sur le scan BOA Bénin.

Le test d'intégration facultatif `test_real_ocr_synthetic_image_only` recrée un PDF image sans texte et vérifie le passage réel dans le moteur, l'empreinte de l'image et le refus d'écrasement. Les autres tests utilisent un moteur simulé pour les limites, la rotation, les coordonnées et les fichiers modifiés. Aucune performance réelle sur des scans financiers BRVM n'est encore établie.

## Installation et utilisation expérimentales

Le moteur n'est pas une dépendance obligatoire du projet. Un environnement isolé est recommandé pour éviter les collisions de paquets OpenCV :

```sh
python -m venv .venv
.venv/bin/python -m pip install 'PyMuPDF>=1.24,<2' 'pytest>=7,<10' 'rapidocr-onnxruntime==1.4.4'
# RapidOCR dépend d'opencv-python ; le remplacer par la variante sans interface graphique
# dans les environnements sans libGL. Réinstaller headless après la désinstallation,
# car les deux distributions partagent le module cv2.
.venv/bin/python -m pip uninstall -y opencv-python
.venv/bin/python -m pip install --force-reinstall 'opencv-python-headless==4.12.0.88'
SIGMA_TEST_OCR=1 PYTHONPATH=$PWD .venv/bin/python -m pytest -q tests/test_ocr_page.py
```

L'installation télécharge des dépendances et des modèles : vérifier leurs licences et leur intégrité avant un déploiement. Les métadonnées consultées annoncent Apache-2.0 pour RapidOCR, MIT pour ONNX Runtime, Apache-2.0 pour OpenCV headless et AGPL-3.0 ou licence commerciale pour PyMuPDF ; les droits précis des modèles et leur compatibilité avec le produit restent à examiner. Le modèle fourni par défaut est multilingue à dominante chinoise ; sa couverture du français et des états financiers n'est pas établie. Les modèles ne sont pas copiés dans le dépôt.

Une fois un document réellement obtenu et enregistré **avec les droits appropriés**, la commande suivante travaille hors ligne. Les valeurs entre chevrons sont à remplacer par les identifiants réels du registre, pas par le nom d'une société supposée :

```sh
.venv/bin/python -m sigma_documents.ocr_page \
  --storage .sigma-data/registre --source <source> --document-id <id> --version 1 \
  --page 1 --dpi 144 --image-output .sigma-data/page-revue.png \
  > .sigma-data/ocr-page.json
```

Le PNG doit être un **nouveau fichier hors du répertoire du registre** ; l'outil refuse l'écrasement et le placement dans l'archive. Les sorties doivent rester protégées et hors Git si leur contenu est soumis à des droits ou sensible. La sortie JSON peut être produite sans image en omettant `--image-output`. Le moteur utilise un seul thread par niveau ; de 72 à 200 DPI sont acceptés, avec un plafond de 20 millions de pixels et 20 Mo pour le PDF. Une page non exploitable ou un original altéré interrompt l'opération, sans promotion d'une autre page.

## Limites et suite

Le [PDF BOA Bénin 2025](https://www.brvm.org/sites/default/files/20260415_-_etats_financiers_-_exercice_2025_-_boa_bn.pdf) a été lu sous forme de rendu texte web, mais n'est pas disponible comme original archivé dans cet environnement ; l'OCR ne lui a donc pas été appliqué. Continuer à chercher un accès et les droits appropriés, puis comparer page par page l'image originale, l'OCR et les valeurs relevées dans le [pilote BOA](pilote-sonatel-boa-extraction-2026-12.md). Mesurer en particulier les erreurs de colonne, de chiffres, de signes, d'unités et d'identité. Un simple rapprochement arithmétique ne suffit pas à valider une cellule ou un état.

**Suite :** un premier essai sur un vrai PDF BOA Bénin **2021**, sans texte extractible et provenant d'un miroir tiers, est documenté dans [l'essai OCR 2021](ocr-boa-2021-premier-essai-2026-12.md). Il ne remplace pas le contrôle du PDF BOA Bénin 2025 évoqué ci-dessus.
