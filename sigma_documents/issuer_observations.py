"""Manual candidate links: issuer version ↔ observation from the same document version."""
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
from .store import DocumentStore, RegistryError, _required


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


def _build_payload(link_id: str, recorded_at: str, issuer: dict[str, Any],
                   observation: dict[str, Any]) -> dict[str, Any]:
    if not _utc_timestamp(recorded_at):
        raise RegistryError("Date d'enregistrement du lien invalide.")
    identity = issuer["issuer"]
    # Presence in a shared document is only a necessary condition, not evidence
    # that the cited number really belongs to the issuer (subsidiaries, tables,
    # benchmarks and context must still be checked by a human).
    fields = ("source", "document_id", "document_version", "original_sha256")
    if any(identity[field] != observation[field] for field in fields):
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


def _decode(row: Any, issuer: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]:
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
        expected = _build_payload(row["id"], row["recorded_at"], issuer, observation)
        if json.dumps(data, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError
    except (KeyError, TypeError, ValueError, RegistryError) as exc:
        raise RegistryError("Lien ou provenance incohérente avec ses références.") from exc
    return data


def _record(row: Any, issuer: dict[str, Any], observation: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "recorded_at": row["recorded_at"],
        "link_sha256": row["sha256"],
        "link": _decode(row, issuer, observation),
    }


def save_link(store: DocumentStore, issuer_key: str, issuer_version: int,
              observation_id: str) -> dict[str, Any]:
    """Append a user-declared link, without promoting either input to validated data."""
    store._assert_writable()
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
            _assert_original_available(store, extraction)
            existing = db.execute(
                "SELECT * FROM issuer_observation_links WHERE issuer_id = ? AND issuer_version = ? AND observation_id = ?",
                (issuer["id"], issuer_version, observation_id),
            ).fetchone()
            if existing:
                result = _record(existing, issuer, observation)
                created = False
            else:
                link_id = str(uuid.uuid4())
                recorded_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
                data = _build_payload(link_id, recorded_at, issuer, observation)
                payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
                digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
                db.execute("""INSERT INTO issuer_observation_links
                    (id, issuer_id, issuer_version, observation_id, payload, sha256, recorded_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (link_id, issuer["id"], issuer_version, observation_id, payload, digest, recorded_at))
                row = db.execute("SELECT * FROM issuer_observation_links WHERE id = ?", (link_id,)).fetchone()
                result = _record(row, issuer, observation)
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
        row = db.execute("SELECT * FROM issuer_observation_links WHERE id = ?", (link_id,)).fetchone()
        if row is None:
            raise RegistryError("Lien émetteur-observation introuvable.")
        issuer = _load_issuer(db, row["issuer_id"], row["issuer_version"])
        observation, _ = _load_observation(db, row["observation_id"])
        return _record(row, issuer, observation)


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
            result.append(_record(row, issuer, observation))
        return result


def verify_database_links(db: sqlite3.Connection) -> None:
    """Verify link hashes and provenance, not the financial meaning of any link."""
    previous_factory = db.row_factory
    try:
        db.row_factory = sqlite3.Row
        for row in db.execute("SELECT * FROM issuer_observation_links"):
            issuer = _load_issuer(db, row["issuer_id"], row["issuer_version"])
            observation, _ = _load_observation(db, row["observation_id"])
            _record(row, issuer, observation)
    finally:
        db.row_factory = previous_factory
