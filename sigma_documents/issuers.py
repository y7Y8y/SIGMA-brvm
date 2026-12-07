"""Candidate issuer identities anchored in document extractions, not listed securities."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from .observations import _fragment, _load_extraction, _unique_position
from .store import ConflictError, DocumentStore, RegistryError, _required


def _utc_timestamp(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.utcoffset() == timezone.utc.utcoffset(None)


def _build_payload(issuer_id: str, local_key: str, version: int, recorded_at: str,
                   extraction: dict[str, Any], page_number: int, quote: str,
                   name: str) -> dict[str, Any]:
    if not isinstance(page_number, int) or isinstance(page_number, bool) or page_number < 1:
        raise RegistryError("La page doit être un entier strictement positif.")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise RegistryError("La version de l'émetteur est invalide.")
    if not _utc_timestamp(recorded_at):
        raise RegistryError("La date d'enregistrement de l'émetteur est invalide.")
    quote = _fragment(quote, "La citation")
    name = _fragment(name, "Le nom")
    try:
        pages = extraction["result"]["pages"]
        matches = [page for page in pages if isinstance(page, dict) and page.get("page") == page_number]
        if len(matches) != 1 or not isinstance(matches[0].get("text"), str):
            raise ValueError
        text = matches[0]["text"]
    except (KeyError, TypeError, ValueError) as exc:
        raise RegistryError("Page d'extraction introuvable ou incohérente.") from exc
    if not text.strip():
        raise RegistryError("La page ne contient pas de texte exploitable.")
    offset = _unique_position(text, quote, "La citation")
    if name not in quote:
        raise RegistryError("Le nom doit apparaître exactement dans la citation.")
    return {
        "schema_version": 1,
        "issuer_id": issuer_id,
        "local_key": local_key,
        "version": version,
        "recorded_at": recorded_at,
        "name": name,
        "extraction_id": extraction["id"],
        "extraction_sha256": extraction["extraction_sha256"],
        "source": extraction["source"],
        "document_id": extraction["document_id"],
        "document_version": extraction["document_version"],
        "original_sha256": extraction["original_sha256"],
        "page": page_number,
        "quote": quote,
        "quote_start": offset,
        "quote_end": offset + len(quote),
        "status": "a_verifier",
        "listing_status": "non_evalue",
        "valid_from": None,
        "valid_to": None,
    }


def _decode(row: Any, extraction: dict[str, Any]) -> dict[str, Any]:
    payload, digest = row["payload"], row["sha256"]
    if not isinstance(payload, str) or not isinstance(digest, str):
        raise RegistryError("Version d'émetteur enregistrée invalide.")
    if hashlib.sha256(payload.encode("utf-8")).hexdigest() != digest:
        raise RegistryError("Empreinte de la version d'émetteur incorrecte.")
    try:
        data = json.loads(payload)
        if not isinstance(data, dict) or row["extraction_id"] != extraction["id"]:
            raise ValueError
        expected = _build_payload(row["issuer_id"], row["local_key"], row["version"],
                                  row["recorded_at"], extraction, data["page"],
                                  data["quote"], data["name"])
        if json.dumps(data, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError
    except (KeyError, TypeError, ValueError, RegistryError) as exc:
        raise RegistryError("Émetteur ou provenance incohérente avec l'extraction.") from exc
    return data


def _record(row: Any, extraction: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["issuer_id"],
        "local_key": row["local_key"],
        "version": row["version"],
        "recorded_at": row["recorded_at"],
        "issuer_sha256": row["sha256"],
        "issuer": _decode(row, extraction),
    }


_SELECT = """SELECT i.id AS issuer_id, i.local_key, v.version, v.extraction_id,
                    v.payload, v.sha256, v.recorded_at
             FROM issuers i JOIN issuer_versions v ON v.issuer_id = i.id"""


def _assert_original_available(store: DocumentStore, extraction: dict[str, Any]) -> None:
    digest = extraction["original_sha256"]
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise RegistryError("Empreinte de l'original invalide dans le registre.")
    path = store.objects / digest
    if path.is_symlink() or not path.is_file():
        raise RegistryError("Original archivé absent ou non régulier ; émetteur non enregistré.")
    if store._hash_file(path) != extraction["original_sha256"]:
        raise RegistryError("Empreinte de l'original incorrecte ; émetteur non enregistré.")


def _history_records(db: sqlite3.Connection, issuer_id: str) -> list[dict[str, Any]]:
    rows = db.execute(_SELECT + " WHERE i.id = ? ORDER BY v.version", (issuer_id,)).fetchall()
    if not rows:
        raise RegistryError("Registre incohérent : émetteur sans version.")
    results = []
    for expected_version, row in enumerate(rows, start=1):
        if row["version"] != expected_version:
            raise RegistryError("Historique des versions d'émetteur incomplet.")
        results.append(_record(row, _load_extraction(db, row["extraction_id"])))
    return results


def save_issuer(store: DocumentStore, local_key: str, name: str, extraction_id: str,
                page: int, quote: str, *, revise: bool = False) -> dict[str, Any]:
    """Record a candidate identity or explicitly append a sourced revision."""
    store._assert_writable()
    if not isinstance(revise, bool):
        raise RegistryError("Le mode de révision doit être explicite.")
    local_key = _required(local_key, "La clé locale de l'émetteur")
    extraction_id = _required(extraction_id, "L'identifiant de l'extraction")
    with closing(store._connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            extraction = _load_extraction(db, extraction_id)
            _assert_original_available(store, extraction)
            issuer = db.execute("SELECT id FROM issuers WHERE local_key = ?", (local_key,)).fetchone()
            if issuer is None:
                if revise:
                    raise RegistryError("Émetteur introuvable : impossible de créer une révision.")
                issuer_id = str(uuid.uuid4())
                db.execute("INSERT INTO issuers (id, local_key) VALUES (?, ?)", (issuer_id, local_key))
                previous = None
            else:
                issuer_id = issuer["id"]
                previous = _history_records(db, issuer_id)[-1]
                # Validate the entire proposed payload even for idempotent repeats;
                # True must not be silently accepted as page 1, for example.
                proposed = _build_payload(issuer_id, local_key, previous["version"],
                                          previous["recorded_at"], extraction, page, quote, name)
                if json.dumps(previous["issuer"], sort_keys=True) == json.dumps(proposed, sort_keys=True):
                    db.commit()
                    return {"created": False, "record": previous}
                if not revise:
                    raise ConflictError("Émetteur différent : utiliser explicitement issuer-revise.")
            version = previous["version"] + 1 if previous else 1
            recorded_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            data = _build_payload(issuer_id, local_key, version, recorded_at, extraction, page, quote, name)
            payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            db.execute("INSERT INTO issuer_versions (issuer_id, version, extraction_id, payload, sha256, recorded_at) VALUES (?, ?, ?, ?, ?, ?)",
                       (issuer_id, version, extraction_id, payload, digest, recorded_at))
            row = db.execute(_SELECT + " WHERE i.id = ? AND v.version = ?", (issuer_id, version)).fetchone()
            result = _record(row, extraction)
            db.commit()
            return {"created": True, "record": result}
        except BaseException:
            db.rollback()
            raise


def issuer_history(store: DocumentStore, local_key: str) -> list[dict[str, Any]]:
    local_key = _required(local_key, "La clé locale de l'émetteur")
    with closing(store._connect()) as db:
        issuer = db.execute("SELECT id FROM issuers WHERE local_key = ?", (local_key,)).fetchone()
        if issuer is None:
            raise RegistryError("Émetteur introuvable.")
        return _history_records(db, issuer["id"])


def list_issuers(store: DocumentStore) -> list[dict[str, Any]]:
    with closing(store._connect()) as db:
        issuers = db.execute("SELECT id FROM issuers ORDER BY local_key").fetchall()
        return [_history_records(db, issuer["id"])[-1] for issuer in issuers]


def verify_database_issuers(db: sqlite3.Connection) -> None:
    """Verify all identity versions and links, without asserting financial truth."""
    previous_factory = db.row_factory
    try:
        db.row_factory = sqlite3.Row
        issuer_ids = [row["id"] for row in db.execute("SELECT id FROM issuers")]
        for issuer_id in issuer_ids:
            _history_records(db, issuer_id)
    finally:
        db.row_factory = previous_factory
