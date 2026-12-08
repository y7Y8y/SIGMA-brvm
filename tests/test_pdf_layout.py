import hashlib
import json
import subprocess
import sys

import pymupdf
import pytest

from sigma_documents.pdf_layout import extract_pdf_layout
from sigma_documents.store import DocumentStore, Metadata, RegistryError


@pytest.fixture
def layout_store(tmp_path):
    path = tmp_path / "synthetic.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        # Deliberately write the 2024 numbers first: extraction order can differ
        # from the visual order, but the bounding boxes are retained.
        page.insert_text((350, 100), "2024")
        page.insert_text((350, 140), "400")
        page.insert_text((200, 100), "2025")
        page.insert_text((60, 140), "PNB")
        page.insert_text((200, 140), "800")
        pdf.new_page()  # textless page; not automatically classified as a scan
        rotated = pdf.new_page()
        rotated.insert_text((40, 50), "Rotation")
        rotated.set_rotation(90)
        pdf.save(path)
    store = DocumentStore(tmp_path / "registry")
    store.save(path, Metadata("fictif", "table", "Table", "2026-01-01"))
    return store


def test_layout_preserves_geometry_and_does_not_infer_period(layout_store):
    before = hashlib.sha256(layout_store.db_path.read_bytes()).hexdigest()
    output = extract_pdf_layout(DocumentStore(layout_store.root, read_only=True), "fictif", "table", pages=[1])
    words = output["pages"][0]["words"]
    assert [w["text"] for w in words] == ["2024", "400", "2025", "PNB", "800"]
    by_text = {w["text"]: w for w in words}
    assert by_text["800"]["bbox"][0] == pytest.approx(by_text["2025"]["bbox"][0])
    assert by_text["400"]["bbox"][0] == pytest.approx(by_text["2024"]["bbox"][0])
    assert by_text["PNB"]["bbox"][1] == pytest.approx(by_text["800"]["bbox"][1])
    assert all("period" not in word and "value" not in word for word in words)
    assert output["qualification"] == "non_evaluee"
    assert output["original_sha256"] == output["document"]["sha256"]
    assert hashlib.sha256(layout_store.db_path.read_bytes()).hexdigest() == before


def test_page_order_empty_and_rotated(layout_store):
    output = extract_pdf_layout(layout_store, "fictif", "table", pages=[3, 2])
    assert output["page_count"] == 3
    assert [page["page"] for page in output["pages"]] == [3, 2]
    assert output["pages"][0]["rotation"] == 90
    assert output["pages"][0]["words"][0]["bbox"][0] == pytest.approx(40)
    assert output["pages"][0]["coordinate_system"] == "pymupdf_unrotated_page_points"
    assert output["pages"][1]["status"] == "texte_absent_a_examiner"
    assert output["pages"][1]["words"] == [] and output["ocr_used"] is False


@pytest.mark.parametrize("pages", [[], [0], [-1], [True], [1, 1], [4]])
def test_invalid_pages_rejected(layout_store, pages):
    with pytest.raises(RegistryError):
        extract_pdf_layout(layout_store, "fictif", "table", pages=pages)


def test_integrity_and_version(layout_store):
    with pytest.raises(RegistryError, match="Version"):
        extract_pdf_layout(layout_store, "fictif", "table", version=2)
    doc = layout_store.history("fictif", "table")[0]
    original = layout_store.objects / doc["sha256"]
    original.write_bytes(b"changed")
    with pytest.raises(RegistryError, match="empreinte"):
        extract_pdf_layout(layout_store, "fictif", "table")
    original.unlink()
    with pytest.raises(RegistryError, match="manquant"):
        extract_pdf_layout(layout_store, "fictif", "table")


def test_cli_json_and_error(layout_store):
    cmd = [sys.executable, "-m", "sigma_documents.pdf_layout", "--storage", str(layout_store.root),
           "--source", "fictif", "--document-id", "table", "--page", "1", "--page", "2"]
    result = subprocess.run(cmd, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert len(json.loads(result.stdout)["pages"]) == 2
    bad = subprocess.run(cmd[:-1] + ["99"], capture_output=True, text=True)
    assert bad.returncode == 1
    assert not bad.stdout and "hors du document" in bad.stderr
