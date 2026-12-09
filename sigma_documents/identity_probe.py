"""Narrow, warning-only identity probe for the documented BIIC/BIDC collision.

A mismatch is a review queue, not an automatic identity decision. No PDF or
network access; never creates or modifies issuer/document links.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote, urlsplit

from .store import RegistryError

_MAX_BYTES = 5_000_000
_MAX_ROWS = 100_000


def _tokens(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return set(re.findall(r"[a-z0-9]+", normalized))


def inspect_row(ticker: str, title: str, url: str) -> dict:
    """Flag BIDC/EBID filename or title attached to BICB.bj, never approve it."""
    if any(not isinstance(x, str) for x in (ticker, title, url)):
        raise RegistryError("Métadonnées documentaires invalides.")
    try:
        parsed = urlsplit(url)
        filename = unquote(parsed.path.rsplit("/", 1)[-1])
    except ValueError as exc:
        raise RegistryError("URL documentaire invalide.") from exc
    evidence = []
    if ticker == "BICB.bj":
        for field, value in (("titre", title), ("nom_fichier_url", filename)):
            matches = sorted(_tokens(value) & {"bidc", "ebid"})
            if matches:
                evidence.append({"field": field, "tokens": matches})
    return {"ticker": ticker, "title": title, "url": url,
            "status": "conflit_potentiel_a_revoir" if evidence else "identite_non_evaluee",
            "evidence": evidence}


def audit_catalogue(path: Path) -> dict:
    if path.is_symlink() or not path.is_file() or path.stat().st_size > _MAX_BYTES:
        raise RegistryError("Catalogue absent, non régulier ou trop volumineux.")
    raw = path.read_bytes()
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        headers = reader.fieldnames
        if not headers or len(headers) != len(set(headers)) or not {"ticker", "titre", "url"}.issubset(headers):
            raise RegistryError("Colonnes de catalogue manquantes ou dupliquées.")
        flagged = []
        count = 0
        for row in reader:
            count += 1
            if count > _MAX_ROWS or None in row or any(v is None for v in row.values()):
                raise RegistryError("Catalogue mal formé ou trop volumineux.")
            finding = inspect_row(row["ticker"], row["titre"], row["url"])
            if finding["evidence"]:
                flagged.append({"csv_row": count + 1, **finding})
    except (UnicodeError, csv.Error) as exc:
        raise RegistryError("Catalogue invalide.") from exc
    return {"schema_version": 1, "method": "biic_bidc_warning_only_v1", "input_sha256": hashlib.sha256(raw).hexdigest(),
            "rows_examined": count, "flagged_count": len(flagged), "flagged": flagged,
            "limitations": ["Règle expérimentale limitée à BICB.bj et aux jetons BIDC ou EBID dans le titre ou le nom du fichier URL.",
                            "Absence d'alerte ne valide ni l'identité ni le document ; un faux positif est possible.",
                            "La règle ne consulte ni contenu PDF, ni pages web et ne modifie aucun lien."]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Repérer un conflit d'identité documenté BIIC/BIDC dans un catalogue.")
    parser.add_argument("--catalogue", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        print(json.dumps(audit_catalogue(args.catalogue), ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
