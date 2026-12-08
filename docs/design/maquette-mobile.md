# SIGMA BRVM — proposition de design mobile

Document de travail, à valider avec l'utilisateur ; ce n'est ni un design final,
ni une certification WCAG. Il se fonde sur le CDC (partie II, pages 6–7) et les
références visuelles fournies. La maquette est indépendante du registre et des
écrans de consultation documentaire existants.

## Navigation et architecture

- Une seule barre de navigation primaire : Accueil, Décisions, Portefeuille, Marché.
  Accueil est l'entrée vers le centre de commande ; les trois autres espaces sont
  ceux définis par le CDC. Les cartes d'état de l'accueil sont informatives, pas
  une deuxième série de raccourcis.
- Les liens naviguent entre les quatre écrans. Les écrans autres que l'accueil
  présentent explicitement des fonctionnalités à venir. Aucun portefeuille,
  cours, graphique, décision ou résultat n'est simulé.
- L'interface est conçue d'abord pour une largeur mobile, avec zone de sécurité
  pour l'indicateur inférieur ; elle est limitée à 540 px sur écran plus large.
  La grille de 12 colonnes montrée en référence n'est pas imposée sur mobile.

## Jetons candidats

- Couleur d'identité : bleu nuit `#0B1F44`, or `#D4AF37`, bleu d'interaction
  `#1D55C0` (adapté pour le contraste sur fond blanc), fond `#F3F5F9`.
  Les couleurs sémantiques restent à spécifier avec leurs états et libellés ;
  vert et rouge ne signifient pas automatiquement acheter ou vendre.
- Police candidate **Urbanist**, poids variables ; secours système sans-serif.
  Fichier latin inclus localement, licence SIL OFL 1.1 fournie à côté. Aucune
  requête vers un service de polices. Les chiffres sont tabulaires dans les
  emplacements financiers ; les futurs composants financiers devront le vérifier.
- Espacements : 4, 8, 12, 16, 24, 32, 48, 64 px, conformément à l'échelle
  candidate du CDC. Des espacements intermédiaires ponctuels sont utilisés pour
  les détails ; la grille et les tailles finales restent à tester.
- Corps 16 px, titres 30/23/20 px selon le niveau, taille des textes secondaires
  à évaluer avec les personnes qui utiliseront l'interface. Cibles des onglets :
  hauteur minimale 56 px, largeur variable selon l'écran.
- Thèmes clair et sombre : variantes distinctes via la préférence système ;
  états de focus visibles, repère textuel de la page courante et lien d'évitement.
  Les valeurs de contraste de quelques paires ont été calculées, mais **aucun
  audit WCAG ni test VoiceOver/iPhone n'a encore été réalisé**.

## Limites et prochaines vérifications

Cette maquette locale ne lit, ne stocke et n'envoie aucune donnée personnelle.
Elle ne remplace pas la consultation du registre ni l'interface finale. La
navigation et la structure HTML ont des tests automatisés ; il reste à tester
le rendu sur iPhone/Safari, le zoom texte, VoiceOver, les claviers, les contrastes
de tous les états, les tailles de cibles et les parcours sur plusieurs appareils.
Le moteur financier, les valeurs de marché et le portefeuille ne sont pas
implémentés par cette maquette. Il faut valider les besoins et les écrans avec
l'utilisateur avant de brancher les données et développer les fonctions.
