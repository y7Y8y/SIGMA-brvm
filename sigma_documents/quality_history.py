"""Append-only, non-validating quality-report history for local registries."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from .normalization import _load_observation, _record as _normalization_record
from .quality import quality_report
from .store import DocumentStore, RegistryError, _required

# This is the diagnostic-technique-v1 contract. A future method must keep the
# corresponding historical verifier instead of silently reinterpreting v1 reports.
_CHECK_STATUSES = {
    "CHAINE-REPRODUCIBLE": {"conforme"},
    "ORIGINAL-INTEGRITE": {"conforme", "echec"},
    "DOCUMENT-METADONNEES": {"conforme", "echec"},
    "DOCUMENT-VERSION": {"renseigne", "a_examiner"},
    "NORMALISATION-ALTERNATIVES": {"renseigne", "a_examiner"},
    "DOCUMENT-ACQUISITION": {"renseigne", "non_renseigne", "echec"},
    "DOCUMENT-PUBLICATION": {"renseigne", "non_renseigne", "echec"},
    "DOCUMENT-CHRONOLOGIE": {"conforme", "a_examiner", "non_evalue"},
    "DOCUMENT-PERIODE": {"renseigne", "non_renseigne", "echec"},
    "OBSERVATION-UNITE": {"renseigne", "non_renseigne"},
    "OBSERVATION-PERIODE": {"renseigne", "non_renseigne"},
    "OBSERVATION-PERIMETRE": {"renseigne", "non_renseigne"},
    "EXTRACTION-REPARATION": {"renseigne", "a_examiner", "non_evalue"},
    "EXTRACTION-COUVERTURE": {"a_examiner", "non_evalue"},
    "SOURCE-AUTORITE": {"non_evalue"},
    "REVUE-HUMAINE": {"non_evalue"},
    "FRAICHEUR": {"non_evalue"},
    "CONTEXTE-FINANCIER": {"non_evalue"},
}


def _utc_timestamp(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return False
    return parsed.utcoffset() == timezone.utc.utcoffset(None)


def _load_normalization(db: sqlite3.Connection, normalization_id: str) -> dict[str, Any]:
    row = db.execute("SELECT * FROM normalizations WHERE id = ?", (normalization_id,)).fetchone()
    if row is None:
        raise RegistryError("Normalisation introuvable.")
    observation, page_text = _load_observation(db, row["observation_id"])
    return _normalization_record(row, observation, page_text)


def _decode(row: Any, normalization: dict[str, Any]) -> dict[str, Any]:
    payload, digest = row["payload"], row["sha256"]
    if not isinstance(payload, str) or not isinstance(digest, str):
        raise RegistryError("Rapport de qualité enregistré invalide.")
    if hashlib.sha256(payload.encode("utf-8")).hexdigest() != digest:
        raise RegistryError("Empreinte du rapport de qualité incorrecte.")
    try:
        report = json.loads(payload)
        observation = normalization["observation"]
        detail = observation["observation"]
        expected_reference = {
            "normalization_id": normalization["id"], "observation_id": observation["id"],
            "extraction_id": detail["extraction_id"], "source": observation["source"],
            "document_id": observation["document_id"], "document_version": observation["document_version"],
            "page": detail["page"],
        }
        if (not isinstance(report, dict) or type(report.get("schema_version")) is not int or
                report["schema_version"] != 1 or report.get("method") != "diagnostic-technique-v1" or
                report.get("qualification") != "non_evaluee" or report.get("persisted") is not True or
                report.get("id") != row["id"] or row["normalization_id"] != normalization["id"] or
                report.get("normalization_sha256") != normalization["normalization_sha256"] or
                report.get("recorded_at") != row["saved_at"] or
                not _utc_timestamp(report.get("generated_at")) or not _utc_timestamp(report.get("recorded_at")) or
                json.dumps(report.get("reference"), sort_keys=True) != json.dumps(expected_reference, sort_keys=True)):
            raise ValueError
        checks = report["checks"]
        if not isinstance(checks, list):
            raise ValueError
        by_code = {}
        for check in checks:
            if (not isinstance(check, dict) or set(check) != {"code", "status", "description", "evidence"} or
                    not isinstance(check["code"], str) or check["code"] in by_code or
                    check["code"] not in _CHECK_STATUSES or check["status"] not in _CHECK_STATUSES[check["code"]] or
                    not isinstance(check["description"], str) or not check["description"].strip() or
                    not isinstance(check["evidence"], dict)):
                raise ValueError
            by_code[check["code"]] = check
        if set(by_code) != set(_CHECK_STATUSES):
            raise ValueError
        chain = by_code["CHAINE-REPRODUCIBLE"]["evidence"]
        original = by_code["ORIGINAL-INTEGRITE"]["evidence"]
        if (chain.get("normalization_sha256") != normalization["normalization_sha256"] or
                chain.get("observation_sha256") != observation["observation_sha256"] or
                chain.get("extraction_sha256") != observation["extraction_sha256"] or
                type(chain.get("page")) is not int or chain.get("page") != detail["page"] or
                chain.get("method") != normalization["normalization"]["method"] or
                original.get("expected_sha256") != observation["original_sha256"]):
            raise ValueError
        original_status = by_code["ORIGINAL-INTEGRITE"]["status"]
        if original_status == "conforme" and original.get("actual_sha256") != observation["original_sha256"]:
            raise ValueError
        if original_status == "echec":
            reason = original.get("reason")
            if reason not in {"lien_symbolique", "absent_ou_non_regulier", "lecture_impossible", "empreinte_differente"}:
                raise ValueError
            if reason == "empreinte_differente" and (not isinstance(original.get("actual_sha256"), str) or
                                                      original["actual_sha256"] == observation["original_sha256"]):
                raise ValueError
        version_check = by_code["DOCUMENT-VERSION"]
        versions = version_check["evidence"]
        latest = versions.get("latest_version")
        if (type(versions.get("document_version")) is not int or type(latest) is not int or
                versions["document_version"] != observation["document_version"] or latest < observation["document_version"] or
                version_check["status"] != ("a_examiner" if latest > observation["document_version"] else "renseigne")):
            raise ValueError
        alternative_check = by_code["NORMALISATION-ALTERNATIVES"]
        alternatives = alternative_check["evidence"].get("alternatives")
        if not isinstance(alternatives, list) or not alternatives:
            raise ValueError
        if alternative_check["status"] != ("a_examiner" if len(alternatives) > 1 else "renseigne"):
            raise ValueError
        ids = []
        for item in alternatives:
            if (not isinstance(item, dict) or set(item) != {"id", "decimal_text", "decimal_separator", "group_separator"} or
                    not all(isinstance(item[key], str) for key in item)):
                raise ValueError
            ids.append(item["id"])
        if len(set(ids)) != len(ids) or normalization["id"] not in ids:
            raise ValueError
        own = alternatives[ids.index(normalization["id"])]
        for key in ("decimal_text", "decimal_separator", "group_separator"):
            if own[key] != normalization["normalization"][key]:
                raise ValueError
        # Only validate recorded structure and immutable references. Do not
        # rerun time-dependent checks against today's document or alternatives.
    except (KeyError, TypeError, ValueError) as exc:
        raise RegistryError("Rapport de qualité ou provenance incohérent.") from exc
    return report


def _record(row: Any, normalization: dict[str, Any], *, include_report: bool) -> dict[str, Any]:
    report = _decode(row, normalization)
    result = {"id": row["id"], "saved_at": row["saved_at"], "report_sha256": row["sha256"],
              "normalization_id": normalization["id"], "qualification": report["qualification"]}
    if include_report:
        result["report"] = report
    return result


def save_quality_report(store: DocumentStore, normalization_id: str) -> dict[str, Any]:
    """Append one diagnostic; application DB writers are blocked during capture.

    External programs can still change files, and capture is not an independently
    authenticated or complete historical snapshot of the financial world.
    """
    store._assert_writable()
    normalization_id = _required(normalization_id, "L'identifiant de la normalisation")
    with closing(store._connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            report = quality_report(store, normalization_id)
            normalization = _load_normalization(db, normalization_id)
            report_id = str(uuid.uuid4())
            saved_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
            report.update({"id": report_id, "recorded_at": saved_at, "persisted": True,
                           "normalization_sha256": normalization["normalization_sha256"]})
            payload = json.dumps(report, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            db.execute("INSERT INTO quality_reports (id, normalization_id, payload, sha256, saved_at) VALUES (?, ?, ?, ?, ?)",
                       (report_id, normalization_id, payload, digest, saved_at))
            row = db.execute("SELECT * FROM quality_reports WHERE id = ?", (report_id,)).fetchone()
            output = _record(row, normalization, include_report=True)
            db.commit()
            return output
        except BaseException:
            db.rollback()
            raise


def get_quality_report(store: DocumentStore, report_id: str) -> dict[str, Any]:
    report_id = _required(report_id, "L'identifiant du rapport")
    with closing(store._connect()) as db:
        row = db.execute("SELECT * FROM quality_reports WHERE id = ?", (report_id,)).fetchone()
        if row is None:
            raise RegistryError("Rapport de qualité introuvable.")
        return _record(row, _load_normalization(db, row["normalization_id"]), include_report=True)


def list_quality_reports(store: DocumentStore, normalization_id: str) -> list[dict[str, Any]]:
    normalization_id = _required(normalization_id, "L'identifiant de la normalisation")
    with closing(store._connect()) as db:
        normalization = _load_normalization(db, normalization_id)
        rows = db.execute("SELECT * FROM quality_reports WHERE normalization_id = ? ORDER BY saved_at, id",
                          (normalization_id,)).fetchall()
        return [_record(row, normalization, include_report=False) for row in rows]


def verify_database_quality_reports(db: sqlite3.Connection) -> None:
    """Verify archived diagnostics and provenance without re-running live checks."""
    previous_factory = db.row_factory
    try:
        db.row_factory = sqlite3.Row
        for row in db.execute("SELECT * FROM quality_reports"):
            _record(row, _load_normalization(db, row["normalization_id"]), include_report=False)
    finally:
        db.row_factory = previous_factory
