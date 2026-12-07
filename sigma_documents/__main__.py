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
        elif args.command in ("extract-text", "extract-save", "list-extractions", "show-extraction"):
            if not (args.storage / "registry.sqlite3").is_file():
                raise RegistryError("Registre introuvable.")
            store = DocumentStore(args.storage)
            if args.command == "extract-text":
                result = extract_pdf_text(store, args.source, args.document_id, args.version)
            elif args.command == "extract-save":
                result = save_extraction(store, args.source, args.document_id, args.version)
            elif args.command == "list-extractions":
                result = list_extractions(store, args.source, args.document_id)
            else:
                result = get_extraction(store, args.id)
        else:
            result = DocumentStore(args.storage).history(args.source, args.document_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError, sqlite3.Error) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
