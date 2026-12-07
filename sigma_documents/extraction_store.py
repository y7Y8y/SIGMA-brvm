"""Persist raw extractions separately from originals, with version provenance."""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from .extraction import extract_pdf_text
from .store import DocumentStore, RegistryError, _required


def _decode(payload: str, digest: str, source: str, document_id: str,
            version: int, original_digest: str) -> dict[str, Any]:
    if not isinstance(original_digest, str) or not re.fullmatch(r"[0-9a-f]{64}", original_digest):
        raise RegistryError("Empreinte de l'original invalide dans le registre.")
    if not isinstance(payload, str) or not isinstance(digest, str):
        raise RegistryError("Extraction enregistrée invalide.")
    if hashlib.sha256(payload.encode("utf-8")).hexdigest() != digest:
        raise RegistryError("Empreinte de l'extraction enregistrée incorrecte.")
    try:
        result = json.loads(payload)
        doc = result["document"]
        if (not isinstance(result, dict) or not isinstance(doc, dict) or
                doc["source"] != source or doc["document_id"] != document_id or
                doc["version"] != version or doc["sha256"] != original_digest or
                not isinstance(result["extraction"], dict) or
                not isinstance(result["pages"], list)):
            raise ValueError
    except (ValueError, TypeError, KeyError) as exc:
        raise RegistryError("Provenance ou contenu de l'extraction incohérent.") from exc
    return result


def _row_to_record(row: Any, *, include_result: bool) -> dict[str, Any]:
    result = _decode(row["payload"], row["extraction_sha256"], row["source"],
                     row["document_id"], row["document_version"], row["original_sha256"])
    record = {
        "id": row["id"],
        "source": row["source"],
        "document_id": row["document_id"],
        "document_version": row["document_version"],
        "original_sha256": row["original_sha256"],
        "extraction_sha256": row["extraction_sha256"],
        "saved_at": row["saved_at"],
    }
    if include_result:
        record["result"] = result
    return record


_SELECT = """SELECT e.id, e.payload, e.sha256 AS extraction_sha256, e.saved_at,
                    d.source, d.external_id AS document_id, v.version AS document_version,
                    v.sha256 AS original_sha256
             FROM extractions e
             JOIN versions v ON v.id = e.version_id
             JOIN documents d ON d.id = v.document_id"""


def save_extraction(store: DocumentStore, source: str, document_id: str,
                    version: int | None = None) -> dict[str, Any]:
    """Run extraction and atomically append one immutable-by-interface record."""
    store._assert_writable()
    result = extract_pdf_text(store, source, document_id, version)
    document = result["document"]
    payload = json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    extraction_id = str(uuid.uuid4())
    saved_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    with closing(store._connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            row = db.execute(
                """SELECT v.id, v.sha256 FROM versions v JOIN documents d ON d.id = v.document_id
                   WHERE d.source = ? AND d.external_id = ? AND v.version = ?""",
                (document["source"], document["document_id"], document["version"]),
            ).fetchone()
            if row is None or row["sha256"] != document["sha256"]:
                raise RegistryError("La version du document a changé pendant l'extraction.")
            db.execute("INSERT INTO extractions (id, version_id, payload, sha256, saved_at) VALUES (?, ?, ?, ?, ?)",
                       (extraction_id, row["id"], payload, digest, saved_at))
            record = db.execute(_SELECT + " WHERE e.id = ?", (extraction_id,)).fetchone()
            output = _row_to_record(record, include_result=False)
            db.commit()
            return output
        except BaseException:
            db.rollback()
            raise


def list_extractions(store: DocumentStore, source: str, document_id: str) -> list[dict[str, Any]]:
    source = _required(source, "La source")
    document_id = _required(document_id, "L'identifiant du document")
    # Unlike an empty result for an existing document, an unknown document is an error.
    store.history(source, document_id)
    with closing(store._connect()) as db:
        rows = db.execute(_SELECT + " WHERE d.source = ? AND d.external_id = ? ORDER BY e.saved_at, e.id",
                          (source, document_id)).fetchall()
    return [_row_to_record(row, include_result=False) for row in rows]


def get_extraction(store: DocumentStore, extraction_id: str) -> dict[str, Any]:
    extraction_id = _required(extraction_id, "L'identifiant de l'extraction")
    with closing(store._connect()) as db:
        row = db.execute(_SELECT + " WHERE e.id = ?", (extraction_id,)).fetchone()
    if row is None:
        raise RegistryError("Extraction introuvable.")
    return _row_to_record(row, include_result=True)


def verify_database_extractions(db: Any) -> None:
    """Check hashes and provenance in a v2 snapshot without changing it."""
    previous_factory = db.row_factory
    try:
        # Works for connections created by the backup verifier as well as the store.
        import sqlite3
        db.row_factory = sqlite3.Row
        for row in db.execute(_SELECT):
            _row_to_record(row, include_result=False)
    finally:
        db.row_factory = previous_factory
