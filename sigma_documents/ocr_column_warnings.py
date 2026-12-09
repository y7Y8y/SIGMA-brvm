"""Warning-only geometry review of OCR number boxes, with a human-supplied boundary.

No table reconstruction, correction, value import or claim of completeness.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path

_NUMBER = re.compile(r'\s*[-+−(]?\s*[0-9][0-9\s.,]*\s*\)?\s*\Z', re.ASCII)
_MAX_FILE = 10_000_000
_MAX_BOXES = 5000
_MAX_OVERLAPS = 10_000


def column_warnings(ocr: dict, boundary: float) -> dict:
    """Flag number-like boxes crossing the chosen vertical boundary or overlapping.

    Coordinates are the rendered image's pixels. Bounding rectangles are conservative,
    and the boundary must be measured by a reviewer on exactly that image.
    """
    try:
        page = ocr['page']
        width, height = page['width_pixels'], page['height_pixels']
        boxes = ocr['boxes']
        if (ocr['method'] != 'ocr_une_page_rapidocr_v1' or
                type(width) is not int or type(height) is not int or width <= 0 or height <= 0 or
                not isinstance(boxes, list) or len(boxes) > _MAX_BOXES or
                isinstance(boundary, bool) or not isinstance(boundary, (int, float)) or
                not math.isfinite(boundary) or not 0 < boundary < width):
            raise ValueError('Métadonnées ou frontière invalides.')
        numeric = []
        indexes = set()
        for b in boxes:
            index, text, polygon = b['index'], b['text'], b['polygon_pixels']
            if type(index) is not int or index < 0 or index in indexes or not isinstance(text, str):
                raise ValueError('Boîte ou indice invalide.')
            indexes.add(index)
            if not isinstance(polygon, list) or len(polygon) != 4:
                raise ValueError('Polygone invalide.')
            for point in polygon:
                if (not isinstance(point, list) or len(point) != 2 or
                    any(isinstance(n, bool) or not isinstance(n, (int, float)) or not math.isfinite(n) for n in point)):
                    raise ValueError('Coordonnée invalide.')
            if _NUMBER.fullmatch(text):
                xs = [p[0] for p in polygon]; ys = [p[1] for p in polygon]
                numeric.append((index, min(xs), min(ys), max(xs), max(ys)))
        crossing = [a[0] for a in numeric if a[1] < boundary < a[3]]
        overlaps = []
        truncated = False
        for pos, a in enumerate(numeric):
            for b in numeric[pos + 1:]:
                if min(a[3], b[3]) > max(a[1], b[1]) and min(a[4], b[4]) > max(a[2], b[2]):
                    if len(overlaps) == _MAX_OVERLAPS:
                        truncated = True
                        break
                    overlaps.append([a[0], b[0]])
            if truncated:
                break
        return {'method': 'alertes_geometrie_ocr_v1', 'qualification': 'non_evaluee',
                'original_sha256': ocr['original_sha256'], 'page': page['page'],
                'png_sha256': page['png_sha256'], 'boundary_pixels': boundary,
                'numeric_boxes_examined': len(numeric), 'crossing_boundary': crossing,
                'overlapping_numeric_boxes': overlaps, 'overlaps_truncated': truncated,
                'limitations': ['Frontière fournie manuellement, non vérifiée.',
                                'Rectangles englobants, pas les polygones exacts.',
                                'Aucune alerte ne garantit la justesse ou la présence des cellules.',
                                'Aucune correction ni observation financière créée.']}
    except (KeyError, TypeError) as exc:
        raise ValueError('Résultat OCR invalide.') from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Alertes de géométrie OCR : frontière de colonne mesurée manuellement en pixels.')
    parser.add_argument('ocr_json', type=Path)
    parser.add_argument('--boundary', type=float, required=True)
    args = parser.parse_args(argv)
    try:
        if args.ocr_json.stat().st_size > _MAX_FILE:
            raise ValueError('Fichier OCR trop volumineux.')
        data = args.ocr_json.read_bytes()
        if len(data) > _MAX_FILE:
            raise ValueError('Fichier OCR trop volumineux.')
        result = column_warnings(json.loads(data), args.boundary)
        result['ocr_json_sha256'] = hashlib.sha256(data).hexdigest()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, ValueError, UnicodeError) as exc:
        print(f'Erreur : {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
