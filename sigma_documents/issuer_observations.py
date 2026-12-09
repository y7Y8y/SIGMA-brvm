"""Manual candidate links with independently verifiable document provenance."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from .issuers import _assert_original_available, _history_records, _utc_timestamp
from .observations import _load_extraction, _record as _observation_record
from .store import ConflictError, DocumentStore, RegistryError, _required


def _load_issuer(db: sqlite3.Connection, issuer_id: str, version: int) -> dict[str, Any]:
    row = db.execute("SELECT id FROM issuers WHERE id = ?", (issuer_id,)).fetchone()
    if row is None:
        raise RegistryError("Émetteur introuvable.")
    history = _history_records(db, issuer_id)
    for item in history:
        if item["version"] == version:
            return item
    raise RegistryError("Version d'émetteur introuvable.")


def _load_observation(db: sqlite3.Connection, observation_id: str) -> tuple[dict[str, Any], dict[str, Any]]:
    row = db.execute("SELECT * FROM observations WHERE id = ?", (observation_id,)).fetchone()
    if row is None:
        raise RegistryError("Observation introuvable.")
    extraction = _load_extraction(db, row["extraction_id"])
    return _observation_record(row, extraction), extraction


_DOCUMENT_FIELDS = ("source", "document_id", "document_version", "original_sha256")


def _same_document(issuer: dict[str, Any], observation: dict[str, Any]) -> bool:
    return all(issuer["issuer"][field] == observation[field] for field in _DOCUMENT_FIELDS)


def _build_payload(link_id: str, recorded_at: str, issuer: dict[str, Any],
                   observation: dict[str, Any]) -> dict[str, Any]:
    if not _utc_timestamp(recorded_at):
        raise RegistryError("Date d'enregistrement du lien invalide.")
    # Presence in a shared document is only a necessary condition, not evidence
    # that the cited number really belongs to the issuer (subsidiaries, tables,
    # benchmarks and context must still be checked by a human).
    if not _same_document(issuer, observation):
        raise RegistryError("L'émetteur et l'observation doivent provenir de la même version du document.")
    return {
        "schema_version": 1,
        "method": "association-manuelle-v1",
        "id": link_id,
        "recorded_at": recorded_at,
        "issuer_id": issuer["id"],
        "issuer_key": issuer["local_key"],
        "issuer_version": issuer["version"],
        "issuer_sha256": issuer["issuer_sha256"],
        "observation_id": observation["id"],
        "observation_sha256": observation["observation_sha256"],
        "source": observation["source"],
        "document_id": observation["document_id"],
        "document_version": observation["document_version"],
        "original_sha256": observation["original_sha256"],
        "status": "a_verifier",
    }


def _build_cross_document_payload(link_id: str, recorded_at: str, issuer: dict[str, Any],
                                  observation: dict[str, Any]) -> dict[str, Any]:
    if not _utc_timestamp(recorded_at):
        raise RegistryError("Date d'enregistrement du lien invalide.")
    if _same_document(issuer, observation):
        raise RegistryError("Le format interdocuments exige deux versions documentaires distinctes.")
    identity = issuer["issuer"]
    citation = observation["observation"]
    document_fields = (*_DOCUMENT_FIELDS, "extraction_id", "extraction_sha256", "page")
    return {
        "schema_version": 2,
        "method": "association-manuelle-interdocuments-v2",
        "id": link_id,
        "recorded_at": recorded_at,
        "issuer_id": issuer["id"],
        "issuer_key": issuer["local_key"],
        "issuer_version": issuer["version"],
        "issuer_sha256": issuer["issuer_sha256"],
        "observation_id": observation["id"],
        "observation_sha256": observation["observation_sha256"],
        # Historical top-level fields describe the observation document.
        **{field: observation[field] for field in _DOCUMENT_FIELDS},
        "issuer_document": {field: identity[field] for field in document_fields},
        "observation_document": {field: citation[field] for field in document_fields},
        "status": "a_verifier",
    }


def _decode(row: Any, issuer: dict[str, Any], observation: dict[str, Any],
            *, allow_cross_document: bool = True) -> dict[str, Any]:
    payload, digest = row["payload"], row["sha256"]
    if not isinstance(payload, str) or not isinstance(digest, str):
        raise RegistryError("Lien enregistré invalide.")
    if hashlib.sha256(payload.encode("utf-8")).hexdigest() != digest:
        raise RegistryError("Empreinte du lien émetteur-observation incorrecte.")
    try:
        data = json.loads(payload)
        if (not isinstance(data, dict) or row["issuer_id"] != issuer["id"] or
                row["issuer_version"] != issuer["version"] or row["observation_id"] != observation["id"]):
            raise ValueError
        if data.get("schema_version") == 1:
            expected = _build_payload(row["id"], row["recorded_at"], issuer, observation)
        elif data.get("schema_version") == 2 and allow_cross_document:
            expected = _build_cross_document_payload(row["id"], row["recorded_at"], issuer, observation)
        else:
            raise ValueError
        if json.dumps(data, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError
    except (KeyError, TypeError, ValueError, RegistryError) as exc:
        raise RegistryError("Lien ou provenance incohérente avec ses références.") from exc
    return data


def _record(row: Any, issuer: dict[str, Any], observation: dict[str, Any],
            *, allow_cross_document: bool = True) -> dict[str, Any]:
    return {
        "id": row["id"],
        "recorded_at": row["recorded_at"],
        "link_sha256": row["sha256"],
        "link": _decode(row, issuer, observation, allow_cross_document=allow_cross_document),
    }


def _invalidation_payload(event_id: str, recorded_at: str, link: dict[str, Any], reason: str) -> dict[str, Any]:
    if not _utc_timestamp(recorded_at):
        raise RegistryError("Date d'invalidation invalide.")
    reason = _required(reason, "Le motif d'invalidation")
    return {
        "schema_version": 1,
        "method": "invalidation-manuelle-v1",
        "id": event_id,
        "link_id": link["id"],
        "link_sha256": link["link_sha256"],
        "recorded_at": recorded_at,
        "reason": reason,
        "status": "invalide",
    }


def _invalidation_record(row: Any, link: dict[str, Any]) -> dict[str, Any]:
    payload, digest = row["payload"], row["sha256"]
    if not isinstance(payload, str) or not isinstance(digest, str):
        raise RegistryError("Invalidation enregistrée invalide.")
    if hashlib.sha256(payload.encode("utf-8")).hexdigest() != digest:
        raise RegistryError("Empreinte de l'invalidation incorrecte.")
    try:
        data = json.loads(payload)
        if not isinstance(data, dict) or row["link_id"] != link["id"]:
            raise ValueError
        expected = _invalidation_payload(row["id"], row["recorded_at"], link, data["reason"])
        if json.dumps(data, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError
    except (KeyError, TypeError, ValueError, RegistryError) as exc:
        raise RegistryError("Invalidation ou provenance incohérente avec le lien.") from exc
    return {"id": row["id"], "recorded_at": row["recorded_at"],
            "invalidation_sha256": digest, "invalidation": data}


def _with_status(db: sqlite3.Connection, link: dict[str, Any]) -> dict[str, Any]:
    row = db.execute("SELECT * FROM issuer_link_invalidations WHERE link_id = ?", (link["id"],)).fetchone()
    event = _invalidation_record(row, link) if row is not None else None
    return {**link, "current_status": "invalide" if event else "a_verifier", "invalidation": event}


def _load_link(db: sqlite3.Connection, link_id: str) -> dict[str, Any]:
    row = db.execute("SELECT * FROM issuer_observation_links WHERE id = ?", (link_id,)).fetchone()
    if row is None:
        raise RegistryError("Lien émetteur-observation introuvable.")
    issuer = _load_issuer(db, row["issuer_id"], row["issuer_version"])
    observation, _ = _load_observation(db, row["observation_id"])
    return _record(row, issuer, observation)


def invalidate_link(store: DocumentStore, link_id: str, reason: str) -> dict[str, Any]:
    """Append a single irreversible-by-interface human invalidation, preserving the link."""
    store._assert_writable()
    link_id = _required(link_id, "L'identifiant du lien")
    reason = _required(reason, "Le motif d'invalidation")
    with closing(store._connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            link = _load_link(db, link_id)
            current = _with_status(db, link)
            if current["invalidation"] is not None:
                if current["invalidation"]["invalidation"]["reason"] != reason:
                    raise ConflictError("Lien déjà invalidé avec un autre motif ; aucune modification effectuée.")
                created = False
            else:
                event_id = str(uuid.uuid4())
                recorded_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
                data = _invalidation_payload(event_id, recorded_at, link, reason)
                payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
                db.execute("""INSERT INTO issuer_link_invalidations (id, link_id, payload, sha256, recorded_at)
                              VALUES (?, ?, ?, ?, ?)""", (event_id, link_id, payload, digest, recorded_at))
                current = _with_status(db, link)
                created = True
            db.commit()
            return {"created": created, "record": current}
        except BaseException:
            db.rollback()
            raise


def save_link(store: DocumentStore, issuer_key: str, issuer_version: int,
              observation_id: str, *, allow_cross_document: bool = False) -> dict[str, Any]:
    """Append a user-declared link, without promoting either input to validated data."""
    store._assert_writable()
    if not isinstance(allow_cross_document, bool):
        raise RegistryError("L'autorisation interdocuments doit être explicite.")
    issuer_key = _required(issuer_key, "La clé locale de l'émetteur")
    observation_id = _required(observation_id, "L'identifiant de l'observation")
    if not isinstance(issuer_version, int) or isinstance(issuer_version, bool) or issuer_version < 1:
        raise RegistryError("La version de l'émetteur doit être un entier strictement positif.")
    with closing(store._connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            issuer_id_row = db.execute("SELECT id FROM issuers WHERE local_key = ?", (issuer_key,)).fetchone()
            if issuer_id_row is None:
                raise RegistryError("Émetteur introuvable.")
            issuer = _load_issuer(db, issuer_id_row["id"], issuer_version)
            observation, extraction = _load_observation(db, observation_id)
            same_document = _same_document(issuer, observation)
            if not same_document and not allow_cross_document:
                raise RegistryError("L'émetteur et l'observation doivent provenir de la même version du document ; pour une association interdocuments, autorisation explicite requise.")
            _assert_original_available(store, extraction)
            if not same_document:
                _assert_original_available(store, issuer["issuer"])
            existing = db.execute(
                "SELECT * FROM issuer_observation_links WHERE issuer_id = ? AND issuer_version = ? AND observation_id = ?",
                (issuer["id"], issuer_version, observation_id),
            ).fetchone()
            if existing:
                result = _with_status(db, _record(existing, issuer, observation))
                if result["current_status"] == "invalide":
                    raise ConflictError("Lien déjà invalidé ; sa réactivation n'est pas prise en charge.")
                created = False
            else:
                link_id = str(uuid.uuid4())
                recorded_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
                builder = _build_payload if same_document else _build_cross_document_payload
                data = builder(link_id, recorded_at, issuer, observation)
                payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
                db.execute("""INSERT INTO issuer_observation_links
                    (id, issuer_id, issuer_version, observation_id, payload, sha256, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (link_id, issuer["id"], issuer_version, observation_id, payload, digest, recorded_at))
                row = db.execute("SELECT * FROM issuer_observation_links WHERE id = ?", (link_id,)).fetchone()
                result = _with_status(db, _record(row, issuer, observation))
                created = True
            db.commit()
            return {"created": created, "record": result}
        except BaseException:
            db.rollback()
            raise


