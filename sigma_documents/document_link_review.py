"""Targeted manual invalidation of current links to a specific document version."""
from __future__ import annotations

import argparse
import hashlib
import hmac
import re
import json
import sqlite3
import sys
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .issuer_observations import _invalidation_payload, _load_link, _with_status
from .store import DocumentStore, RegistryError, _required


def review_document_links(store: DocumentStore, issuer_key: str, source: str, document_id: str,
                          document_version: int, *, apply: bool = False,
                          reason: str | None = None, expected_selection: str | None = None) -> dict[str, Any]:
    """Inspect or invalidate existing links, atomically and only for a specific issuer/document.

    Invalidation is permanent through the interface. This does not quarantine the
    document or stop later links to it; it does not detect identity conflicts.
    """
    issuer_key = _required(issuer_key, "La clé locale de l'émetteur")
    source = _required(source, "La source")
    document_id = _required(document_id, "L'identifiant du document")
    if isinstance(document_version, bool) or not isinstance(document_version, int) or document_version < 1:
        raise RegistryError("La version du document doit être un entier strictement positif.")
    if not isinstance(apply, bool):
        raise RegistryError("Le mode d'application doit être explicite.")
    if apply:
        store._assert_writable()
        reason = _required(reason, "Le motif d'invalidation")
        if not isinstance(expected_selection, str) or not re.fullmatch(r"[0-9a-f]{64}", expected_selection):
            raise RegistryError("L'empreinte de sélection issue de l'aperçu est obligatoire.")
    elif expected_selection is not None:
        raise RegistryError("L'empreinte de sélection ne s'utilise qu'en application.")
    elif reason is not None:
        reason = _required(reason, "Le motif d'invalidation")

    with closing(store._connect()) as db:
        if not apply:
            db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
        try:
            issuer = db.execute("SELECT id FROM issuers WHERE local_key = ?", (issuer_key,)).fetchone()
            if issuer is None:
                raise RegistryError("Émetteur introuvable.")
            document = db.execute(
                """SELECT v.sha256 FROM versions v JOIN documents d ON d.id = v.document_id
                   WHERE d.source = ? AND d.external_id = ? AND v.version = ?""",
                (source, document_id, document_version)).fetchone()
            if document is None:
                raise RegistryError("Version du document introuvable.")
            links = []
            for row in db.execute(
                """SELECT l.id FROM issuer_observation_links l
                   JOIN observations o ON o.id = l.observation_id
                   JOIN extractions e ON e.id = o.extraction_id
                   JOIN versions v ON v.id = e.version_id
                   JOIN documents d ON d.id = v.document_id
                   WHERE l.issuer_id = ? AND d.source = ? AND d.external_id = ? AND v.version = ?
                   ORDER BY l.recorded_at, l.id""",
                (issuer["id"], source, document_id, document_version)).fetchall():
                link = _with_status(db, _load_link(db, row["id"]))
                data = link["link"]
                if (data["source"], data["document_id"], data["document_version"], data["original_sha256"]) == (
                        source, document_id, document_version, document["sha256"]):
                    links.append(link)
            selection = {"issuer_id": issuer["id"], "source": source, "document_id": document_id,
                         "version": document_version, "original_sha256": document["sha256"],
                         "links": [{"id": link["id"], "link_sha256": link["link_sha256"],
                                    "status": link["current_status"],
                                    "invalidation_sha256": link["invalidation"]["invalidation_sha256"]
                                        if link["invalidation"] else None} for link in links]}
            selection_sha256 = hashlib.sha256(json.dumps(selection, ensure_ascii=False, sort_keys=True,
                                              separators=(",", ":")).encode("utf-8")).hexdigest()
            if apply and not hmac.compare_digest(selection_sha256, expected_selection):
                raise RegistryError("La sélection a changé depuis l'aperçu ; recommencer la revue.")
            # Validate every affected record before any mutation; the transaction
            # protects selection and insertion against concurrent link writers.
            invalidated = 0
            if apply:
                for link in links:
                    if link["current_status"] == "invalide":
                        continue
                    event_id = str(uuid.uuid4())
                    at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
                    payload_data = _invalidation_payload(event_id, at, link, reason)
                    payload = json.dumps(payload_data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                    db.execute("""INSERT INTO issuer_link_invalidations (id, link_id, payload, sha256, recorded_at)
                                  VALUES (?, ?, ?, ?, ?)""",
                               (event_id, link["id"], payload, hashlib.sha256(payload.encode("utf-8")).hexdigest(), at))
                    invalidated += 1
                links = [_with_status(db, _load_link(db, link["id"])) for link in links]
            result = {
                "schema_version": 1,
                "method": "revue_manuelle_liens_document_v1",
                "issuer_key": issuer_key,
                "document": {"source": source, "document_id": document_id,
                             "version": document_version, "sha256": document["sha256"]},
                "applied": apply,
                "selection_sha256": selection_sha256,
                "newly_invalidated": invalidated,
                "links": links,
                "limitations": [
                    "Sélection manuelle : aucun conflit d'identité n'est détecté automatiquement.",
                    "Invalidation irréversible par l'interface ; vérifier la sélection et le motif avant application.",
                    "Les nouveaux liens créés après cette opération ne sont pas bloqués ; ce n'est pas une quarantaine.",
                    "Les observations et les liens d'autres documents ou émetteurs restent inchangés.",
                ],
            }
            if apply:
                db.commit()
            return result
        except BaseException:
            db.rollback()
            raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prévisualiser puis invalider les liens d'un émetteur vers une version documentaire.")
    parser.add_argument("--storage", type=Path, default=Path(".sigma-data"))
    parser.add_argument("--issuer", required=True)
    parser.add_argument("--source", required=True)
    parser.add_argument("--document-id", required=True)
    parser.add_argument("--version", type=int, required=True)
    parser.add_argument("--apply", action="store_true", help="Appliquer l'invalidation irréversible ; exige --reason.")
    parser.add_argument("--reason")
    parser.add_argument("--selection-sha256", help="Empreinte retournée par l'aperçu obligatoire avec --apply.")
    args = parser.parse_args(argv)
    try:
        result = review_document_links(DocumentStore(args.storage, read_only=not args.apply),
                                       args.issuer, args.source, args.document_id, args.version,
                                       apply=args.apply, reason=args.reason, expected_selection=args.selection_sha256)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError, sqlite3.Error) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
