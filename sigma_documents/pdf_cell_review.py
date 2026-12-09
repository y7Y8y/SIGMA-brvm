"""Manual evidence selection and geometry warnings, never financial verification."""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from pathlib import Path
from typing import Any, Sequence

from .pdf_layout import extract_pdf_layout
from .store import DocumentStore, RegistryError


def _selection(words: list[dict[str, Any]], indices: Sequence[int], role: str) -> dict[str, Any]:
    if (not indices or any(isinstance(i, bool) or not isinstance(i, int) or i < 0 for i in indices)
            or len(set(indices)) != len(indices)):
        raise RegistryError(f"Indices {role} invalides : fournir des indices distincts positifs ou nuls.")
    lookup = {w["index"]: w for w in words}
    if any(i not in lookup for i in indices):
        raise RegistryError(f"Indice {role} absent de la page.")
    selected = [lookup[i] for i in indices]
    boxes = [word["bbox"] for word in selected]
    if any(len(b) != 4 or any(not math.isfinite(x) for x in b) or b[0] > b[2] or b[1] > b[3]
           for b in boxes):
        raise RegistryError("Coordonnées PDF invalides.")
    return {"indices": list(indices), "words": selected,
            "text_in_selected_order": " ".join(w["text"] for w in selected),
            "bbox_union": [min(b[0] for b in boxes), min(b[1] for b in boxes),
                           max(b[2] for b in boxes), max(b[3] for b in boxes)]}


def review_cell(store: DocumentStore, source: str, document_id: str, page: int,
                label_indices: Sequence[int], header_indices: Sequence[int],
                value_indices: Sequence[int], version: int | None = None) -> dict[str, Any]:
    """Describe manually chosen anchors and flag simple geometric inconsistencies.

    An empty warning list is NOT confirmation that a row, column, unit, value or
    accounting meaning is right. Input is chosen by a human, not inferred by SIGMA.
    """
    layout = extract_pdf_layout(store, source, document_id, version=version, pages=[page])
    extracted = layout["pages"][0]
    groups = {"label": _selection(extracted["words"], label_indices, "libellé"),
              "header": _selection(extracted["words"], header_indices, "en-tête"),
              "value": _selection(extracted["words"], value_indices, "valeur")}
    all_indices = [i for g in groups.values() for i in g["indices"]]
    if len(set(all_indices)) != len(all_indices):
        raise RegistryError("Un même mot ne peut pas servir à plusieurs rôles.")
    label, header, value = (groups[k]["bbox_union"] for k in ("label", "header", "value"))
    warnings = []
    if extracted["rotation"]:
        warnings.append("Page tournée : coordonnées non tournées, contrôles géométriques à interpréter avec prudence.")
    if max(label[1], value[1]) >= min(label[3], value[3]):
        warnings.append("Libellé et valeur sans chevauchement vertical : vérifier la ligne (ou libellé multiligne).")
    if header[3] >= value[1]:
        warnings.append("En-tête pas entièrement au-dessus de la valeur : vérifier la période et la disposition.")
    if max(header[0], value[0]) >= min(header[2], value[2]):
        warnings.append("En-tête et valeur sans chevauchement horizontal : vérifier la colonne (les alignements peuvent différer).")
    return {
        "schema_version": 1,
        "method": "selection_manuelle_geometrie_v1",
        "document": layout["document"],
        "original_sha256": layout["original_sha256"],
        "engine_version": layout["engine_version"],
        "pdf_repaired_by_engine": layout["pdf_repaired_by_engine"],
        "page": page,
        "rotation": extracted["rotation"],
        "coordinate_system": extracted["coordinate_system"],
        "selection": groups,
        "geometry_warnings": warnings,
        "qualification": "non_evaluee",
        "persisted": False,
        "usage": "experimental_ne_pas_utiliser_pour_investir",
        "limitations": [
            "L'absence d'avertissement ne valide pas la cellule, la période, l'unité ou le concept.",
            "Sélections manuelles sur une page ; pas de reconstruction de tableau, OCR ou validation comptable.",
            "Les rectangles et l'ordre des mots extraits peuvent différer du rendu visuel ; vérifier le PDF original.",
            "Ce résultat n'est pas relié aux observations ni utilisé par le pilote sectoriel.",
        ],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Aide expérimentale à la revue manuelle d'une cellule PDF.")
    parser.add_argument("--storage", type=Path, default=Path(".sigma-data"))
    parser.add_argument("--source", required=True)
    parser.add_argument("--document-id", required=True)
    parser.add_argument("--version", type=int)
    parser.add_argument("--page", type=int, required=True)
    for arg in ("label", "header", "value"):
        parser.add_argument(f"--{arg}", type=int, action="append", required=True,
                            help="Indice de mot, répétable, dans l'ordre choisi manuellement.")
    args = parser.parse_args(argv)
    try:
        result = review_cell(DocumentStore(args.storage, read_only=True), args.source, args.document_id,
                             args.page, args.label, args.header, args.value, args.version)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError, sqlite3.Error) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
