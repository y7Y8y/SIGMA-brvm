"""Narrow, unvalidated comparison of SICABLE balance and operating-cash-flow text."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from .manual_sample import SampleError, validate_dataset
from .sicable_text_probe import _PATH, _SOURCE, _cells, _integer
from .store import RegistryError
from .third_party_text import read_archived_text

_COLUMNS = {
    "stocks_nets": ("balance", "Stocks nets"),
    "creances_et_emplois": ("balance", "Créances et emplois assimilés nets"),
    "tresorerie_actif": ("balance", "Trésorerie-Actif"),
    "flux_operationnel": ("cashflow", "Flux de trésorerie des activités opérationnelles"),
}


def _section(lines: list[str], start: str, end: str | None) -> list[str]:
    beginnings = [i for i, line in enumerate(lines) if line.strip() == start]
    ends = [i for i, line in enumerate(lines) if line.strip() == end] if end else [len(lines)]
    if len(beginnings) != 1 or len(ends) != 1 or ends[0] <= beginnings[0]:
        raise RegistryError("Section absente, répétée ou hors ordre.")
    return lines[beginnings[0] + 1:ends[0]]


def _table(section: list[str], header: str, mode: str) -> tuple[list[str], list[int]]:
    rows = [_cells(line) for line in section if line.strip().startswith(header + "  ")]
    if len(rows) != 1 or rows[0][0] != header:
        raise RegistryError("En-tête de tableau absent ou répété.")
    years = []
    for cell in rows[0][1:]:
        match = re.fullmatch(r"31/12/(20[0-9]{2})" if mode == "balance" else r"Exercice (20[0-9]{2})", cell)
        if not match:
            raise RegistryError("Année de colonne non reconnue.")
        years.append(int(match.group(1)))
    if len(years) != len(set(years)) or not {2024, 2025}.issubset(years):
        raise RegistryError("Colonnes 2024/2025 absentes ou ambiguës.")
    return section, years


def compare_balance(manifest: dict[str, Any], text: str, data: Any) -> dict[str, Any]:
    if manifest.get("path") != _PATH or manifest.get("kind") != "texte_extrait_par_un_tiers_pas_pdf_original":
        raise RegistryError("Ce contrôle n'accepte que le texte tiers SICABLE IFRS 2025 identifié.")
    validate_dataset(data)
    issuer = next((issuer for issuer in data["issuers"] if issuer["id"] == "sicable-ci"), None)
    series = next((series for series in issuer["series"] if series["id"] == "sicable-ifrs-2025-annuel"), None) if issuer else None
    if (issuer is None or issuer["sector"] != "non_financiere" or series is None or
            series["basis"] != "IFRS" or series["unit"] != "milliers FCFA" or series["source_url"] != _SOURCE or
            [(period["start"], period["end"]) for period in series["periods"]] != [
                ("2024-01-01", "2024-12-31"), ("2025-01-01", "2025-12-31")]):
        raise RegistryError("La série déclarée ne correspond pas à ce contrôle.")
    lines = text.splitlines()
    tables: dict[str, tuple[list[str], list[int]]] = {}
    errors: dict[str, str] = {}
    for kind, start, end, header in (
        ("balance", "1 BILAN", "2 COMPTE DE RÉSULTATS", "Bilan Actif (en Milliers FCFA)"),
        ("cashflow", "3 TABLEAU DES FLUX DE TRESORERIE", None, "Flux de trésorerie (en Milliers FCFA)"),
    ):
        try:
            tables[kind] = _table(_section(lines, start, end), header, kind)
        except RegistryError as exc:
            errors[kind] = str(exc)
    checks = []
    for metric, (kind, label) in _COLUMNS.items():
        values = None
        error = errors.get(kind)
        years: list[int] = []
        if error is None:
            try:
                section, years = tables[kind]
                rows = [_cells(line) for line in section if line.strip().startswith(label + "  ")]
                if len(rows) != 1 or rows[0][0] != label or len(rows[0]) != len(years) + 1:
                    raise RegistryError("Ligne absente, répétée ou nombre de cellules incorrect.")
                values = [_integer(cell) for cell in rows[0][1:]]
            except RegistryError as exc:
                error = str(exc)
        for period in series["periods"]:
            year = int(period["end"][:4])
            declared = period["values"].get(metric)
            found = values[years.index(year)] if values is not None else None
            if declared is None:
                status = "absent_du_jeu"
            elif not re.fullmatch(r"-?(?:0|[1-9][0-9]*)", declared):
                status = "valeur_du_jeu_non_entiere"
            elif found is None:
                status = "texte_non_exploitable"
            else:
                status = "concordant" if found == declared else "divergent"
            checks.append({"metric": metric, "year": year, "declared": declared,
                           "third_party_text_value": found, "status": status, "error": error})
    return {"schema_version": 1, "method": "comparaison_texte_tiers_sicable_bilan_flux_v1",
            "artifact": {"repository": manifest["repository"], "commit": manifest["commit"],
                         "path": manifest["path"], "text_sha256": manifest["text_sha256"]},
            "series_id": series["id"], "unit": series["unit"], "checks": checks,
            "qualification": "non_evaluee",
            "limitations": ["Même document sous-jacent : aucune confirmation indépendante.",
                            "La structure textuelle et les colonnes ne sont pas vérifiées visuellement sur le PDF.",
                            "Les soldes de bilan sont à la clôture, le flux opérationnel couvre l'exercice.",
                            "Aucune authentification du PDF ni validation comptable ou conseil d'investissement."]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Comparer bilan et flux SICABLE à un texte tiers archivé ; pas une validation.")
    parser.add_argument("--storage", type=Path, default=Path(".sigma-data/third-party-text"))
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifest, text = read_archived_text(args.storage, args.manifest)
        data = json.loads(args.data.read_text(encoding="utf-8"))
        result = compare_balance(manifest, text, data)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if any(check["status"] == "divergent" for check in result["checks"]):
            return 2
        return 1 if any(check["status"] != "concordant" for check in result["checks"]) else 0
    except (RegistryError, SampleError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
