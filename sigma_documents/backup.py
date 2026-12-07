"""Consistent local snapshots of the document registry, without external services."""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .store import DocumentStore, RegistryError
from .extraction_store import verify_database_extractions
from .observations import verify_database_observations
from .normalization import verify_database_normalizations
from .quality_history import verify_database_quality_reports
from .issuers import verify_database_issuers
from .issuer_observations import verify_database_links

_FORMAT = "sigma-brvm-document-backup"
_DIGEST = re.compile(r"[0-9a-f]{64}\Z")


def _regular_file(path: Path) -> None:
    if path.is_symlink() or not path.is_file():
        raise RegistryError(f"Fichier absent ou non régulier : {path.name}.")


def _directory(path: Path) -> None:
    if path.is_symlink() or not path.is_dir():
        raise RegistryError(f"Répertoire absent ou non valide : {path.name}.")


def _read_db(path: Path, *, immutable: bool = False) -> sqlite3.Connection:
    _regular_file(path)
    suffix = "?mode=ro&immutable=1" if immutable else "?mode=ro"
    return sqlite3.connect(path.resolve().as_uri() + suffix, uri=True, timeout=30)


def _database_contents(path: Path) -> list[str]:
    """Validate the snapshot and return its distinct referenced object hashes."""
    try:
        # This is already a snapshot. Immutable mode ignores sidecars and
        # avoids creating WAL/SHM files when verifying it.
        with closing(_read_db(path, immutable=True)) as db:
            db.execute("PRAGMA trusted_schema = OFF")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (1, 2, 3, 4, 5, 6, 7, 8, 9):
                raise RegistryError("Version de registre non prise en charge.")
            if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise RegistryError("La base de données a échoué au contrôle d'intégrité.")
            if db.execute("PRAGMA foreign_key_check").fetchone() is not None:
                raise RegistryError("La base contient des références invalides.")
            hashes = [row[0] for row in db.execute("SELECT DISTINCT sha256 FROM versions")]
            if version >= 2:
                verify_database_extractions(db)
            if version >= 3:
                verify_database_observations(db)
            if version >= 4:
                verify_database_normalizations(db)
            if version >= 5:
                verify_database_quality_reports(db)
            if version >= 6:
                verify_database_issuers(db)
            if version >= 7:
                verify_database_links(db, include_invalidations=version >= 8, allow_cross_document=version >= 9)
    except sqlite3.Error as exc:
        raise RegistryError(f"Base de données invalide : {exc}") from exc
    if any(not isinstance(value, str) or not _DIGEST.fullmatch(value) for value in hashes):
        raise RegistryError("Empreinte d'objet invalide dans la base.")
    return sorted(hashes)


def _distinct_paths(source: Path, destination: Path) -> None:
    source = source.resolve()
    destination = destination.resolve()
    if source == destination or source in destination.parents or destination in source.parents:
        raise RegistryError("La source et la destination ne doivent pas se chevaucher.")


def _prepare_destination(destination: Path) -> Path:
    if os.path.lexists(destination):
        raise RegistryError("La destination existe déjà ; aucun fichier ne sera écrasé.")
    if not destination.parent.is_dir():
        raise RegistryError("Le répertoire parent de la destination doit exister.")
    # The staging directory is on the same filesystem so the final rename is atomic.
    return Path(tempfile.mkdtemp(prefix=f".{destination.name}.tmp-", dir=destination.parent))


def _publish(tmp: Path, destination: Path) -> None:
    # Reserve the destination atomically, rather than racing a check followed by
    # an overwrite-capable rename. The parent and filesystem must be trusted.
    try:
        destination.mkdir()
    except FileExistsError:
        raise RegistryError("La destination existe déjà ; aucun fichier ne sera écrasé.") from None
    try:
        os.rename(tmp, destination)
    except BaseException:
        # Only remove our empty reservation; never recursively delete a target.
        try:
            destination.rmdir()
        except OSError:
            pass
        raise


def _copy_checked(source: Path, target: Path, digest: str) -> None:
    _regular_file(source)
    shutil.copyfile(source, target)
    if DocumentStore._hash_file(target) != digest:
        raise RegistryError(f"Empreinte incorrecte pour l'objet {digest}.")


