import hashlib
import http.client
import sqlite3
import subprocess
import sys
import threading
from contextlib import contextmanager
from urllib.parse import urlencode

import pymupdf
import pytest

from sigma_documents.dashboard import DashboardServer
from sigma_documents.extraction_store import save_extraction
from sigma_documents.issuer_observations import invalidate_link, save_link
from sigma_documents.issuers import save_issuer
from sigma_documents.normalization import save_normalization
from sigma_documents.observations import save_observation
from sigma_documents.store import DocumentStore, Metadata, RegistryError


@contextmanager
def running(storage=None, hosts=None):
    server = DashboardServer(("127.0.0.1", 0), storage=storage, allowed_hosts=set(hosts or ()))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        thread.join()
        server.server_close()


def request(port, path="/", *, method="GET", host=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    headers = {"Host": host or f"127.0.0.1:{port}"}
    connection.request(method, path, headers=headers)
    response = connection.getresponse()
    data = response.read().decode("utf-8")
    result = response.status, dict(response.getheaders()), data
    connection.close()
    return result


@pytest.fixture
def registry(tmp_path):
    path = tmp_path / "input.pdf"
    identity = "ALPHA SA exemple"
    value = "ALPHA SA resultat 100"
    zero = "ALPHA SA dette 0"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 72), identity)
        page.insert_text((72, 100), value)
        page.insert_text((72, 128), zero)
        pdf.save(path)
    store = DocumentStore(tmp_path / "registry")
    store.save(path, Metadata("source", "rapport", "Fictif", "2026-01-01"))
    ext = save_extraction(store, "source", "rapport")
    issuer = save_issuer(store, "alpha", "ALPHA SA", ext["id"], 1, identity)["record"]
    obs = save_observation(store, ext["id"], 1, value, "resultat", "100")["record"]
    second = save_observation(store, ext["id"], 1, zero, "dette", "0")["record"]
    return store, ext, issuer, obs, second


def test_demo_is_labeled_fictional_and_browsable():
    with running() as port:
        status, headers, text = request(port)
        assert status == 200
        assert "MODE DÉMONSTRATION" in text and "Données entièrement fictives" in text
        assert "PALMERA EXEMPLE" in text and "Invalidé" in text and "À vérifier" in text
        assert "Aucune recommandation financière" in text
        assert headers["Content-Security-Policy"].startswith("default-src 'none'")
        assert headers["Cache-Control"] == "no-store"
        assert headers["X-Content-Type-Options"] == "nosniff"
        status, _, text = request(port, "/?issuer=exemple-b")
        assert status == 200 and "Aucune observation liée" in text
        assert "Aucune normalisation enregistrée" not in text
        assert request(port, "/?issuer=missing")[0] == 404
        status, headers, body = request(port, "/", method="HEAD")
        assert status == 200 and body == "" and int(headers["Content-Length"]) > 0


def test_validations_and_host_allowlist():
    with running(hosts={"demo.example"}) as port:
        assert request(port, host="demo.example")[0] == 200
        assert request(port, host="DEMO.EXAMPLE:443")[0] == 200
        assert request(port, host="evil.example")[0] == 403
        assert request(port, host="localhost.evil.example")[0] == 403
        assert request(port, host="localhost@evil.example")[0] == 403
        assert request(port, host="localhost:bad")[0] == 403
        assert request(port, "/?issuer=x&issuer=y")[0] == 400
        assert request(port, "/?issuer=")[0] == 400
        assert request(port, "/?other=x")[0] == 400
        assert request(port, "/?bad")[0] == 400
        assert request(port, "/not-an-asset")[0] == 404
        assert request(port, "/" + "x" * 8200)[0] == 414
        assert request(port, "/", method="POST")[0] == 405


def test_real_registry_displays_provenance_invalidation_and_absence(registry):
    store, _, issuer, obs, second = registry
    first = save_link(store, "alpha", 1, obs["id"])["record"]
    save_normalization(store, obs["id"], "aucun", "aucun")
    other = save_link(store, "alpha", 1, second["id"])["record"]
    invalidate_link(store, other["id"], "Mauvaise attribution")
    before = hashlib.sha256(store.db_path.read_bytes()).hexdigest()
    with running(store.root) as port:
        status, _, text = request(port, "/?issuer=alpha")
        assert status == 200 and "MODE DÉMONSTRATION" not in text
        assert "ALPHA SA" in text and "resultat" in text and "dette" in text
        assert "source" in text and "rapport" in text and "page 1" in text
        assert "Mauvaise attribution" in text and "Invalidé" in text
        assert "Aucune normalisation enregistrée. Ce n’est pas une valeur nulle." in text
        assert "100" in text and first["link_sha256"] in text
        assert "Attributions non validées" in text
    assert hashlib.sha256(store.db_path.read_bytes()).hexdigest() == before


