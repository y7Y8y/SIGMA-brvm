import hashlib
import json
import os
import subprocess
import sys

import pymupdf
import pytest

from sigma_documents.ocr_page import _boxes, _write_new_image, ocr_registered_page
from sigma_documents.store import DocumentStore, Metadata, RegistryError


@pytest.fixture
def sample(tmp_path):
    path = tmp_path / 'sample.pdf'
    with pymupdf.open() as pdf:
        p = pdf.new_page(width=400, height=250)
        p.insert_text((40, 50), 'FICTIF 2025 123')
        p = pdf.new_page(width=400, height=250)
        p.set_rotation(90)
        pdf.save(path)
    store = DocumentStore(tmp_path / 'registry')
    store.save(path, Metadata('synthetic', 'id', 'test', '2026-01-01'))
    return store


@pytest.fixture
def fake_ocr(monkeypatch):
    calls = []
    def run(png):
        calls.append(hashlib.sha256(png).hexdigest())
        return [[[[10, 20], [50, 20], [50, 30], [10, 30]], '123', 0.9]], {'name': 'synthetic', 'version': '1'}
    monkeypatch.setattr('sigma_documents.ocr_page._ocr', run)
    return calls


def test_hash_coordinates_and_read_only(sample, fake_ocr):
    before = hashlib.sha256(sample.db_path.read_bytes()).hexdigest()
    result, png = ocr_registered_page(DocumentStore(sample.root, read_only=True), 'synthetic', 'id', 1)
    assert result['page']['png_sha256'] == fake_ocr[0] == hashlib.sha256(png).hexdigest()
    assert result['page']['width_pixels'] == 800 and result['page']['height_pixels'] == 500
    assert result['boxes'][0]['text'] == '123' and not result['boxes'][0]['outside_image']
    assert result['qualification'] == 'non_evaluee' and not result['persisted']
    assert not result['review_image_written'] and result['original_sha256'] == sample.history('synthetic', 'id')[0]['sha256']
    assert hashlib.sha256(sample.db_path.read_bytes()).hexdigest() == before


def test_rotated_page_coordinates_reference_rendered_image(sample, fake_ocr):
    result, _ = ocr_registered_page(sample, 'synthetic', 'id', 2, dpi=144)
    assert result['page']['rotation'] == 90
    assert (result['page']['width_pixels'], result['page']['height_pixels']) == (500, 800)
    assert 'pixels_image_rendue' in result['coordinate_system']


@pytest.mark.parametrize('page,version,dpi', [(True, None, 144), (0, None, 144), (3, None, 144),
                                               (1, True, 144), (1, 2, 144), (1, None, 71), (1, None, 201)])
def test_bad_page_version_and_resolution_fail_before_ocr(sample, fake_ocr, page, version, dpi):
    with pytest.raises(RegistryError):
        ocr_registered_page(sample, 'synthetic', 'id', page, version=version, dpi=dpi)
    assert not fake_ocr


def test_tampered_missing_or_symlink_original_refused(sample, fake_ocr, tmp_path):
    original = sample.objects / sample.history('synthetic', 'id')[0]['sha256']
    original.write_bytes(b'invalid')
    with pytest.raises(RegistryError, match='Empreinte'):
        ocr_registered_page(sample, 'synthetic', 'id', 1)
    original.unlink()
    with pytest.raises(RegistryError, match='absent'):
        ocr_registered_page(sample, 'synthetic', 'id', 1)
    original.symlink_to(tmp_path / 'elsewhere')
    with pytest.raises(RegistryError):
        ocr_registered_page(sample, 'synthetic', 'id', 1)
    assert not fake_ocr


def test_boxes_preserve_data_and_refuse_corruption():
    result = _boxes([[[[-1, 0], [5, 0], [5, 5], [-1, 5]], 'x', 0.99]], 100, 100)
    assert result[0]['outside_image'] and result[0]['confidence'] == 0.99
    for bad in [[[[[0, 0]] * 4, 'x', float('nan')]],
                [[[[0, float('inf')]] * 4, 'x', 0.3]],
                [[[[0, 0]] * 4, 'x', 1.1]], [[[], 'x', 0.3]], 'not a result']:
        with pytest.raises(RegistryError):
            _boxes(bad, 100, 100)


def test_image_no_overwrite_and_never_in_registry(sample, tmp_path):
    image = tmp_path / 'review.png'
    _write_new_image(image, b'fake', sample.root)
    with pytest.raises(RegistryError, match='existe'):
        _write_new_image(image, b'new', sample.root)
    assert image.read_bytes() == b'fake'
    with pytest.raises(RegistryError, match='registre'):
        _write_new_image(sample.root / 'oops.png', b'fake', sample.root)
    link = tmp_path / 'link.png'
    link.symlink_to(sample.root / 'missing.png')
    with pytest.raises(RegistryError):
        _write_new_image(link, b'fake', sample.root)


def test_page_pixel_limit_before_ocr(sample, fake_ocr, monkeypatch):
    monkeypatch.setattr('sigma_documents.ocr_page._MAX_PIXELS', 100)
    with pytest.raises(RegistryError, match='volumineuse'):
        ocr_registered_page(sample, 'synthetic', 'id', 1)
    assert not fake_ocr


@pytest.mark.skipif(os.environ.get('SIGMA_TEST_OCR') != '1', reason='Dépendances OCR facultatives absentes par défaut')
def test_real_ocr_synthetic_image_only(tmp_path):
    # Image-only PDF, generated locally. Smoke test, not an accuracy benchmark.
    pdf_path = tmp_path / 'scan.pdf'
    with pymupdf.open() as text_pdf:
        page = text_pdf.new_page(width=600, height=300)
        page.insert_text((40, 80), 'DONNEES FICTIVES 2025', fontsize=18)
        page.insert_text((40, 150), 'PNB 51 274', fontsize=18)
        png = page.get_pixmap(matrix=pymupdf.Matrix(2, 2)).tobytes('png')
        with pymupdf.open() as scan:
            new = scan.new_page(width=600, height=300)
            new.insert_image(new.rect, stream=png)
            scan.save(pdf_path)
    with pymupdf.open(pdf_path) as scan:
        assert not scan[0].get_text().strip()
    store = DocumentStore(tmp_path / 'registry')
    store.save(pdf_path, Metadata('synthetic', 'scan', 'test', '2026-01-01'))
    result, image = ocr_registered_page(store, 'synthetic', 'scan', 1)
    assert result['ocr_engine']['version'] == '1.4.4'
    assert result['page']['png_sha256'] == hashlib.sha256(image).hexdigest()
    assert result['qualification'] == 'non_evaluee' and result['boxes']
    review = tmp_path / 'review.png'
    cmd = [sys.executable, '-m', 'sigma_documents.ocr_page', '--storage', str(store.root),
           '--source', 'synthetic', '--document-id', 'scan', '--page', '1', '--image-output', str(review)]
    run = subprocess.run(cmd, text=True, capture_output=True)
    assert run.returncode == 0 and json.loads(run.stdout)['review_image_written']
    assert hashlib.sha256(review.read_bytes()).hexdigest() == json.loads(run.stdout)['page']['png_sha256']
    again = subprocess.run(cmd, text=True, capture_output=True)
    assert again.returncode == 1 and not again.stdout and 'existe' in again.stderr
