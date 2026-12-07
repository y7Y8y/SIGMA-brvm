"""Explicit textual decimal interpretation, never a validated financial value."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from .observations import _load_extraction, _record as _observation_record
from .store import DocumentStore, RegistryError, _required

_DECIMAL_SEPARATORS = {"aucun": "", "point": ".", "virgule": ","}
_GROUP_SEPARATORS = {
    "aucun": "", "point": ".", "virgule": ",", "espace": " ",
    "insecable": "\u00a0", "fine-insecable": "\u202f",
}
_METHOD = "decimal-explicite-v1"
_MAX_DIGITS = 256


def parse_explicit_decimal(raw: str, decimal_separator: str, group_separator: str) -> dict[str, Any]:
    """Return an exact decimal string using only the explicitly chosen convention.

    No float, rounding, currency conversion, multiplier or percentage conversion.
    Unsupported representations are rejected, not guessed.
    """
    if not isinstance(raw, str) or not raw:
        raise RegistryError("La valeur textuelle est manquante.")
    if not isinstance(decimal_separator, str) or decimal_separator not in _DECIMAL_SEPARATORS:
        raise RegistryError("Séparateur décimal non pris en charge.")
    if not isinstance(group_separator, str) or group_separator not in _GROUP_SEPARATORS:
        raise RegistryError("Séparateur de groupement non pris en charge.")
    decimal_mark = _DECIMAL_SEPARATORS[decimal_separator]
    group_mark = _GROUP_SEPARATORS[group_separator]
    if decimal_mark and decimal_mark == group_mark:
        raise RegistryError("Les séparateurs décimal et de groupement doivent être distincts.")
    if len(raw) > _MAX_DIGITS * 2 + 2:
        raise RegistryError("Valeur textuelle trop longue pour ce prototype.")
    sign = ""
    unsigned = raw
    if unsigned[0] in "+-":
        sign, unsigned = unsigned[0], unsigned[1:]
    if not unsigned:
        raise RegistryError("Valeur numérique vide après le signe.")
    if decimal_mark:
        if unsigned.count(decimal_mark) > 1:
            raise RegistryError("Plusieurs séparateurs décimaux dans la valeur.")
        parts = unsigned.split(decimal_mark)
    else:
        parts = [unsigned]
    whole = parts[0]
    fraction = parts[1] if len(parts) == 2 else None
    if fraction is not None and not re.fullmatch(r"[0-9]+", fraction):
        raise RegistryError("Partie décimale absente ou invalide.")
    if group_mark and group_mark in whole:
        groups = whole.split(group_mark)
        if not (re.fullmatch(r"[0-9]{1,3}", groups[0]) and
                all(re.fullmatch(r"[0-9]{3}", group) for group in groups[1:])):
            raise RegistryError("Groupement de chiffres invalide.")
        digits = "".join(groups)
    else:
        if not re.fullmatch(r"[0-9]+", whole):
            raise RegistryError("Partie entière invalide selon les séparateurs indiqués.")
        digits = whole
    if len(digits) + len(fraction or "") > _MAX_DIGITS:
        raise RegistryError("Valeur numérique trop longue pour ce prototype.")
    # Keep the original fractional scale and a negative zero if present.
    normalized = ("-" if sign == "-" else "") + (digits.lstrip("0") or "0")
    if fraction is not None:
        normalized += "." + fraction
    return {"decimal_text": normalized, "decimal_places": len(fraction or "")}


def _load_observation(db: sqlite3.Connection, observation_id: str) -> tuple[dict[str, Any], str]:
    row = db.execute("SELECT * FROM observations WHERE id = ?", (observation_id,)).fetchone()
    if row is None:
        raise RegistryError("Observation introuvable.")
    extraction = _load_extraction(db, row["extraction_id"])
    observation = _observation_record(row, extraction)
    page_number = observation["observation"]["page"]
    # The observation integrity check has already verified that this page is unique.
    page = next(page for page in extraction["result"]["pages"]
                if isinstance(page, dict) and page.get("page") == page_number)
    return observation, page["text"]


def _check_surrounding_text(observation: dict[str, Any], page_text: str) -> None:
    """Fail closed on obvious signs or numeric fragments omitted by the user.

    This is not a general financial parser: unusual formats still need review.
    """
    item = observation["observation"]
    raw = item["raw_value"]
    start, end = item["value_start"], item["value_end"]
    before, after = page_text[:start], page_text[end:]
    if before.rstrip(" \u00a0\u202f").endswith(("-", "+", "−")):
        raise RegistryError("Un signe adjacent n'est pas inclus dans la valeur textuelle.")
    if raw[-1].isdigit() and after.lstrip(" \u00a0\u202f").startswith(("-", "+", "−")):
        raise RegistryError("Un signe adjacent rend la valeur textuelle ambiguë.")
    if before.rstrip().endswith("(") and after.lstrip().startswith(")"):
        raise RegistryError("Une valeur entre parenthèses n'est pas prise en charge.")
    separators = "., \u00a0\u202f'/"
    if (len(before) >= 2 and before[-1] in separators and before[-2].isdigit() and raw[0].isdigit()):
        raise RegistryError("La valeur semble être un fragment d'un nombre plus long.")
    if (len(after) >= 2 and after[0] in separators and after[1].isdigit() and raw[-1].isdigit()):
        raise RegistryError("La valeur semble être un fragment d'un nombre plus long.")
    if raw[-1].isdigit() and re.match(r"[eE][+-]?[0-9]", after):
        raise RegistryError("La notation scientifique n'est pas prise en charge.")


def _build_payload(observation: dict[str, Any], page_text: str, decimal_separator: str,
                   group_separator: str) -> dict[str, Any]:
    _check_surrounding_text(observation, page_text)
    raw = observation["observation"]["raw_value"]
    parsed = parse_explicit_decimal(raw, decimal_separator, group_separator)
    return {
        "schema_version": 1,
        "method": _METHOD,
        "observation_id": observation["id"],
        "observation_sha256": observation["observation_sha256"],
        "raw_value": raw,
        "decimal_separator": decimal_separator,
        "group_separator": group_separator,
        "decimal_text": parsed["decimal_text"],
        "decimal_places": parsed["decimal_places"],
        "status": "a_verifier",
    }


def _decode(row: Any, observation: dict[str, Any], page_text: str) -> dict[str, Any]:
    payload, digest = row["payload"], row["sha256"]
    if not isinstance(payload, str) or not isinstance(digest, str):
        raise RegistryError("Normalisation enregistrée invalide.")
    if hashlib.sha256(payload.encode("utf-8")).hexdigest() != digest:
        raise RegistryError("Empreinte de la normalisation incorrecte.")
    try:
        data = json.loads(payload)
        if not isinstance(data, dict) or row["observation_id"] != observation["id"]:
            raise ValueError
        expected = _build_payload(observation, page_text, data["decimal_separator"], data["group_separator"])
        if json.dumps(data, sort_keys=True) != json.dumps(expected, sort_keys=True):
            raise ValueError
    except (KeyError, TypeError, ValueError, RegistryError) as exc:
        raise RegistryError("Normalisation ou provenance incohérente avec l'observation.") from exc
    return data


def _record(row: Any, observation: dict[str, Any], page_text: str) -> dict[str, Any]:
    return {
        "id": row["id"],
        "saved_at": row["saved_at"],
        "normalization_sha256": row["sha256"],
        "observation": observation,
        "normalization": _decode(row, observation, page_text),
    }


def save_normalization(store: DocumentStore, observation_id: str, decimal_separator: str,
                       group_separator: str) -> dict[str, Any]:
    """Record a reproducible, explicitly configured interpretation of one observation."""
    store._assert_writable()
    observation_id = _required(observation_id, "L'identifiant de l'observation")
    with closing(store._connect()) as db:
        db.execute("BEGIN IMMEDIATE")
        try:
            observation, page_text = _load_observation(db, observation_id)
            data = _build_payload(observation, page_text, decimal_separator, group_separator)
            payload = json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
            existing = db.execute("SELECT * FROM normalizations WHERE observation_id = ? AND sha256 = ?",
                                  (observation_id, digest)).fetchone()
            if existing:
                if existing["payload"] != payload:
                    raise RegistryError("Normalisation existante incohérente.")
                output = _record(existing, observation, page_text)
                created = False
            else:
                normalization_id = str(uuid.uuid4())
                saved_at = datetime.now(timezone.utc).isoformat(timespec="microseconds")
                db.execute("INSERT INTO normalizations (id, observation_id, payload, sha256, saved_at) VALUES (?, ?, ?, ?, ?)",
                           (normalization_id, observation_id, payload, digest, saved_at))
                row = db.execute("SELECT * FROM normalizations WHERE id = ?", (normalization_id,)).fetchone()
                output = _record(row, observation, page_text)
                created = True
            db.commit()
            return {"created": created, "record": output}
        except BaseException:
            db.rollback()
            raise


def get_normalization(store: DocumentStore, normalization_id: str) -> dict[str, Any]:
    normalization_id = _required(normalization_id, "L'identifiant de la normalisation")
    with closing(store._connect()) as db:
        row = db.execute("SELECT * FROM normalizations WHERE id = ?", (normalization_id,)).fetchone()
        if row is None:
            raise RegistryError("Normalisation introuvable.")
        observation, page_text = _load_observation(db, row["observation_id"])
        return _record(row, observation, page_text)


def list_normalizations(store: DocumentStore, observation_id: str) -> list[dict[str, Any]]:
    observation_id = _required(observation_id, "L'identifiant de l'observation")
    with closing(store._connect()) as db:
        observation, page_text = _load_observation(db, observation_id)
        rows = db.execute("SELECT * FROM normalizations WHERE observation_id = ? ORDER BY saved_at, id",
                          (observation_id,)).fetchall()
        return [_record(row, observation, page_text) for row in rows]


def verify_database_normalizations(db: sqlite3.Connection) -> None:
    """Check exact values, rules and provenance in a v4 backup snapshot."""
    previous_factory = db.row_factory
    try:
        db.row_factory = sqlite3.Row
        for row in db.execute("SELECT * FROM normalizations"):
            observation, page_text = _load_observation(db, row["observation_id"])
            _record(row, observation, page_text)
    finally:
        db.row_factory = previous_factory
