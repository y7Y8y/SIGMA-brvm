"""Local document registry; no interpretation or validation of document content."""
from __future__ import annotations

import hashlib
import os
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


class RegistryError(Exception):
    """A safe, user-facing registry error."""


class ConflictError(RegistryError):
    """A change requires an explicit revision."""


def _required(value: str, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise RegistryError(f"{name} est obligatoire.")
    return value.strip()


def _date(value: str | None, name: str, *, required: bool = False) -> str | None:
    if value is None:
        if required:
            raise RegistryError(f"{name} est obligatoire.")
        return None
    # date.fromisoformat also accepts compact or week dates; the contract does not.
    try:
        if len(value) != 10 or value[4] != "-" or value[7] != "-":
            raise ValueError
        parsed = date.fromisoformat(value)
        if parsed.isoformat() != value:
            raise ValueError
    except (TypeError, ValueError):
        raise RegistryError(f"{name} doit être une date valide au format AAAA-MM-JJ.") from None
    return value


@dataclass(frozen=True)
class Metadata:
    source: str
    document_id: str
    title: str
    acquired: str
    published: str | None = None
    period_start: str | None = None
    period_end: str | None = None

    def validated(self) -> Metadata:
        source = _required(self.source, "La source")
        document_id = _required(self.document_id, "L'identifiant du document")
        title = _required(self.title, "Le titre")
        acquired = _date(self.acquired, "La date d'acquisition", required=True)
        published = _date(self.published, "La date de publication")
        start = _date(self.period_start, "Le début de période")
        end = _date(self.period_end, "La fin de période")
        if (start is None) != (end is None):
            raise RegistryError("La période doit avoir un début et une fin, ou être absente.")
        if start is not None and end is not None and start > end:
            raise RegistryError("Le début de période ne peut pas suivre sa fin.")
        assert acquired is not None
        return Metadata(source, document_id, title, acquired, published, start, end)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    external_id TEXT NOT NULL,
    UNIQUE(source, external_id)
);
CREATE TABLE IF NOT EXISTS versions (
    id INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id),
    version INTEGER NOT NULL CHECK(version > 0),
    title TEXT NOT NULL,
    acquired TEXT NOT NULL,
    published TEXT,
    period_start TEXT,
    period_end TEXT,
    sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status = 'enregistre'),
    recorded_at TEXT NOT NULL,
    UNIQUE(document_id, version)
);
"""


_EXTRACTION_SCHEMA = """
CREATE TABLE IF NOT EXISTS extractions (
    id TEXT PRIMARY KEY,
    version_id INTEGER NOT NULL REFERENCES versions(id),
    payload TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    saved_at TEXT NOT NULL
)
"""


_OBSERVATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS observations (
    id TEXT PRIMARY KEY,
    extraction_id TEXT NOT NULL REFERENCES extractions(id),
    payload TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    UNIQUE(extraction_id, sha256)
)
"""


_NORMALIZATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS normalizations (
    id TEXT PRIMARY KEY,
    observation_id TEXT NOT NULL REFERENCES observations(id),
    payload TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    saved_at TEXT NOT NULL,
    UNIQUE(observation_id, sha256)
)
"""


_QUALITY_REPORT_SCHEMA = """
CREATE TABLE IF NOT EXISTS quality_reports (
    id TEXT PRIMARY KEY,
    normalization_id TEXT NOT NULL REFERENCES normalizations(id),
    payload TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    saved_at TEXT NOT NULL
)
"""


_ISSUERS_SCHEMA = """
CREATE TABLE IF NOT EXISTS issuers (
    id TEXT PRIMARY KEY,
    local_key TEXT NOT NULL UNIQUE
)
"""

_ISSUER_VERSIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS issuer_versions (
    issuer_id TEXT NOT NULL REFERENCES issuers(id),
    version INTEGER NOT NULL CHECK(version > 0),
    extraction_id TEXT NOT NULL REFERENCES extractions(id),
    payload TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    PRIMARY KEY(issuer_id, version)
)
"""


_ISSUER_OBSERVATION_LINKS_SCHEMA = """
CREATE TABLE IF NOT EXISTS issuer_observation_links (
    id TEXT PRIMARY KEY,
    issuer_id TEXT NOT NULL,
    issuer_version INTEGER NOT NULL,
    observation_id TEXT NOT NULL REFERENCES observations(id),
    payload TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    FOREIGN KEY (issuer_id, issuer_version) REFERENCES issuer_versions(issuer_id, version),
    UNIQUE(issuer_id, issuer_version, observation_id)
)
"""


