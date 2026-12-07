"""Command-line access to the local document registry."""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from .backup import create_backup, restore_backup, verify_backup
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
        else:
            result = DocumentStore(args.storage).history(args.source, args.document_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError, sqlite3.Error) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
