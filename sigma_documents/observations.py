"""Manual, unvalidated observations anchored to exact extracted page text.

Values remain strings. This module does not interpret numbers, units, periods,
financial concepts, or the meaning of a quoted fragment.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from .extraction_store import _SELECT as _EXTRACTION_SELECT, _row_to_record
from .store import DocumentStore, RegistryError, _required


def _fragment(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RegistryError(f"{name} est obligatoire et ne peut pas être vide.")
    # Do not strip: exact whitespace and newlines are part of the evidence.
    return value


def _optional_fragment(value: Any, name: str, quote: str) -> str | None:
    if value is None:
        return None
    value = _fragment(value, name)
    if value not in quote:
        raise RegistryError(f"{name} doit apparaître exactement dans la citation.")
    return value


def _unique_position(text: str, fragment: str, name: str) -> int:
    pos = text.find(fragment)
    if pos < 0:
        raise RegistryError(f"{name} est introuvable dans son texte de référence.")
    # Check overlapping occurrences too; otherwise the provenance is ambiguous.
    if text.find(fragment, pos + 1) >= 0:
        raise RegistryError(f"{name} apparaît plusieurs fois ; choisir une citation non ambiguë.")
    return pos


def _load_extraction(db: sqlite3.Connection, extraction_id: str) -> dict[str, Any]:
    row = db.execute(_EXTRACTION_SELECT + " WHERE e.id = ?", (extraction_id,)).fetchone()
    if row is None:
        raise RegistryError("Extraction introuvable.")
    return _row_to_record(row, include_result=True)


def _build_payload(extraction: dict[str, Any], page_number: int, quote: str, label: str,
                   raw_value: str, unit_text: str | None, period_text: str | None,
                   scope_text: str | None) -> dict[str, Any]:
    if not isinstance(page_number, int) or isinstance(page_number, bool) or page_number < 1:
        raise RegistryError("La page doit être un entier strictement positif.")
    quote = _fragment(quote, "La citation")
    label = _fragment(label, "Le libellé")
    raw_value = _fragment(raw_value, "La valeur textuelle")
    try:
        pages = extraction["result"]["pages"]
        matches = [page for page in pages if isinstance(page, dict) and page.get("page") == page_number]
        if len(matches) != 1 or not isinstance(matches[0].get("text"), str):
            raise ValueError
        page_text = matches[0]["text"]
    except (KeyError, TypeError, ValueError) as exc:
        raise RegistryError("Page d'extraction introuvable ou incohérente.") from exc
    if not page_text.strip():
        raise RegistryError("La page ne contient pas de texte exploitable.")
    quote_start = _unique_position(page_text, quote, "La citation")
    if label not in quote:
        raise RegistryError("Le libellé doit apparaître exactement dans la citation.")
    relative_value_start = _unique_position(quote, raw_value, "La valeur textuelle")
    unit_text = _optional_fragment(unit_text, "L'unité textuelle", quote)
    period_text = _optional_fragment(period_text, "La période textuelle", quote)
    scope_text = _optional_fragment(scope_text, "Le périmètre textuel", quote)
    value_start = quote_start + relative_value_start
    value_end = value_start + len(raw_value)
    # Reject a simple digit fragment cut out of a longer digit sequence (e.g.
    # "0" inside "2025"). This does not validate complete numbers or units.
    if ((raw_value[0].isdigit() and value_start > 0 and page_text[value_start - 1].isdigit()) or
            (raw_value[-1].isdigit() and value_end < len(page_text) and page_text[value_end].isdigit())):
        raise RegistryError("La valeur textuelle coupe une suite de chiffres.")
    return {
        "schema_version": 1,
        "extraction_id": extraction["id"],
        "extraction_sha256": extraction["extraction_sha256"],
        "source": extraction["source"],
        "document_id": extraction["document_id"],
        "document_version": extraction["document_version"],
        "original_sha256": extraction["original_sha256"],
        "page": page_number,
        "quote": quote,
        "quote_start": quote_start,
        "quote_end": quote_start + len(quote),
        "label": label,
        "raw_value": raw_value,
        "value_start": value_start,
        "value_end": value_end,
        "unit_text": unit_text,
        "period_text": period_text,
        "scope_text": scope_text,
        "status": "a_verifier",
    }


def _decode_observation(row: Any, extraction: dict[str, Any]) -> dict[str, Any]:
    payload, digest = row["payload"], row["sha256"]
    if not isinstance(payload, str) or not isinstance(digest, str):
        raise RegistryError("Observation enregistrée invalide.")
    if hashlib.sha256(payload.encode("utf-8")).hexdigest() != digest:
        raise RegistryError("Empreinte de l'observation incorrecte.")
    try:
        data = json.loads(payload)
        if not isinstance(data, dict) or row["extraction_id"] != extraction["id"]:
            raise ValueError
        expected = _build_payload(extraction, data["page"], data["quote"], data["label"],
                                  data["raw_value"], data["unit_text"], data["period_text"],
                                  data["scope_text"])
        # Canonical JSON comparison also rejects type changes such as true for 1.
        if json.dumps(data, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError
    except (KeyError, TypeError, ValueError, RegistryError) as exc:
        raise RegistryError("Observation ou provenance incohérente avec l'extraction.") from exc
    return data


def _record(row: Any, extraction: dict[str, Any]) -> dict[str, Any]:
    data = _decode_observation(row, extraction)
    return {
        "id": row["id"],
        "saved_at": row["saved_at"],
        "observation_sha256": row["sha256"],
        "source": extraction["source"],
        "document_id": extraction["document_id"],
        "document_version": extraction["document_version"],
        "original_sha256": extraction["original_sha256"],
        "extraction_sha256": extraction["extraction_sha256"],
        "observation": data,
    }


def save_observation(store: DocumentStore, extraction_id: str, page: int, quote: str,
                     label: str, raw_value: str, *, unit_text: str | None = None,
                     period_text: str | None = None, scope_text: str | None = None) -> dict[str, Any]:
    """Record an exact textual candidate once; never validate it as financial data."""
    store._assert_writable()
    extraction_id = _required(extraction_id, "L'identifiant de l'extraction")
    with closing(store._connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            extraction = _load_extraction(db, extraction_id)
            data = _build_payload(extraction, page, quote, label, raw_value,
                                  unit_text, period_text, scope_text)
            payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            existing = db.execute("SELECT * FROM observations WHERE extraction_id = ? AND sha256 = ?",
                                  (extraction_id, digest)).fetchone()
            if existing:
                # Detect tampering or an extremely unlikely collision rather than
                # silently returning a different record under the same digest.
                if existing["payload"] != payload:
                    raise RegistryError("Observation existante incohérente.")
                output = _record(existing, extraction)
                created = False
            else:
                observation_id = str(uuid.uuid4())
                saved_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
                db.execute("INSERT INTO observations (id, extraction_id, payload, sha256, saved_at) VALUES (?, ?, ?, ?, ?)",
                           (observation_id, extraction_id, payload, digest, saved_at))
                row = db.execute("SELECT * FROM observations WHERE id = ?", (observation_id,)).fetchone()
                output = _record(row, extraction)
                created = True
            db.commit()
            return {"created": created, "record": output}
        except BaseException:
            db.rollback()
            raise


def list_observations(store: DocumentStore, extraction_id: str) -> list[dict[str, Any]]:
    extraction_id = _required(extraction_id, "L'identifiant de l'extraction")
    with closing(store._connect()) as db:
        extraction = _load_extraction(db, extraction_id)
        rows = db.execute("SELECT * FROM observations WHERE extraction_id = ? ORDER BY saved_at, id",
                          (extraction_id,)).fetchall()
        return [_record(row, extraction) for row in rows]


def get_observation(store: DocumentStore, observation_id: str) -> dict[str, Any]:
    observation_id = _required(observation_id, "L'identifiant de l'observation")
    with closing(store._connect()) as db:
        row = db.execute("SELECT * FROM observations WHERE id = ?", (observation_id,)).fetchone()
        if row is None:
            raise RegistryError("Observation introuvable.")
        return _record(row, _load_extraction(db, row["extraction_id"]))


def verify_database_observations(db: sqlite3.Connection) -> None:
    """Check hashes, exact anchors and extraction provenance in a v3 snapshot."""
    previous_factory = db.row_factory
    try:
        db.row_factory = sqlite3.Row
        for row in db.execute("SELECT * FROM observations"):
            _record(row, _load_extraction(db, row["extraction_id"]))
    finally:
        db.row_factory = previous_factory
