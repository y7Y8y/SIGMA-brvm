"""Warning-only BIIC/BIDC content probe on a registered PDF page.

Identity mentions may appear in benchmarks or notes; they never decide identity.
No OCR, network, links, observations or registry changes are performed.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any

from .identity_probe import _tokens
from .pdf_layout import extract_pdf_layout
from .store import DocumentStore, RegistryError

_MAX_WORDS = 50_000
_MAX_CHARACTERS = 2_000_000


def inspect_content(ticker: str, words: list[dict[str, Any]]) -> dict[str, Any]:
    """Report conflicting name tokens in one extracted page, with no decision."""
    if (not isinstance(ticker, str) or not ticker.strip() or not isinstance(words, list)
            or len(words) > _MAX_WORDS):
        raise RegistryError('Ticker ou mots extraits invalides.')
    parts = []
    size = 0
    for item in words:
        if not isinstance(item, dict) or not isinstance(item.get('text'), str):
            raise RegistryError('Mot extrait invalide.')
        part = item['text']
        size += len(part) + 1
        if size > _MAX_CHARACTERS:
            raise RegistryError('Texte extrait trop volumineux.')
        parts.append(part)
    matches = sorted(_tokens(' '.join(parts)) & {'bidc', 'ebid'}) if ticker == 'BICB.bj' else []
    status = ('texte_absent_a_examiner' if not parts or not any(p.strip() for p in parts)
              else 'conflit_potentiel_a_revoir' if matches else 'identite_non_evaluee')
    return {'ticker': ticker, 'status': status, 'conflicting_tokens': matches, 'word_count': len(words)}


def inspect_registered_page(store: DocumentStore, ticker: str, source: str, document_id: str,
                            page: int, version: int | None = None) -> dict[str, Any]:
    layout = extract_pdf_layout(store, source, document_id, version=version, pages=[page])
    page_info = layout['pages'][0]
    finding = inspect_content(ticker, page_info['words'])
    return {'schema_version': 1, 'method': 'biic_bidc_contenu_page_warning_only_v1',
            'document': layout['document'], 'original_sha256': layout['original_sha256'],
            'page': page, 'engine_version': layout['engine_version'],
            'pdf_repaired_by_engine': layout['pdf_repaired_by_engine'], **finding,
            'qualification': 'non_evaluee', 'persisted': False,
            'limitations': ["Signaux limités aux jetons BIDC et EBID pour le ticker BICB.bj.",
                            "La mention peut décrire une autre banque dans un tableau comparatif ou une note.",
                            "Une page sans texte, une erreur d'extraction ou l'absence d'alerte ne valide pas l'identité.",
                            "Pas d'OCR, d'authentification du PDF ou de modification d'un lien ou d'une observation."]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Détecter des mentions BIIC/BIDC suspectes sur une page PDF enregistrée.')
    parser.add_argument('--storage', type=Path, default=Path('.sigma-data'))
    parser.add_argument('--ticker', required=True)
    parser.add_argument('--source', required=True)
    parser.add_argument('--document-id', required=True)
    parser.add_argument('--version', type=int)
    parser.add_argument('--page', type=int, required=True)
    args = parser.parse_args(argv)
    try:
        result = inspect_registered_page(DocumentStore(args.storage, read_only=True), args.ticker,
                                         args.source, args.document_id, args.page, args.version)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (RegistryError, OSError, sqlite3.Error) as exc:
        print(f'Erreur : {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