def verify_backup(backup: str | Path) -> dict[str, Any]:
    """Check structural consistency and checksums, not origin or authenticity."""
    root = Path(backup)
    _directory(root)
    manifest_path = root / "manifest.json"
    _regular_file(manifest_path)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RegistryError("Manifeste de sauvegarde invalide.") from exc
    if not isinstance(manifest, dict) or manifest.get("format") != _FORMAT or manifest.get("version") != 1:
        raise RegistryError("Format ou version de sauvegarde non pris en charge.")
    db_digest = manifest.get("database_sha256")
    hashes = manifest.get("objects")
    if not isinstance(db_digest, str) or not _DIGEST.fullmatch(db_digest):
        raise RegistryError("Empreinte de base invalide dans le manifeste.")
    if (not isinstance(hashes, list) or
            any(not isinstance(h, str) or not _DIGEST.fullmatch(h) for h in hashes) or
            len(set(hashes)) != len(hashes)):
        raise RegistryError("Liste d'objets invalide dans le manifeste.")
    db_path = root / "registry.sqlite3"
    _regular_file(db_path)
    # A sidecar can alter the effective SQLite contents without changing the
    # main-file checksum. The backup format is deliberately self-contained.
    for suffix in ("-wal", "-shm", "-journal"):
        if os.path.lexists(root / ("registry.sqlite3" + suffix)):
            raise RegistryError("Fichier SQLite auxiliaire inattendu dans la sauvegarde.")
    if DocumentStore._hash_file(db_path) != db_digest:
        raise RegistryError("Empreinte de la base de données incorrecte.")
    if sorted(hashes) != _database_contents(db_path):
        raise RegistryError("Les objets du manifeste ne correspondent pas à la base.")
    objects = root / "objects"
    _directory(objects)
    for digest in hashes:
        path = objects / digest
        _regular_file(path)
        if DocumentStore._hash_file(path) != digest:
            raise RegistryError(f"Empreinte incorrecte pour l'objet {digest}.")
    return {"valid": True, "objects": len(hashes), "database_sha256": db_digest}


def create_backup(storage: str | Path, destination: str | Path) -> dict[str, Any]:
    """Copy a coherent SQLite snapshot and all referenced original files.

    The SQLite reserved lock blocks registry writers throughout the snapshot and
    object copy. It cannot protect against outside programs editing files directly.
    """
    root, dest = Path(storage), Path(destination)
    _directory(root)
    _directory(root / "objects")
    db_path = root / "registry.sqlite3"
    _regular_file(db_path)
    _distinct_paths(root, dest)
    tmp = _prepare_destination(dest)
    try:
        # The lock connection excludes application writers; a separate read-only
        # connection lets SQLite's online backup API take a coherent snapshot.
        with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=rw", uri=True, timeout=30)) as lock:
            lock.execute("BEGIN IMMEDIATE")
            try:
                with closing(_read_db(db_path)) as source, closing(sqlite3.connect(tmp / "registry.sqlite3")) as target:
                    source.backup(target)
                    # WAL sources must produce a self-contained backup without
                    # unmanifested WAL/SHM files, including after later reads.
                    if target.execute("PRAGMA journal_mode = DELETE").fetchone()[0] != "delete":
                        raise RegistryError("Impossible de finaliser l'instantané SQLite.")
                hashes = _database_contents(tmp / "registry.sqlite3")
                (tmp / "objects").mkdir()
                for digest in hashes:
                    _copy_checked(root / "objects" / digest, tmp / "objects" / digest, digest)
            finally:
                lock.rollback()
        manifest = {
            "format": _FORMAT,
            "version": 1,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="microseconds"),
            "database_sha256": DocumentStore._hash_file(tmp / "registry.sqlite3"),
            "objects": hashes,
        }
        (tmp / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        result = verify_backup(tmp)
        _publish(tmp, dest)
        return result
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)


def restore_backup(backup: str | Path, destination: str | Path) -> dict[str, Any]:
    """Restore only into a new directory, verifying the copied snapshot again."""
    root, dest = Path(backup), Path(destination)
    _distinct_paths(root, dest)
    verify_backup(root)
    tmp = _prepare_destination(dest)
    try:
        shutil.copyfile(root / "manifest.json", tmp / "manifest.json")
        shutil.copyfile(root / "registry.sqlite3", tmp / "registry.sqlite3")
        (tmp / "objects").mkdir()
        try:
            manifest = json.loads((tmp / "manifest.json").read_text(encoding="utf-8"))
            hashes = manifest["objects"]
            if not isinstance(hashes, list):
                raise ValueError
        except (UnicodeError, ValueError, KeyError, TypeError) as exc:
            raise RegistryError("Manifeste de sauvegarde invalide.") from exc
        for digest in hashes:
            # Revalidate each path after reading the copied manifest. The source may
            # have changed since the first verification.
            if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
                raise RegistryError("Empreinte invalide dans le manifeste.")
            _copy_checked(root / "objects" / digest, tmp / "objects" / digest, digest)
        result = verify_backup(tmp)
        (tmp / "manifest.json").unlink()
        (tmp / "staging").mkdir()
        _publish(tmp, dest)
        return {"restored": True, "objects": result["objects"]}
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)
