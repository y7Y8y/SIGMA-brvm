"""Acquire pinned third-party text artifacts, clearly separated from PDF originals."""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .store import RegistryError

_REPO = "DylaneTrader/Scraper-BRVM"
_PREFIX = "data/rapports_societes/textes/"
_COMMIT = re.compile(r"[0-9a-f]{40}\Z")
_SEGMENT = re.compile(r"[A-Za-z0-9_\-.]+\Z")
_SHA256 = re.compile(r"[0-9a-f]{64}\Z")
_MAX_TEXT = 1_000_000
_MAX_RESPONSE = 2_000_000


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _parameters(path: str, commit: str) -> tuple[str, str]:
    if not isinstance(commit, str) or not _COMMIT.fullmatch(commit):
        raise RegistryError("Le commit Git doit être une empreinte hexadécimale complète de 40 caractères.")
    if (not isinstance(path, str) or not path.startswith(_PREFIX) or not path.endswith(".txt")
            or any(not _SEGMENT.fullmatch(part) or part in (".", "..") for part in path.split("/"))):
        raise RegistryError("Chemin de texte tiers non pris en charge.")
    return path, commit


def fetch_text(path: str, commit: str) -> tuple[bytes, str]:
    """Get one public GitHub contents API response; do not follow redirects."""
    path, commit = _parameters(path, commit)
    url = f"https://api.github.com/repos/{_REPO}/contents/{quote(path, safe='/')}?ref={commit}"
    request = Request(url, headers={"User-Agent": "SIGMA-BRVM-text-pilot/1", "Accept": "application/vnd.github+json"})
    try:
        with build_opener(_NoRedirect()).open(request, timeout=20) as response:
            raw = response.read(_MAX_RESPONSE + 1)
        if len(raw) > _MAX_RESPONSE:
            raise RegistryError("Réponse distante trop volumineuse.")
        payload = json.loads(raw)
        return decode_response(payload, path, commit)
    except RegistryError:
        raise
    except (HTTPError, URLError, TimeoutError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise RegistryError(f"Téléchargement du texte tiers impossible ({type(exc).__name__}).") from exc


def decode_response(payload: Any, path: str, commit: str) -> tuple[bytes, str]:
    """Validate the returned Git blob, not its accounting correctness."""
    _parameters(path, commit)
    if (not isinstance(payload, dict) or payload.get("type") != "file" or payload.get("path") != path
            or payload.get("encoding") != "base64" or type(payload.get("size")) is not int
            or not 0 < payload["size"] <= _MAX_TEXT
            or not isinstance(payload.get("sha"), str) or not _COMMIT.fullmatch(payload["sha"])
            or not isinstance(payload.get("content"), str)):
        raise RegistryError("Réponse GitHub incohérente ou texte trop volumineux.")
    try:
        # The GitHub JSON format inserts LF/CR in its base64; reject other junk.
        encoded = payload["content"].replace("\n", "").replace("\r", "")
        data = base64.b64decode(encoded, validate=True)
        text = data.decode("utf-8", errors="strict")
    except (binascii.Error, UnicodeError, ValueError) as exc:
        raise RegistryError("Contenu du texte tiers invalide.") from exc
    if len(data) != payload["size"] or not text.strip() or "\x00" in text:
        raise RegistryError("Taille ou contenu du texte tiers invalide.")
    git_hash = hashlib.sha1(b"blob " + str(len(data)).encode("ascii") + b"\0" + data).hexdigest()
    if git_hash != payload["sha"]:
        raise RegistryError("Empreinte Git du texte incohérente.")
    return data, git_hash


def _write_once(path: Path, content: bytes) -> bool:
    """Publish atomically without overwriting; callers compare existing contents."""
    fd, temp_name = tempfile.mkstemp(prefix=".sigma-", dir=path.parent)
    tmp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        try:
            os.link(tmp, path, follow_symlinks=False)
            return True
        except FileExistsError:
            return False
    finally:
        tmp.unlink(missing_ok=True)


def _regular_bytes(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise RegistryError("Fichier local manquant ou non régulier.")
    if path.stat().st_size > _MAX_RESPONSE:
        raise RegistryError("Fichier local trop volumineux.")
    return path.read_bytes()


def _manifest_fields(path: str, commit: str, data: bytes, git_blob: str) -> dict[str, Any]:
    sha256 = hashlib.sha256(data).hexdigest()
    return {"schema_version": 1, "kind": "texte_extrait_par_un_tiers_pas_pdf_original",
            "repository": _REPO, "commit": commit, "path": path, "git_blob_sha1": git_blob,
            "text_sha256": sha256, "size_bytes": len(data),
            "artifact_url": f"https://github.com/{_REPO}/blob/{commit}/{quote(path, safe='/')}",
            "qualification": "non_evaluee", "issuer_identity": "non_verifiee",
            "limitations": ["Texte provenant d'un tiers : ce n'est pas le PDF original.",
                            "Les pages et cellules, l'émetteur et les chiffres ne sont pas validés."]}


def archive_text(root: Path, path: str, commit: str, data: bytes, git_blob: str) -> dict[str, Any]:
    """Store exactly a third-party text file and a manifest, never call it a PDF."""
    path, commit = _parameters(path, commit)
    if not isinstance(data, bytes) or not 0 < len(data) <= _MAX_TEXT:
        raise RegistryError("Texte tiers invalide ou trop volumineux.")
    payload = {"type": "file", "path": path, "encoding": "base64", "size": len(data),
               "sha": git_blob, "content": base64.b64encode(data).decode("ascii")}
    decode_response(payload, path, commit)
    root = Path(root)
    objects, manifests = root / "objects", root / "manifests"
    for directory in (root, objects, manifests):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        if directory.is_symlink() or not directory.is_dir():
            raise RegistryError("Répertoire d'archive non valide.")
    sha256 = hashlib.sha256(data).hexdigest()
    key = hashlib.sha256(f"{_REPO}\n{commit}\n{path}".encode()).hexdigest()
    stable = _manifest_fields(path, commit, data, git_blob)
    object_path, manifest_path = objects / sha256, manifests / (key + ".json")
    _write_once(object_path, data)
    if hashlib.sha256(_regular_bytes(object_path)).hexdigest() != sha256:
        raise RegistryError("Objet texte local corrompu ; opération interrompue.")
    record = {**stable, "acquired_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    encoded = json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2).encode("utf-8") + b"\n"
    created = _write_once(manifest_path, encoded)
    try:
        actual = json.loads(_regular_bytes(manifest_path))
        if not isinstance(actual, dict) or set(actual) != set(record):
            raise ValueError
        if json.dumps({k: v for k, v in actual.items() if k != "acquired_at_utc"}, sort_keys=True) != json.dumps(stable, sort_keys=True):
            raise ValueError
        timestamp = datetime.fromisoformat(actual["acquired_at_utc"])
        if timestamp.utcoffset() != timezone.utc.utcoffset(None):
            raise ValueError
    except (UnicodeError, json.JSONDecodeError, ValueError, TypeError, KeyError) as exc:
        raise RegistryError("Manifeste existant invalide ou contradictoire.") from exc
    return {"created": created, "manifest_id": key, "manifest": actual}


def read_archived_text(root: Path, manifest_id: str) -> tuple[dict[str, Any], str]:
    """Recheck manifest fields, content hash and Git blob before reading."""
    if not isinstance(manifest_id, str) or not _SHA256.fullmatch(manifest_id):
        raise RegistryError("Identifiant de manifeste invalide.")
    try:
        record = json.loads(_regular_bytes(Path(root) / "manifests" / (manifest_id + ".json")))
        if not isinstance(record, dict):
            raise ValueError
        path, commit = _parameters(record["path"], record["commit"])
        expected = hashlib.sha256(f"{_REPO}\n{commit}\n{path}".encode()).hexdigest()
        digest = record["text_sha256"]
        if (expected != manifest_id or record["repository"] != _REPO or
                record["kind"] != "texte_extrait_par_un_tiers_pas_pdf_original" or
                record["qualification"] != "non_evaluee" or record["issuer_identity"] != "non_verifiee" or
                not isinstance(digest, str) or not _SHA256.fullmatch(digest)):
            raise ValueError
        data = _regular_bytes(Path(root) / "objects" / digest)
        if hashlib.sha256(data).hexdigest() != digest or len(data) != record["size_bytes"]:
            raise ValueError
        payload = {"type": "file", "path": path, "encoding": "base64", "size": len(data),
                   "sha": record["git_blob_sha1"], "content": base64.b64encode(data).decode("ascii")}
        decode_response(payload, path, commit)
        stable = _manifest_fields(path, commit, data, record["git_blob_sha1"])
        if (set(record) != set(stable) | {"acquired_at_utc"} or
                json.dumps({k: v for k, v in record.items() if k != "acquired_at_utc"}, sort_keys=True) != json.dumps(stable, sort_keys=True)):
            raise ValueError
        timestamp = datetime.fromisoformat(record["acquired_at_utc"])
        if timestamp.utcoffset() != timezone.utc.utcoffset(None):
            raise ValueError
        return record, data.decode("utf-8")
    except RegistryError:
        raise
    except (KeyError, ValueError, TypeError, UnicodeError, json.JSONDecodeError) as exc:
        raise RegistryError("Manifeste ou texte archivé incohérent.") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Archiver un texte tiers GitHub à un commit immuable, pas un PDF.")
    parser.add_argument("--storage", type=Path, default=Path(".sigma-data/third-party-text"))
    parser.add_argument("--path", required=True)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args(argv)
    try:
        data, git_blob = fetch_text(args.path, args.commit)
        print(json.dumps(archive_text(args.storage, args.path, args.commit, data, git_blob), ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
