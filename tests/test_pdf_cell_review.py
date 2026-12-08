import hashlib
import json
import subprocess
import sys

import pymupdf
import pytest

from sigma_documents.pdf_cell_review import review_cell
from sigma_documents.store import DocumentStore, Metadata, RegistryError


@pytest.fixture
def sample(tmp_path):
    path = tmp_path / "synthetic.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        # The extraction order intentionally differs from the visual column order.
        for x, y, text in [(350, 100, "2024"), (350, 140, "400"),
                           (200, 100, "2025"), (60, 140, "PNB"), (200, 140, "800"),
                           (60, 180, "RESULTAT"), (200, 180, "200")]:
            page.insert_text((x, y), text)
        rotated = pdf.new_page()
        for x, y, text in [(200, 100, "2025"), (60, 140, "PNB"), (200, 140, "800")]:
            rotated.insert_text((x, y), text)
        rotated.set_rotation(90)
        pdf.save(path)
    store = DocumentStore(tmp_path / "registry")
    store.save(path, Metadata("fictif", "table", "Table", "2026-01-01"))
    return store


def test_manual_selection_is_not_validation_and_is_read_only(sample):
    before = hashlib.sha256(sample.db_path.read_bytes()).hexdigest()
    result = review_cell(DocumentStore(sample.root, read_only=True), "fictif", "table", 1, [3], [2], [4])
    assert result["selection"]["header"]["text_in_selected_order"] == "2025"
    assert result["selection"]["value"]["text_in_selected_order"] == "800"
    assert result["geometry_warnings"] == []
    assert result["qualification"] == "non_evaluee" and not result["persisted"]
    assert result["original_sha256"] == sample.history("fictif", "table")[0]["sha256"]
    assert hashlib.sha256(sample.db_path.read_bytes()).hexdigest() == before


def test_wrong_column_and_row_flagged_but_not_corrected(sample):
    result = review_cell(sample, "fictif", "table", 1, [5], [2], [1])
    assert len(result["geometry_warnings"]) == 2
    assert result["selection"]["value"]["text_in_selected_order"] == "400"


def test_geometry_can_miss_wrong_semantics(sample):
    # A geometrically aligned label is not necessarily the requested concept.
    result = review_cell(sample, "fictif", "table", 1, [5], [2], [6])
    assert result["geometry_warnings"] == []
    assert result["qualification"] == "non_evaluee"


def test_rotated_page_warned(sample):
    assert any("tournée" in w for w in review_cell(sample, "fictif", "table", 2, [1], [0], [2])["geometry_warnings"])


@pytest.mark.parametrize("label,header,value", [([], [2], [4]), ([3, 3], [2], [4]),
                        ([True], [2], [4]), ([-1], [2], [4]), ([99], [2], [4]),
                        ([3], [2], [2])])
def test_invalid_selections_refused(sample, label, header, value):
    with pytest.raises(RegistryError):
        review_cell(sample, "fictif", "table", 1, label, header, value)


def test_missing_and_modified_original_refused(sample):
    original = sample.objects / sample.history("fictif", "table")[0]["sha256"]
    original.write_bytes(b"altered")
    with pytest.raises(RegistryError, match="empreinte"):
        review_cell(sample, "fictif", "table", 1, [3], [2], [4])
    original.unlink()
    with pytest.raises(RegistryError, match="manquant"):
        review_cell(sample, "fictif", "table", 1, [3], [2], [4])


def test_cli_and_no_stdout_on_error(sample):
    cmd = [sys.executable, "-m", "sigma_documents.pdf_cell_review", "--storage", str(sample.root),
           "--source", "fictif", "--document-id", "table", "--page", "1", "--label", "3",
           "--header", "2", "--value", "4"]
    output = subprocess.run(cmd, capture_output=True, text=True)
    assert output.returncode == 0, output.stderr
    assert json.loads(output.stdout)["selection"]["value"]["text_in_selected_order"] == "800"
    output = subprocess.run(cmd[:-1] + ["99"], capture_output=True, text=True)
    assert output.returncode == 1 and not output.stdout and "absent" in output.stderr


def test_swapped_roles_or_header_below_value_warns(sample):
    result = review_cell(sample, "fictif", "table", 1, [3], [4], [2])
    assert any("au-dessus" in w for w in result["geometry_warnings"])
    assert result["qualification"] == "non_evaluee"


def test_word_order_is_explicit_not_automatically_inferred(sample):
    result = review_cell(sample, "fictif", "table", 1, [5, 3], [2], [4])
    assert result["selection"]["label"]["text_in_selected_order"] == "RESULTAT PNB"
    assert result["selection"]["label"]["indices"] == [5, 3]
    assert result["qualification"] == "non_evaluee"