def test_real_registry_empty_and_missing_or_old_schema(tmp_path, registry):
    empty = DocumentStore(tmp_path / "empty")
    with running(empty.root) as port:
        status, _, body = request(port)
        assert status == 200 and "Aucun émetteur candidat enregistré" in body
        assert "Votre espace de recherche" in body
    missing = tmp_path / "not-created"
    with pytest.raises(RegistryError):
        with running(missing):
            pass
    assert not missing.exists()
    store, _, _, _, _ = registry
    with sqlite3.connect(store.db_path) as db:
        db.execute("PRAGMA user_version=8")
    with pytest.raises(RegistryError, match="lecture seule"):
        with running(store.root):
            pass
    with sqlite3.connect(store.db_path) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8


def test_user_supplied_data_escaped_in_content_and_urls(tmp_path):
    text = '<script>alert(1)</script> resultat 100'
    path = tmp_path / "source.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), text)
        pdf.save(path)
    store = DocumentStore(tmp_path / "registry")
    store.save(path, Metadata('source" onmouseover="bad', "document", "Fictif", "2026-01-01"))
    ext = save_extraction(store, 'source" onmouseover="bad', "document")
    key = 'key" & <script>'
    save_issuer(store, key, "<script>alert(1)</script>", ext["id"], 1, text)
    obs = save_observation(store, ext["id"], 1, text, "resultat", "100")["record"]
    save_link(store, key, 1, obs["id"])
    with running(store.root) as port:
        status, _, body = request(port, "/?" + urlencode({"issuer": key}))
        assert status == 200
        assert "<script>" not in body and "&lt;script&gt;" in body
        assert 'source" onmouseover="bad' not in body
        assert "source&quot; onmouseover=&quot;bad" in body
        assert 'href="/?issuer=key%22+%26+%3Cscript%3E"' in body


def test_corrupt_record_fails_closed_without_database_error_disclosure(registry):
    store, _, issuer, obs, _ = registry
    save_link(store, "alpha", 1, obs["id"])
    with sqlite3.connect(store.db_path) as db:
        db.execute("UPDATE observations SET payload='{}' WHERE id=?", (obs["id"],))
    with running(store.root) as port:
        status, _, body = request(port)
        assert status == 500 and "Registre illisible ou incohérent" in body
        assert str(store.root) not in body and "Traceback" not in body


def test_cli_refuses_network_exposure_and_invalid_hosts(tmp_path):
    base = [sys.executable, "-m", "sigma_documents.dashboard"]
    result = subprocess.run(base + ["--host", "0.0.0.0", "--storage", str(tmp_path / "missing")],
                            capture_output=True, text=True)
    assert result.returncode != 0 and "réservée au mode --demo" in result.stderr
    assert not (tmp_path / "missing").exists()
    for host in ("*.example.com", "evil.com/path", "example.com:80"):
        result = subprocess.run(base + ["--demo", "--allow-host", host], capture_output=True, text=True)
        assert result.returncode != 0 and "nom d'hôte exact" in result.stderr


def test_cross_document_identity_and_observation_provenance_are_distinct(registry, tmp_path):
    store, ext, issuer, _, _ = registry
    path = tmp_path / "financial.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((72, 72), "resultat 100")
        pdf.save(path)
    store.save(path, Metadata("other-source", "other-document", "Fictif", "2026-01-02"))
    other_ext = save_extraction(store, "other-source", "other-document")
    obs = save_observation(store, other_ext["id"], 1, "resultat 100", "resultat", "100")["record"]
    link = save_link(store, "alpha", 1, obs["id"], allow_cross_document=True)["record"]
    invalidate_link(store, link["id"], '<script>alert("x")</script>')
    # A missing original is deliberately not hidden or claimed verified by this view.
    (store.objects / ext["original_sha256"]).unlink()
    with running(store.root) as port:
        code, _, body = request(port)
        assert code == 200
        assert "source / rapport" in body and "other-source" in body and "other-document" in body
        assert ext["original_sha256"] in body and other_ext["original_sha256"] in body
        assert ext["id"] in body and other_ext["id"] in body
        assert "l’original n’est pas revérifié ici" in body
        assert '<script>alert("x")</script>' not in body
        assert "&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt;" in body
