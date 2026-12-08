"""Narrow experimental comparison with one third-party SICABLE text layout."""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from .manual_sample import SampleError, validate_dataset
from .store import RegistryError
from .third_party_text import read_archived_text

_PATH = "data/rapports_societes/textes/CABC_ci/20260311_-_etats_financiers_ifrs_-_exercice_2025_-_sicable_ci.txt"
_SOURCE = "https://www.brvm.org/sites/default/files/20260311_-_etats_financiers_ifrs_-_exercice_2025_-_sicable_ci.pdf"
_LABELS = {"chiffre_affaires": "Chiffre d'Affaires total",
           "resultat_net": "Résultat net de l'exercice : perte entre ( )"}


def _cells(line: str) -> list[str]:
    return re.split(r" {2,}", line.strip())


def _integer(cell: str) -> str:
    cell = cell.strip().replace("\u00a0", " ")
    negative = cell.startswith("(") and cell.endswith(")")
    if negative:
        cell = cell[1:-1].strip()
    if not re.fullmatch(r"(?:0|[1-9][0-9]*|[1-9][0-9]{0,2}(?: [0-9]{3})+)", cell):
        raise RegistryError("Cellule non reconnue ; revue manuelle nécessaire.")
    return ("-" if negative else "") + cell.replace(" ", "")


def compare_sample(manifest: dict[str, Any], text: str, data: Any) -> dict[str, Any]:
    """Compare declared rows and periods, without asserting financial verification."""
    if manifest.get("path") != _PATH or manifest.get("kind") != "texte_extrait_par_un_tiers_pas_pdf_original":
        raise RegistryError("Ce contrôle n'accepte que le texte SICABLE IFRS 2025 identifié.")
    validate_dataset(data)
    issuer = next((x for x in data["issuers"] if x["id"] == "sicable-ci"), None)
    if issuer is None:
        raise RegistryError("Émetteur SICABLE absent du jeu.")
    series = next((x for x in issuer["series"] if x["id"] == "sicable-ifrs-2025-annuel"), None)
    if (issuer["sector"] != "non_financiere" or series is None or series["source_url"] != _SOURCE
            or series["basis"] != "IFRS" or series["unit"] != "milliers FCFA"):
        raise RegistryError("La série déclarée ne correspond pas au contrôle attendu.")
    if [(p["start"], p["end"]) for p in series["periods"]] != [
            ("2024-01-01", "2024-12-31"), ("2025-01-01", "2025-12-31")]:
        raise RegistryError("Périodes de la série différentes du contrôle attendu.")
    lines = text.splitlines()
    starts = [i for i, line in enumerate(lines) if line.strip() == "2 COMPTE DE RÉSULTATS"]
    ends = [i for i, line in enumerate(lines) if line.strip() == "3 TABLEAU DES FLUX DE TRESORERIE"]
    if len(starts) != 1 or len(ends) != 1 or ends[0] <= starts[0]:
        raise RegistryError("Section de résultat absente ou ambiguë ; revue manuelle nécessaire.")
    section = lines[starts[0] + 1:ends[0]]
    headers = [_cells(line) for line in section if line.strip().startswith("Compte de Résultat (en Milliers FCFA)")]
    if len(headers) != 1 or headers[0][0] != "Compte de Résultat (en Milliers FCFA)":
        raise RegistryError("En-tête d'années absent ou ambigu.")
    years = []
    for value in headers[0][1:]:
        match = re.fullmatch(r"Exercice (20[0-9]{2})", value)
        if not match:
            raise RegistryError("En-tête d'années non reconnu.")
        years.append(int(match.group(1)))
    if len(years) != len(set(years)) or 2024 not in years or 2025 not in years:
        raise RegistryError("Colonnes 2024/2025 absentes ou ambiguës.")
    checks = []
    for metric, label in _LABELS.items():
        rows = [_cells(line) for line in section if line.strip().startswith(label + "  ")]
        if len(rows) != 1 or rows[0][0] != label or len(rows[0]) != len(years) + 1:
            raise RegistryError("Ligne de résultat absente, dupliquée ou ambiguë.")
        values = [_integer(cell) for cell in rows[0][1:]]
        for period in series["periods"]:
            year = int(period["end"][:4])
            declared = period["values"].get(metric)
            if declared is None or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)", declared):
                raise RegistryError("Valeur du jeu absente ou non entière.")
            extracted = values[years.index(year)]
            checks.append({"metric": metric, "year": year, "declared": declared,
                           "third_party_text_value": extracted, "matches": declared == extracted})
    return {"schema_version": 1, "method": "comparaison_texte_tiers_sicable_v1",
            "artifact": {"repository": manifest["repository"], "commit": manifest["commit"],
                         "path": manifest["path"], "text_sha256": manifest["text_sha256"]},
            "series_id": series["id"], "unit": series["unit"], "checks": checks,
            "qualification": "non_evaluee",
            "limitations": ["Même document sous-jacent : ce n'est pas une confirmation indépendante.",
                            "Structure textuelle et colonnes supposées, non vérifiées visuellement sur le PDF.",
                            "Aucune authentification du PDF, validation financière ou conseil d'investissement."]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Comparer deux lignes SICABLE à un texte tiers archivé ; pas une validation.")
    parser.add_argument("--storage", type=Path, default=Path(".sigma-data/third-party-text"))
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--data", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifest, text = read_archived_text(args.storage, args.manifest)
        data = json.loads(args.data.read_text(encoding="utf-8"))
        result = compare_sample(manifest, text, data)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if all(check["matches"] for check in result["checks"]) else 2
    except (RegistryError, SampleError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