_LINK_INVALIDATIONS_SCHEMA = """
CREATE TABLE IF NOT EXISTS issuer_link_invalidations (
    id TEXT PRIMARY KEY,
    link_id TEXT NOT NULL UNIQUE REFERENCES issuer_observation_links(id),
    payload TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    recorded_at TEXT NOT NULL
)
"""


class DocumentStore:
    """SQLite index and immutable, content-addressed files in one local directory.

    This prototype assumes a trusted local filesystem, not adversarial access to
    the archive directory. SQLite serializes registry writes. An interrupted
    process may leave an unreferenced object or staging file, never a committed
    version pointing to a partially copied object.
    """

    def __init__(self, root: str | Path = ".sigma-data", *, read_only: bool = False):
        self.root = Path(root)
        self.objects = self.root / "objects"
        self.staging = self.root / "staging"
        self.db_path = self.root / "registry.sqlite3"
        self._read_only = read_only
        if read_only:
            if not self.db_path.is_file():
                raise RegistryError("Registre introuvable.")
            with closing(self._connect()) as db:
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if version != 9:
                    raise RegistryError("Schéma incompatible avec le diagnostic en lecture seule ; sauvegarder puis migrer le registre.")
            return
        self.root.mkdir(parents=True, exist_ok=True)
        self.objects.mkdir(exist_ok=True)
        self.staging.mkdir(exist_ok=True)
        with closing(self._connect()) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9):
                raise RegistryError(f"Version de base non prise en charge : {version}.")
            if version < 9:
                # DDL and version update are transactional. Preserve the old
                # database on failure and recheck after acquiring the lock.
                db.execute("BEGIN IMMEDIATE")
                try:
                    version = db.execute("PRAGMA user_version").fetchone()[0]
                    if version not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9):
                        raise RegistryError(f"Version de base non prise en charge : {version}.")
                    if version < 2:
                        for statement in _SCHEMA.split(";"):
                            if statement.strip():
                                db.execute(statement)
                        db.execute(_EXTRACTION_SCHEMA)
                    if version < 3:
                        db.execute(_OBSERVATION_SCHEMA)
                    if version < 4:
                        db.execute(_NORMALIZATION_SCHEMA)
                    if version < 5:
                        db.execute(_QUALITY_REPORT_SCHEMA)
                    if version < 6:
                        db.execute(_ISSUERS_SCHEMA)
                        db.execute(_ISSUER_VERSIONS_SCHEMA)
                    if version < 7:
                        db.execute(_ISSUER_OBSERVATION_LINKS_SCHEMA)
                    if version < 8:
                        db.execute(_LINK_INVALIDATIONS_SCHEMA)
                    # Version 9 permits a new, cross-document link payload.
                    # Bump even without DDL so older software refuses the new format.
                    if version < 9:
                        db.execute("PRAGMA user_version = 9")
                    db.commit()
                except BaseException:
                    db.rollback()
                    raise

    def _connect(self) -> sqlite3.Connection:
        if self._read_only:
            db = sqlite3.connect(self.db_path.resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
            db.execute("PRAGMA query_only = ON")
        else:
            db = sqlite3.connect(self.db_path, timeout=30)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    def _assert_writable(self) -> None:
        if self._read_only:
            raise RegistryError("Le registre est ouvert en lecture seule.")

    def _stage_file(self, path: Path) -> tuple[Path, str]:
        if not path.is_file():
            raise RegistryError("Le fichier source est introuvable ou n'est pas un fichier.")
        temp: Path | None = None
        try:
            digest = hashlib.sha256()
            with path.open("rb") as source, tempfile.NamedTemporaryFile(
                mode="wb", dir=self.staging, prefix="import-", delete=False
            ) as target:
                temp = Path(target.name)
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
                    target.write(chunk)
                target.flush()
                os.fsync(target.fileno())
            return temp, digest.hexdigest()
        except Exception:
            if temp is not None:
                temp.unlink(missing_ok=True)
            raise

    @staticmethod
    def _hash_file(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _insert_version(db: sqlite3.Connection, document_id: int, version: int,
                        metadata: Metadata, digest: str) -> None:
        db.execute(
            """INSERT INTO versions (document_id, version, title, acquired, published,
                 period_start, period_end, sha256, status, recorded_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'enregistre', ?)""",
            (document_id, version, metadata.title, metadata.acquired, metadata.published,
             metadata.period_start, metadata.period_end, digest,
             datetime.now(timezone.utc).isoformat(timespec="microseconds")),
        )

    def save(self, path: str | Path, metadata: Metadata, *, revise: bool = False) -> dict[str, Any]:
        self._assert_writable()
        metadata = metadata.validated()
        staged, digest = self._stage_file(Path(path))
        object_path = self.objects / digest
        created_object = False
        committed = False
        db: sqlite3.Connection | None = None
        try:
            db = self._connect()
            db.execute("BEGIN IMMEDIATE")
            document = db.execute(
                "SELECT id FROM documents WHERE source = ? AND external_id = ?",
                (metadata.source, metadata.document_id),
            ).fetchone()
            if document is None:
                if revise:
                    raise RegistryError("Document introuvable : impossible de créer une révision.")
                document_id = db.execute(
                    "INSERT INTO documents (source, external_id) VALUES (?, ?)",
                    (metadata.source, metadata.document_id),
                ).lastrowid
                assert document_id is not None
                latest = None
            else:
                document_id = document["id"]
                latest = db.execute(
                    "SELECT * FROM versions WHERE document_id = ? ORDER BY version DESC LIMIT 1",
                    (document_id,),
                ).fetchone()
                if latest is None:
                    raise RegistryError("Registre incohérent : document sans version.")

            current = (metadata.title, metadata.acquired, metadata.published,
                       metadata.period_start, metadata.period_end, digest)
            previous = (tuple(latest[key] for key in ("title", "acquired", "published",
                        "period_start", "period_end", "sha256")) if latest else None)
            same = latest is not None and current == previous
            if latest is not None and not same and not revise:
                raise ConflictError("Document différent : utilisez explicitement la commande revise.")

            # Verify an existing object even for a repeated import; never silently
            # accept a missing or corrupted original for a committed version.
            if object_path.exists():
                if not object_path.is_file() or self._hash_file(object_path) != digest:
                    raise RegistryError("Objet archivé corrompu ou inaccessible ; import interrompu.")
            elif same:
                raise RegistryError("Original archivé manquant ; import interrompu.")
            else:
                os.replace(staged, object_path)
                created_object = True

            if same:
                result = {"created": False, "version": latest["version"], "sha256": digest}
            else:
                version = latest["version"] + 1 if latest else 1
                self._insert_version(db, document_id, version, metadata, digest)
                result = {"created": True, "version": version, "sha256": digest}
            db.commit()
            committed = True
            return result
        finally:
            # Remove an uncommitted new object while still holding the write lock;
            # otherwise another writer could reference it between rollback and unlink.
            try:
                if created_object and not committed:
                    object_path.unlink(missing_ok=True)
            finally:
                if db is not None:
                    if not committed:
                        db.rollback()
                    db.close()
                staged.unlink(missing_ok=True)

    def list_documents(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as db:
            rows = db.execute(
                """SELECT d.source, d.external_id AS document_id, v.version, v.title,
                          v.status, v.recorded_at
                   FROM documents d JOIN versions v ON v.document_id = d.id
                   WHERE v.version = (SELECT MAX(v2.version) FROM versions v2
                                      WHERE v2.document_id = d.id)
                   ORDER BY d.source, d.external_id"""
            ).fetchall()
            return [dict(row) for row in rows]

    def history(self, source: str, document_id: str) -> list[dict[str, Any]]:
        source = _required(source, "La source")
        document_id = _required(document_id, "L'identifiant du document")
        with closing(self._connect()) as db:
            rows = db.execute(
                """SELECT d.source, d.external_id AS document_id, v.version, v.title,
                          v.acquired, v.published, v.period_start, v.period_end,
                          v.sha256, v.status, v.recorded_at
                   FROM documents d JOIN versions v ON v.document_id = d.id
                   WHERE d.source = ? AND d.external_id = ? ORDER BY v.version""",
                (source, document_id),
            ).fetchall()
        if not rows:
            raise RegistryError("Document introuvable.")
        return [dict(row) for row in rows]
