"""Investigate SICABLE financing signs in its third-party 2025 IFRS text only."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .sicable_ifrs_history import _prepare, _row, _YEARS
from .sicable_text_probe import _PATH, _SOURCE
from .store import RegistryError
from .third_party_text import read_archived_text

_ROWS = {
    "autres_dettes": "+ Autres dettes financières",
    "remboursements": "- Remboursement des emprunts & autres dettes Financières",
    "capitaux_etrangers": "Flux de trésorerie du financement par les capitaux étrangers",
    "capitaux_propres": "Flux de trésorerie du financement par les capitaux propres",
    "financement_total": "Flux de trésorerie provenant des activités de financement",
}


def inspect_financing(manifest: dict[str, Any], text: str) -> dict[str, Any]:
    if manifest.get("path") != _PATH or manifest.get("kind") != "texte_extrait_par_un_tiers_pas_pdf_original":
        raise RegistryError("Seul le texte tiers SICABLE IFRS 2025 identifié est pris en charge.")
    tables, errors = _prepare(text)
    rows = {}
    row_errors = {}
    for name, label in _ROWS.items():
        if "flux" in errors:
            row_errors[name] = errors["flux"]
        else:
            try:
                rows[name] = _row(*tables["flux"], label)
            except RegistryError as exc:
                row_errors[name] = str(exc)
    history = []
    for year in _YEARS:
        values = {name: int(row[year]) for name, row in rows.items()}
        def difference(left: str, right: tuple[str, ...]) -> str | None:
            if any(key not in values for key in (left, *right)):
                return None
            return str(values[left] - sum(values[key] for key in right))
        history.append({"year": year, "values": {k: str(v) for k, v in values.items()},
                        "foreign_subtotal_minus_components": difference("capitaux_etrangers", ("autres_dettes", "remboursements")),
                        "financing_total_minus_subtotals": difference("financement_total", ("capitaux_propres", "capitaux_etrangers"))})
    return {"schema_version": 1, "method": "sicable_ifrs_2025_financement_texte_tiers_v1",
            "source_pdf_url_declaree": _SOURCE,
            "source_text": {"repository": manifest["repository"], "commit": manifest["commit"],
                            "path": manifest["path"], "text_sha256": manifest["text_sha256"]},
            "unit": "milliers FCFA", "history": history, "row_errors": row_errors,
            "qualification": "non_evaluee",
            "limitations": ["Texte tiers non vérifié visuellement sur le PDF original ; dates, signes et unités restent candidats.",
                            "Les écarts arithmétiques ne prouvent pas leur cause ni une erreur des comptes.",
                            "Ni correction, ni validation, ni import automatique ; vérifier les notes et la convention de signe."]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Examiner les signes de financement SICABLE sur un texte tiers archivé.")
    parser.add_argument("--storage", type=Path, default=Path(".sigma-data/third-party-text"))
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)
    try:
        manifest, text = read_archived_text(args.storage, args.manifest)
        result = inspect_financing(manifest, text)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result["row_errors"] else 0
    except (RegistryError, OSError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
