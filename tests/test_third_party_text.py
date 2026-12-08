import base64
import hashlib
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from sigma_documents.store import RegistryError
from sigma_documents.third_party_text import archive_text, decode_response, read_archived_text, _parameters

PATH = "data/rapports_societes/textes/CABC_ci/rapport.txt"
COMMIT = "a" * 40
DATA = b"textual content only\n"
GIT_SHA = hashlib.sha1(b"blob " + str(len(DATA)).encode() + b"\0" + DATA).hexdigest()


def response():
    return {"path": PATH, "type": "file", "encoding": "base64", "size": len(DATA), "sha": GIT_SHA,
            "content": base64.encodebytes(DATA).decode()}


def test_content_hash_and_idempotent_archive(tmp_path):
    assert decode_response(response(), PATH, COMMIT) == (DATA, GIT_SHA)
    one = archive_text(tmp_path, PATH, COMMIT, DATA, GIT_SHA)
    two = archive_text(tmp_path, PATH, COMMIT, DATA, GIT_SHA)
    assert one["created"] is True and two["created"] is False
    assert one["manifest"] == two["manifest"]
    record, text = read_archived_text(tmp_path, one["manifest_id"])
    assert text.encode() == DATA and record["kind"] == "texte_extrait_par_un_tiers_pas_pdf_original"
    assert record["qualification"] == "non_evaluee" and record["issuer_identity"] == "non_verifiee"


@pytest.mark.parametrize("path,commit", [("../../etc/passwd.txt", COMMIT),
       ("data/rapports_societes/textes/x/../x.txt", COMMIT), ("https://evil.example/a.txt", COMMIT),
       (PATH, "main"), (PATH, "g" * 40), (PATH, "a" * 39)])
def test_unsafe_path_or_unpinned_ref_rejected(path, commit):
    with pytest.raises(RegistryError):
        _parameters(path, commit)


@pytest.mark.parametrize("field,value", [("sha", "0" * 40), ("size", 999), ("size", True),
    ("content", "!!!"), ("path", "other"), ("encoding", "none"), ("type", "symlink")])
def test_response_validation_rejects_corruption(field, value):
    data = response()
    data[field] = value
    with pytest.raises(RegistryError):
        decode_response(data, PATH, COMMIT)


def test_read_rejects_modified_content_and_manifest(tmp_path):
    saved = archive_text(tmp_path, PATH, COMMIT, DATA, GIT_SHA)
    digest = saved["manifest"]["text_sha256"]
    obj = tmp_path / "objects" / digest
    obj.write_bytes(b"altered")
    with pytest.raises(RegistryError):
        read_archived_text(tmp_path, saved["manifest_id"])
    obj.write_bytes(DATA)
    manifest = tmp_path / "manifests" / (saved["manifest_id"] + ".json")
    record = json.loads(manifest.read_text())
    record["artifact_url"] = "https://elsewhere.example/"
    manifest.write_text(json.dumps(record))
    with pytest.raises(RegistryError):
        read_archived_text(tmp_path, saved["manifest_id"])


def test_concurrent_repeated_archive(tmp_path):
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: archive_text(tmp_path, PATH, COMMIT, DATA, GIT_SHA), range(4)))
    assert sum(r["created"] for r in results) == 1
    assert len({r["manifest_id"] for r in results}) == 1
    read_archived_text(tmp_path, results[0]["manifest_id"])


def test_symlinked_objects_are_rejected(tmp_path):
    saved = archive_text(tmp_path, PATH, COMMIT, DATA, GIT_SHA)
    obj = tmp_path / "objects" / saved["manifest"]["text_sha256"]
    obj.unlink()
    target = tmp_path / "outside"
    target.write_bytes(DATA)
    obj.symlink_to(target)
    with pytest.raises(RegistryError, match="non régulier"):
        read_archived_text(tmp_path, saved["manifest_id"])


def test_unavailable_source_does_not_create_archive(tmp_path, monkeypatch):
    from urllib.error import URLError
    from sigma_documents import third_party_text
    class Broken:
        def open(self, *args, **kwargs):
            raise URLError("offline")
    monkeypatch.setattr(third_party_text, "build_opener", lambda *a: Broken())
    with pytest.raises(RegistryError, match="impossible"):
        third_party_text.fetch_text(PATH, COMMIT)
    assert not list(tmp_path.iterdir())
