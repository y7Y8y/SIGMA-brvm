"""Local, opt-in OCR of one registered PDF page, preserving image coordinates.

OCR output is unvalidated source evidence, never a financial observation.
No network, persistence, interpretation, table reconstruction or auto-promotion.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

from .store import DocumentStore, RegistryError

_MAX_PDF_BYTES = 20_000_000
_MAX_PIXELS = 20_000_000
_MAX_RESULTS = 5_000
_MAX_PNG_BYTES = 50_000_000


def _ocr(png: bytes) -> tuple[Any, dict[str, Any]]:
    try:
        import cv2
        import numpy
        import onnxruntime
        import rapidocr_onnxruntime
        from rapidocr_onnxruntime import RapidOCR
        version = importlib.metadata.version('rapidocr-onnxruntime')
        if version != '1.4.4':
            raise RegistryError('Version OCR non prise en charge ; utiliser rapidocr-onnxruntime 1.4.4.')
        models = Path(rapidocr_onnxruntime.__file__).parent / 'models'
        names = ('ch_PP-OCRv4_det_infer.onnx', 'ch_ppocr_mobile_v2.0_cls_infer.onnx', 'ch_PP-OCRv4_rec_infer.onnx')
        hashes = {}
        for name in names:
            path = models / name
            if path.is_symlink() or not path.is_file():
                raise RegistryError('Modèle OCR manquant ou non régulier.')
            hashes[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        config = Path(rapidocr_onnxruntime.__file__).parent / 'config.yaml'
        if config.is_symlink() or not config.is_file():
            raise RegistryError('Configuration OCR manquante ou non régulière.')
        config_hash = hashlib.sha256(config.read_bytes()).hexdigest()
        engine = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
        result, _timings = engine(png)
        return result or [], {'name': 'rapidocr-onnxruntime', 'version': version, 'model_sha256': hashes,
                              'config_sha256': config_hash, 'onnxruntime_version': onnxruntime.__version__,
                              'opencv_version': cv2.__version__, 'numpy_version': numpy.__version__,
                              'intra_op_num_threads': 1, 'inter_op_num_threads': 1}
    except RegistryError:
        raise
    except (ImportError, OSError, RuntimeError, ValueError) as exc:
        raise RegistryError(f'OCR indisponible ou en échec ({type(exc).__name__}). Voir les instructions OCR.') from exc


def _boxes(result: Any, width: int, height: int) -> list[dict[str, Any]]:
    if not isinstance(result, (list, tuple)) or len(result) > _MAX_RESULTS:
        raise RegistryError('Résultat OCR invalide ou trop volumineux.')
    boxes = []
    for i, item in enumerate(result):
        if not isinstance(item, (list, tuple)) or len(item) != 3:
            raise RegistryError('Boîte OCR invalide.')
        polygon, text, score = item
        if (not isinstance(polygon, (list, tuple)) or len(polygon) != 4 or
                not isinstance(text, str) or len(text) > 2000 or
                not isinstance(score, (float, int)) or isinstance(score, bool) or
                not math.isfinite(score) or not 0 <= score <= 1):
            raise RegistryError('Boîte OCR invalide.')
        points = []
        for point in polygon:
            if (not isinstance(point, (list, tuple)) or len(point) != 2 or
                    any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) for n in point)):
                raise RegistryError('Coordonnées OCR invalides.')
            points.append([float(point[0]), float(point[1])])
        boxes.append({'index': i, 'polygon_pixels': points, 'text': text, 'confidence': float(score),
                      'outside_image': any(not (0 <= x <= width and 0 <= y <= height) for x, y in points)})
    return boxes


def ocr_registered_page(store: DocumentStore, source: str, document_id: str, page_number: int,
                        *, version: int | None = None, dpi: int = 144) -> tuple[dict[str, Any], bytes]:
    if type(page_number) is not int or page_number < 1:
        raise RegistryError('Page invalide.')
    if version is not None and (type(version) is not int or version < 1):
        raise RegistryError('Version invalide.')
    if type(dpi) is not int or not 72 <= dpi <= 200:
        raise RegistryError('Résolution invalide : utiliser de 72 à 200 DPI.')
    history = store.history(source, document_id)
    selected = history[-1] if version is None else next((v for v in history if v['version'] == version), None)
    if selected is None:
        raise RegistryError('Version du document introuvable.')
    digest = selected['sha256']
    if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise RegistryError('Empreinte du document invalide.')
    original = store.objects / digest
    if original.is_symlink() or not original.is_file() or original.stat().st_size > _MAX_PDF_BYTES:
        raise RegistryError('Original absent, non régulier ou trop volumineux.')
    data = original.read_bytes()
    if len(data) > _MAX_PDF_BYTES:
        raise RegistryError('Original trop volumineux.')
    if hashlib.sha256(data).hexdigest() != digest:
        raise RegistryError("Empreinte de l'original incorrecte.")
    try:
        import pymupdf
    except ImportError as exc:
        raise RegistryError('Installer PyMuPDF pour le rendu de page.') from exc
    try:
        with pymupdf.open(stream=data, filetype='pdf') as pdf:
            if not pdf.is_pdf or pdf.needs_pass or pdf.page_count < 1:
                raise RegistryError('PDF illisible, vide ou protégé.')
            if page_number > pdf.page_count:
                raise RegistryError('Page hors du document.')
            page = pdf[page_number - 1]
            # Estimate BEFORE allocating the pixmap, then verify its real dimensions.
            scale = dpi / 72
            rect = page.rect
            width_est, height_est = math.ceil(rect.width * scale), math.ceil(rect.height * scale)
            if width_est <= 0 or height_est <= 0 or width_est * height_est > _MAX_PIXELS:
                raise RegistryError('Page rendue trop volumineuse.')
            pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False, colorspace=pymupdf.csRGB)
            if pix.width * pix.height > _MAX_PIXELS:
                raise RegistryError('Page rendue trop volumineuse.')
            png = pix.tobytes('png')
            if len(png) > _MAX_PNG_BYTES:
                raise RegistryError('Image rendue trop volumineuse.')
            width, height = pix.width, pix.height
            page_info = {'page': page_number, 'rotation': page.rotation, 'page_rect_rotated': list(rect),
                         'width_pixels': width, 'height_pixels': height, 'dpi': dpi,
                         'png_sha256': hashlib.sha256(png).hexdigest()}
            repaired = bool(pdf.is_repaired)
    except RegistryError:
        raise
    except (pymupdf.FileDataError, ValueError, RuntimeError, OverflowError) as exc:
        raise RegistryError('Rendu PDF impossible.') from exc
    raw, engine_info = _ocr(png)
    return ({'schema_version': 1, 'method': 'ocr_une_page_rapidocr_v1', 'document': selected,
             'original_sha256': digest, 'page': page_info, 'render_engine': f'PyMuPDF {pymupdf.__version__}',
             'ocr_engine': engine_info, 'pdf_repaired_by_engine': repaired, 'boxes': _boxes(raw, width, height),
             'coordinate_system': 'pixels_image_rendue_orientation_affichee_origine_haut_gauche',
             'qualification': 'non_evaluee', 'persisted': False, 'review_image_written': False,
             'limitations': ["L'OCR peut altérer chiffres, espaces, signes et libellés, même à forte confiance.",
                             'Les boîtes et leur ordre ne constituent pas une reconstruction de tableau.',
                             "Une revue visuelle du PDF original est indispensable ; aucune donnée financière n'est validée.",
                             'Cette sortie expérimentale ne modifie ni le registre ni les observations.']}, png)


def _write_new_image(path: Path, data: bytes, storage: Path) -> None:
    # A generated image must not overwrite an original or registry metadata.
    resolved = path.resolve(strict=False)
    if resolved == storage.resolve() or storage.resolve() in resolved.parents:
        raise RegistryError("L'image de revue doit être hors du registre documentaire.")
    try:
        with path.open('xb') as f:
            f.write(data)
    except FileExistsError as exc:
        raise RegistryError('Le fichier image existe déjà ; aucun écrasement effectué.') from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='OCR expérimental local sur une page de PDF enregistré.')
    parser.add_argument('--storage', type=Path, default=Path('.sigma-data'))
    parser.add_argument('--source', required=True)
    parser.add_argument('--document-id', required=True)
    parser.add_argument('--version', type=int)
    parser.add_argument('--page', type=int, required=True)
    parser.add_argument('--dpi', type=int, default=144)
    parser.add_argument('--image-output', type=Path, help="Chemin PNG nouveau hors registre, optionnel ; peut contenir des données sensibles.")
    args = parser.parse_args(argv)
    try:
        store = DocumentStore(args.storage, read_only=True)
        result, png = ocr_registered_page(store, args.source, args.document_id, args.page, version=args.version, dpi=args.dpi)
        if args.image_output is not None:
            if args.image_output.suffix.lower() != '.png':
                raise RegistryError("L'image de revue doit avoir une extension .png.")
            _write_new_image(args.image_output, png, store.root)
            result['review_image_written'] = True
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError, sqlite3.Error) as exc:
        print(f'Erreur : {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
