# Revue ciblée des liens d'un document

Après la découverte d'un fichier BIDC classé dans un dossier BIIC par une source
tierce, nous avons ajouté une opération **manuelle** utilisant les invalidations de
liens existantes. Elle vise les liens déjà créés entre un émetteur choisi et une
version documentaire précise (source, identifiant, version et empreinte). Elle ne
supprime ni le document ni les observations, et ne modifie pas les liens d'autres
émetteurs ou d'autres documents. Toutes les versions de l'identité de cet émetteur
sont incluses dans la sélection.

## Comment ça marche

D'abord prévisualiser, puis seulement si les liens et le motif ont été contrôlés,
appliquer. Les identifiants ci-dessous sont des exemples fictifs :

```sh
python -m sigma_documents.document_link_review --storage .sigma-data \
  --issuer alpha --source exemple --document-id rapport --version 1
python -m sigma_documents.document_link_review --storage .sigma-data \
  --issuer alpha --source exemple --document-id rapport --version 1 \
  --apply --reason "Document d'un autre émetteur" \
  --selection-sha256 EMPREINTE_RETOURNEE_PAR_APERCU
```

L'aperçu ne modifie pas le registre. L'application crée un événement d'invalidation
pour chaque lien actif, avec motif et empreinte ; elle est atomique et répétable
sans dupliquer ces événements. L'application exige l'empreinte de l'aperçu : si
la sélection ou ses statuts ont changé entre-temps, elle est refusée et il faut
refaire l'aperçu. Les liens déjà invalidés conservent leur motif initial. **L'invalidation est irréversible par l'interface actuelle** : ne pas
l'appliquer tant que l'identité, la version et les liens ne sont pas établis.
Le pilote sectoriel refuse les liens invalidés ; la vue technique les montre toujours
avec leur statut, pour conserver la traçabilité. Les sauvegardes conservent ces
événements et les vérifient avec les mécanismes déjà existants.

## Limites importantes

- Il s'agit d'une mesure ciblée **après identification manuelle** d'un problème ;
  aucun algorithme de reconnaissance d'émetteur n'est fourni.
- **Ce n'est pas une quarantaine persistante** : de nouveaux liens vers le même
  document restent possibles après l'opération. Il faut les surveiller ; une future
  quarantaine devra être versionnée, contrôlée sur toutes les voies de création et
  de calcul, réversible avec historique, et testée avant toute promesse de protection.
- L'opération n'assure pas que les autres liens ou données sont corrects et ne
  bloque pas l'ensemble de la fiche ; seules les associations sélectionnées sont
  invalidées. L'identité mentionnée dans un document peut être celle d'une filiale,
  d'un concurrent ou d'un tableau comparatif : l'occurrence d'un nom seule ne suffit
  pas pour conclure.
- Le cas BIDC/BIIC n'a pas été importé dans le registre : **aucun document réel n'a
  été invalidé ici**. Les tests sont synthétiques et comprennent un cas analogue,
  mais ne prouvent pas le comportement sur toutes les données réelles.

Le CDC est consulté notamment pour la traçabilité (p. 13), la distinction des
périmètres (p. 8) et les cas de sources contradictoires (p. 27) ; ces tests ne
constituent pas l'acceptation globale du produit.
