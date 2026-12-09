"""Command-line access to the local document registry."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .backup import create_backup, restore_backup, verify_backup
from .extraction import extract_pdf_text
from .extraction_store import get_extraction, list_extractions, save_extraction
from .observations import get_observation, list_observations, save_observation
from .normalization import get_normalization, list_normalizations, save_normalization
from .quality import quality_report
from .quality_history import get_quality_report, list_quality_reports, save_quality_report
from .issuers import issuer_history, list_issuers, save_issuer
from .issuer_observations import get_link, invalidate_link, list_links, save_link
from .issuer_view import issuer_view
from .store import DocumentStore, Metadata, RegistryError


def _metadata_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("file", type=Path, help="Fichier original local")
    parser.add_argument("--source", required=True, help="Identifiant stable de la source")
    parser.add_argument("--document-id", required=True, help="Identifiant dans la source")
    parser.add_argument("--title", required=True, help="Titre du document")
    parser.add_argument("--acquired", required=True, help="Date d'acquisition AAAA-MM-JJ")
    parser.add_argument("--published", help="Date de publication AAAA-MM-JJ, si connue")
    parser.add_argument("--period-start", help="Début de période AAAA-MM-JJ, si connu")
    parser.add_argument("--period-end", help="Fin de période AAAA-MM-JJ, si connue")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Registre documentaire local SIGMA BRVM")
    parser.add_argument("--storage", type=Path, default=Path(".sigma-data"),
                        help="Répertoire de stockage local (défaut : .sigma-data)")
    commands = parser.add_subparsers(dest="command", required=True)
    _metadata_options(commands.add_parser("register", help="Enregistrer un document"))
    _metadata_options(commands.add_parser("revise", help="Ajouter une version explicitement"))
    commands.add_parser("list", help="Lister les documents")
    show = commands.add_parser("show", help="Voir l'historique d'un document")
    show.add_argument("--source", required=True)
    show.add_argument("--document-id", required=True)
    extract = commands.add_parser("extract-text", help="Extraire le texte brut d'un PDF enregistré")
    extract.add_argument("--source", required=True)
    extract.add_argument("--document-id", required=True)
    extract.add_argument("--version", type=int, help="Version du document (défaut : dernière)")
    extract_save = commands.add_parser("extract-save", help="Extraire et conserver une extraction brute")
    extract_save.add_argument("--source", required=True)
    extract_save.add_argument("--document-id", required=True)
    extract_save.add_argument("--version", type=int, help="Version du document (défaut : dernière)")
    extraction_list = commands.add_parser("list-extractions", help="Lister les extractions enregistrées")
    extraction_list.add_argument("--source", required=True)
    extraction_list.add_argument("--document-id", required=True)
    extraction_show = commands.add_parser("show-extraction", help="Consulter une extraction enregistrée")
    extraction_show.add_argument("--id", required=True, help="Identifiant de l'extraction")
    observe = commands.add_parser("observe-add", help="Enregistrer une observation textuelle à vérifier")
    observe.add_argument("--extraction-id", required=True)
    observe.add_argument("--page", type=int, required=True, help="Numéro de page à partir de 1")
    observe.add_argument("--quote", required=True, help="Citation exacte et unique sur la page")
    observe.add_argument("--label", required=True, help="Libellé exact présent dans la citation")
    observe.add_argument("--value", required=True, help="Valeur textuelle exacte présente dans la citation")
    observe.add_argument("--unit-text", help="Unité textuelle exacte, si présente dans la citation")
    observe.add_argument("--period-text", help="Période textuelle exacte, si présente dans la citation")
    observe.add_argument("--scope-text", help="Périmètre textuel exact, si présent dans la citation")
    observation_list = commands.add_parser("list-observations", help="Lister les observations d'une extraction")
    observation_list.add_argument("--extraction-id", required=True)
    observation_show = commands.add_parser("show-observation", help="Consulter une observation")
    observation_show.add_argument("--id", required=True)
    normalize = commands.add_parser("normalize-add", help="Normaliser une observation numérique à vérifier")
    normalize.add_argument("--observation-id", required=True)
    normalize.add_argument("--decimal-separator", required=True, choices=("aucun", "point", "virgule"))
    normalize.add_argument("--group-separator", required=True,
                           choices=("aucun", "point", "virgule", "espace", "insecable", "fine-insecable"))
    normalization_list = commands.add_parser("list-normalizations", help="Lister les normalisations d'une observation")
    normalization_list.add_argument("--observation-id", required=True)
    normalization_show = commands.add_parser("show-normalization", help="Consulter une normalisation")
    normalization_show.add_argument("--id", required=True)
    quality = commands.add_parser("quality-check", help="Diagnostic technique d'un candidat numérique")
    quality.add_argument("--normalization-id", required=True)
    quality_save = commands.add_parser("quality-save", help="Enregistrer un diagnostic technique")
    quality_save.add_argument("--normalization-id", required=True)
    quality_list = commands.add_parser("list-quality", help="Lister les diagnostics enregistrés")
    quality_list.add_argument("--normalization-id", required=True)
    quality_show = commands.add_parser("show-quality", help="Consulter un diagnostic enregistré")
    quality_show.add_argument("--id", required=True)
    for name in ("issuer-add", "issuer-revise"):
        issuer = commands.add_parser(name, help="Enregistrer un émetteur candidat" if name == "issuer-add" else "Ajouter une version d'émetteur")
        issuer.add_argument("--key", required=True, help="Clé locale, non officielle")
        issuer.add_argument("--name", required=True, help="Nom exact présent dans la citation")
        issuer.add_argument("--extraction-id", required=True)
        issuer.add_argument("--page", type=int, required=True)
        issuer.add_argument("--quote", required=True, help="Citation exacte et unique sur la page")
    commands.add_parser("list-issuers", help="Lister les émetteurs candidats")
    issuer_show = commands.add_parser("issuer-history", help="Consulter l'historique d'un émetteur")
    issuer_show.add_argument("--key", required=True)
    link = commands.add_parser("issuer-link-add", help="Rattacher manuellement une observation à un émetteur candidat")
    link.add_argument("--key", required=True, help="Clé locale de l'émetteur")
    link.add_argument("--issuer-version", type=int, required=True, help="Version exacte de l'émetteur")
    link.add_argument("--observation-id", required=True)
    link.add_argument("--allow-cross-document", action="store_true",
                      help="Autoriser explicitement des versions documentaires différentes")
    links = commands.add_parser("list-issuer-links", help="Lister les rattachements d'un émetteur")
    links.add_argument("--key", required=True)
    links.add_argument("--issuer-version", type=int, help="Filtrer par version exacte")
    link_show = commands.add_parser("show-issuer-link", help="Consulter un rattachement")
    link_show.add_argument("--id", required=True)
    view = commands.add_parser("issuer-view", help="Vue descriptive des données liées à un émetteur")
    view.add_argument("--key", required=True)
    view.add_argument("--issuer-version", type=int, help="Filtrer par version exacte")
    invalidate = commands.add_parser("issuer-link-invalidate", help="Invalider manuellement un rattachement")
    invalidate.add_argument("--id", required=True, help="Identifiant du lien")
    invalidate.add_argument("--reason", required=True, help="Motif de l'invalidation")
    backup = commands.add_parser("backup", help="Sauvegarder le registre local")
    backup.add_argument("destination", type=Path, help="Nouveau répertoire de sauvegarde")
    verify = commands.add_parser("verify-backup", help="Vérifier une sauvegarde")
    verify.add_argument("backup", type=Path, help="Répertoire de sauvegarde")
    restore = commands.add_parser("restore", help="Restaurer vers un nouveau répertoire")
    restore.add_argument("backup", type=Path, help="Répertoire de sauvegarde")
    restore.add_argument("destination", type=Path, help="Nouveau répertoire de registre")
    args = parser.parse_args(argv)

    try:
        if args.command == "backup":
            result = create_backup(args.storage, args.destination)
        elif args.command == "verify-backup":
            result = verify_backup(args.backup)
        elif args.command == "restore":
            result = restore_backup(args.backup, args.destination)
        elif args.command in ("register", "revise"):
            store = DocumentStore(args.storage)
            metadata = Metadata(args.source, args.document_id, args.title, args.acquired,
                                args.published, args.period_start, args.period_end)
            result = store.save(args.file, metadata, revise=args.command == "revise")
        elif args.command == "list":
            result = DocumentStore(args.storage).list_documents()
        elif args.command in ("extract-text", "extract-save", "list-extractions", "show-extraction",
                              "observe-add", "list-observations", "show-observation",
                              "normalize-add", "list-normalizations", "show-normalization", "quality-check",
                              "quality-save", "list-quality", "show-quality",
                              "issuer-add", "issuer-revise", "list-issuers", "issuer-history",
                              "issuer-link-add", "issuer-link-invalidate", "list-issuer-links", "show-issuer-link", "issuer-view"):
            if not (args.storage / "registry.sqlite3").is_file():
                raise RegistryError("Registre introuvable.")
            store = DocumentStore(args.storage, read_only=(args.command in ("quality-check", "list-quality", "show-quality",
                                                                            "list-issuers", "issuer-history",
                                                                            "list-issuer-links", "show-issuer-link", "issuer-view")))
            if args.command == "extract-text":
                result = extract_pdf_text(store, args.source, args.document_id, args.version)
            elif args.command == "extract-save":
                result = save_extraction(store, args.source, args.document_id, args.version)
            elif args.command == "list-extractions":
                result = list_extractions(store, args.source, args.document_id)
            elif args.command == "show-extraction":
                result = get_extraction(store, args.id)
            elif args.command == "observe-add":
                result = save_observation(store, args.extraction_id, args.page, args.quote,
                                          args.label, args.value, unit_text=args.unit_text,
                                          period_text=args.period_text, scope_text=args.scope_text)
            elif args.command == "list-observations":
                result = list_observations(store, args.extraction_id)
            elif args.command == "show-observation":
                result = get_observation(store, args.id)
            elif args.command == "normalize-add":
                result = save_normalization(store, args.observation_id, args.decimal_separator,
                                            args.group_separator)
            elif args.command == "list-normalizations":
                result = list_normalizations(store, args.observation_id)
            elif args.command == "show-normalization":
                result = get_normalization(store, args.id)
            elif args.command == "quality-check":
                result = quality_report(store, args.normalization_id)
            elif args.command == "quality-save":
                result = save_quality_report(store, args.normalization_id)
            elif args.command == "list-quality":
                result = list_quality_reports(store, args.normalization_id)
            elif args.command == "show-quality":
                result = get_quality_report(store, args.id)
            elif args.command in ("issuer-add", "issuer-revise"):
                result = save_issuer(store, args.key, args.name, args.extraction_id, args.page,
                                     args.quote, revise=(args.command == "issuer-revise"))
            elif args.command == "list-issuers":
                result = list_issuers(store)
            elif args.command == "issuer-history":
                result = issuer_history(store, args.key)
            elif args.command == "issuer-link-add":
                result = save_link(store, args.key, args.issuer_version, args.observation_id,
                                   allow_cross_document=args.allow_cross_document)
            elif args.command == "issuer-view":
                result = issuer_view(store, args.key, args.issuer_version)
            elif args.command == "issuer-link-invalidate":
                result = invalidate_link(store, args.id, args.reason)
            elif args.command == "list-issuer-links":
                result = list_links(store, args.key, args.issuer_version)
            else:
                result = get_link(store, args.id)
        else:
            result = DocumentStore(args.storage).history(args.source, args.document_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError, sqlite3.Error) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