def get_link(store: DocumentStore, link_id: str) -> dict[str, Any]:
    link_id = _required(link_id, "L'identifiant du lien")
    with closing(store._connect()) as db:
        db.execute("BEGIN")
        return _with_status(db, _load_link(db, link_id))


def list_links(store: DocumentStore, issuer_key: str, issuer_version: int | None = None) -> list[dict[str, Any]]:
    issuer_key = _required(issuer_key, "La clé locale de l'émetteur")
    if issuer_version is not None and (not isinstance(issuer_version, int) or isinstance(issuer_version, bool) or issuer_version < 1):
        raise RegistryError("La version de l'émetteur doit être un entier strictement positif.")
    with closing(store._connect()) as db:
        db.execute("BEGIN")
        entity = db.execute("SELECT id FROM issuers WHERE local_key = ?", (issuer_key,)).fetchone()
        if entity is None:
            raise RegistryError("Émetteur introuvable.")
        history = _history_records(db, entity["id"])
        versions = {item["version"]: item for item in history}
        if issuer_version is not None and issuer_version not in versions:
            raise RegistryError("Version d'émetteur introuvable.")
        if issuer_version is None:
            rows = db.execute("SELECT * FROM issuer_observation_links WHERE issuer_id = ? ORDER BY recorded_at, id",
                              (entity["id"],)).fetchall()
        else:
            rows = db.execute("SELECT * FROM issuer_observation_links WHERE issuer_id = ? AND issuer_version = ? ORDER BY recorded_at, id",
                              (entity["id"], issuer_version)).fetchall()
        result = []
        for row in rows:
            issuer = versions.get(row["issuer_version"])
            if issuer is None:
                raise RegistryError("Version d'émetteur référencée introuvable.")
            observation, _ = _load_observation(db, row["observation_id"])
            result.append(_with_status(db, _record(row, issuer, observation)))
        return result


def verify_database_links(db: sqlite3.Connection, *, include_invalidations: bool = True,
                          allow_cross_document: bool = True) -> None:
    """Verify link hashes and provenance, not the financial meaning of any link."""
    previous_factory = db.row_factory
    try:
        db.row_factory = sqlite3.Row
        for row in db.execute("SELECT * FROM issuer_observation_links"):
            issuer = _load_issuer(db, row["issuer_id"], row["issuer_version"])
            observation, _ = _load_observation(db, row["observation_id"])
            link = _record(row, issuer, observation, allow_cross_document=allow_cross_document)
            if include_invalidations:
                _with_status(db, link)
    finally:
        db.row_factory = previous_factory
