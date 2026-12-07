"""Read-only, point-in-time technical view of a candidate issuer's linked data."""
from __future__ import annotations

from copy import deepcopy
from contextlib import closing
from datetime import datetime, timezone
from typing import Any

from .issuer_observations import _record as _link_record, _with_status
from .issuers import _history_records
from .normalization import _load_observation, _record as _normalization_record
from .store import DocumentStore, RegistryError, _required


def issuer_view(store: DocumentStore, issuer_key: str, issuer_version: int | None = None) -> dict[str, Any]:
    """Compose records from one SQLite snapshot, without evaluating financial validity.

    All links, including invalidated ones, are shown. No interpretation is selected
    from the potentially many normalizations, and missing values are not invented.
    """
    issuer_key = _required(issuer_key, "La clé locale de l'émetteur")
    if issuer_version is not None and (not isinstance(issuer_version, int) or
                                       isinstance(issuer_version, bool) or issuer_version < 1):
        raise RegistryError("La version de l'émetteur doit être un entier strictement positif.")
    with closing(store._connect()) as db:
        # Enforce read-only behavior even if the caller supplies a writable store.
        db.execute("PRAGMA query_only = ON")
        db.execute("BEGIN")
        entity = db.execute("SELECT id FROM issuers WHERE local_key = ?", (issuer_key,)).fetchone()
        if entity is None:
            raise RegistryError("Émetteur introuvable.")
        history = _history_records(db, entity["id"])
        versions = {version["version"]: version for version in history}
        if issuer_version is not None and issuer_version not in versions:
            raise RegistryError("Version d'émetteur introuvable.")
        sql = "SELECT * FROM issuer_observation_links WHERE issuer_id = ?"
        params: tuple[Any, ...] = (entity["id"],)
        if issuer_version is not None:
            sql += " AND issuer_version = ?"
            params += (issuer_version,)
        sql += " ORDER BY recorded_at, id"
        rows = db.execute(sql, params).fetchall()
        # Observations can be referenced by multiple versions; the cache only
        # avoids duplicate verification. Each association is still displayed.
        observations: dict[str, tuple[dict[str, Any], list[dict[str, Any]]]] = {}
        links = []
        for row in rows:
            issuer = versions.get(row["issuer_version"])
            if issuer is None:
                raise RegistryError("Version d'émetteur référencée introuvable.")
            observation_id = row["observation_id"]
            if observation_id not in observations:
                observation, page_text = _load_observation(db, observation_id)
                normalizations = []
                for normalized_row in db.execute(
                    "SELECT * FROM normalizations WHERE observation_id = ? ORDER BY saved_at, id", (observation_id,)
                ):
                    normalized = _normalization_record(normalized_row, observation, page_text)
                    # The full observation is already shown once next to this list.
                    normalizations.append({key: value for key, value in normalized.items() if key != "observation"})
                observations[observation_id] = observation, normalizations
            observation, normalizations = observations[observation_id]
            link = _with_status(db, _link_record(row, issuer, observation))
            links.append({"link": link, "observation": deepcopy(observation),
                          "normalizations": deepcopy(normalizations)})
        return {
            "schema_version": 1,
            "method": "vue-technique-emetteur-v1",
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            "issuer_id": entity["id"],
            "issuer_key": issuer_key,
            "issuer_version_filter": issuer_version,
            "issuer_versions": history if issuer_version is None else [versions[issuer_version]],
            "links": links,
            "financial_validation": "non_evaluee",
        }
