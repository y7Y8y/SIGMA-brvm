"""Experimental position-preserving PDF extraction, not a table interpreter."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any, Sequence

from .store import DocumentStore, RegistryError


def extract_pdf_layout(store: DocumentStore, source: str, document_id: str,
                       version: int | None = None, pages: Sequence[int] | None = None) -> dict[str, Any]:
    """Extract words and PDF bounding boxes from an unchanged registered original.

    Word indices preserve MuPDF extraction order, not necessarily visual order.
    Coordinates use MuPDF's unrotated page coordinate system in points. No values,
    labels, periods or table cells are associated or financially validated.
    """
    if version is not None and (isinstance(version, bool) or not isinstance(version, int) or version < 1):
        raise RegistryError("La version doit être un entier strictement positif.")
    if pages is not None:
        if (not pages or any(isinstance(n, bool) or not isinstance(n, int) or n < 1 for n in pages)
                or len(set(pages)) != len(pages)):
            raise RegistryError("Les pages doivent être des entiers positifs distincts et non vides.")
    history = store.history(source, document_id)
    selected = history[-1] if version is None else next((v for v in history if v["version"] == version), None)
    if selected is None:
        raise RegistryError("Version du document introuvable.")
    digest = selected["sha256"]
    if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise RegistryError("Empreinte du document invalide dans le registre.")
    original = store.objects / digest
    if original.is_symlink() or not original.is_file():
        raise RegistryError("Original archivé manquant ou non régulier.")
    data = original.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise RegistryError("L'empreinte de l'original archivé est incorrecte.")
    try:
        import pymupdf
    except ImportError as exc:
        raise RegistryError("Extraction PDF indisponible : installer l'option [pdf] de SIGMA.") from exc
    try:
        with pymupdf.open(stream=data, filetype="pdf") as pdf:
            if not pdf.is_pdf or pdf.needs_pass or pdf.page_count < 1:
                raise RegistryError("PDF non exploitable ou protégé par mot de passe.")
            selected_pages = list(pages) if pages is not None else list(range(1, pdf.page_count + 1))
            if any(page > pdf.page_count for page in selected_pages):
                raise RegistryError("Page demandée hors du document.")
            extracted = []
            for number in selected_pages:
                page = pdf[number - 1]
                words = page.get_text("words", sort=False)
                # Do not sort or combine words; preserve evidence even with duplicate text.
                extracted.append({
                    "page": number,
                    "rotation": page.rotation,
                    "page_rect_rotated": list(page.rect),
                    "coordinate_system": "pymupdf_unrotated_page_points",
                    "status": "mots_extraits_non_valides" if words else "texte_absent_a_examiner",
                    "words": [{"index": i, "bbox": list(w[:4]), "text": w[4],
                               "block": w[5], "line": w[6], "word": w[7]}
                              for i, w in enumerate(words)],
                })
            return {
                "schema_version": 1,
                "method": "pymupdf-word-layout-v1",
                "engine_version": pymupdf.__version__,
                "document": selected,
                "original_sha256": digest,
                "page_count": pdf.page_count,
                "pdf_repaired_by_engine": bool(pdf.is_repaired),
                "ocr_used": False,
                "qualification": "non_evaluee",
                "usage": "experimental_ne_pas_utiliser_pour_investir",
                "limitations": ["Aucune cellule, année, unité ou valeur financière n'est identifiée automatiquement.",
                                "Les positions extraites ne prouvent ni l'ordre visuel ni la structure des tableaux.",
                                "Les pages sans texte nécessitent un examen et éventuellement de l'OCR."],
                "pages": extracted,
            }
    except RegistryError:
        raise
    except (pymupdf.FileDataError, ValueError, RuntimeError) as exc:
        raise RegistryError("PDF illisible ou extraction impossible.") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Extraire les positions de mots d'un PDF enregistré, à titre expérimental.")
    parser.add_argument("--storage", type=Path, default=Path(".sigma-data"))
    parser.add_argument("--source", required=True)
    parser.add_argument("--document-id", required=True)
    parser.add_argument("--version", type=int)
    parser.add_argument("--page", type=int, action="append", required=True,
                        help="Numéro de page à extraire (répéter pour plusieurs pages).")
    args = parser.parse_args(argv)
    try:
        result = extract_pdf_layout(DocumentStore(args.storage, read_only=True), args.source,
                                    args.document_id, args.version, args.page)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError, sqlite3.Error) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
