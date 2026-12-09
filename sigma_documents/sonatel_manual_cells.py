"""Check manually selected two-column cells against one archived third-party text.

The text layout splits digit groups with inconsistent spacing. A human supplies
both exact fragments in printed column order; this module never guesses the
boundary, validates the PDF, or imports financial data into the registry.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from .store import RegistryError
from .third_party_text import read_archived_text

_PATH = 'data/rapports_societes/textes/SNTS_sn/20260216_-_etats_financiers_2025_et_attestation_des_cac_-_sonatel_sn.txt'
_SOURCE = 'https://www.brvm.org/sites/default/files/20260216_-_etats_financiers_2025_et_attestation_des_cac_-_sonatel_sn.pdf'
# Page numbers belong to the third-party extraction, not visually checked PDFs.
_ROWS = {
    'chiffre_affaires': (20, "Chiffre d'affaires", 'flux'),
    'resultat_exploitation': (20, "Résultat d'exploitation", 'flux'),
    'resultat_net_consolide': (20, "Résultat net de l'ensemble consolidé", 'flux'),
    'resultat_net_part_mere': (20, 'Résultat net attribuable aux propriétaires de la maison mère', 'flux'),
    'resultat_net_minoritaire': (20, 'Résultat net attribuable aux participations ne donnant pas le contrôle', 'flux'),
    'stocks': (22, 'Stocks', 'solde'),
    'creances_clients': (22, 'Créances clients', 'solde'),
    'disponibilites': (22, 'Disponibilités et quasi-disponibilités', 'solde'),
    'total_actif': (22, "Total de l'actif", 'solde'),
    'capitaux_propres_mere': (23, 'Capitaux propres attribuables aux propriétaires de la société mère', 'solde'),
    'capitaux_propres_total': (23, 'Total capitaux propres', 'solde'),
    'passif_et_capitaux': (23, 'Total du passif et des capitaux propres', 'solde'),
    'flux_operationnel': (24, "Trésorerie générée par les activités d'exploitation (a)", 'flux'),
    'acquisitions_immobilisations': (24, "Acquisitions d'immobilisations corporelles et incorporelles", 'flux'),
    'flux_financement': (25, 'Trésorerie générée par les activités de financement (c)', 'flux'),
    'variation_nette_tresorerie': (25, 'Variation nette de trésorerie', 'flux'),
}
_HEADERS = {
    20: '(en millions FCFA)  2025  2024',
    22: '(en millions de FCFA)  31-déc  31-déc\n  2025  2024',
    23: '(en millions de FCFA)  31-déc  31-déc\n  2025  2024',
    24: '(en millions de FCFA)  2025  2024',
    25: '(en millions de FCFA)  2025  2024',
}


def _number(fragment: Any) -> int:
    if not isinstance(fragment, str) or len(fragment) > 60 or not fragment:
        raise RegistryError('Fragment numérique invalide.')
    stripped = fragment.strip()
    negative = stripped.startswith('(') and stripped.endswith(')')
    body = stripped[1:-1] if negative else stripped
    if not re.fullmatch(r'(?:\d+|\d{1,3}(?: +\d{3})+)', body) or len(body.replace(' ', '')) > 15:
        raise RegistryError('Fragment numérique ou regroupement invalide.')
    value = int(body.replace(' ', ''))
    return -value if negative else value


def _page(text: str, page: int) -> str:
    marker = f'=== page {page} ==='
    if text.count(marker) != 1:
        raise RegistryError('Page absente ou dupliquée dans le texte tiers.')
    return text.split(marker, 1)[1].split('\n=== page ', 1)[0]


def inspect_cells(manifest: dict[str, Any], text: str, selections: dict[str, Any]) -> dict[str, Any]:
    if manifest.get('path') != _PATH or manifest.get('kind') != 'texte_extrait_par_un_tiers_pas_pdf_original':
        raise RegistryError('Seul le texte tiers Sonatel 2025 identifié est pris en charge.')
    if not isinstance(selections, dict) or set(selections) - set(_ROWS):
        raise RegistryError('Sélections inconnues ou invalides.')
    values, errors = {}, {}
    for metric, (page, label, kind) in _ROWS.items():
        try:
            chosen = selections.get(metric)
            if not isinstance(chosen, dict) or set(chosen) != {'2025', '2024'}:
                raise RegistryError('Les deux fragments doivent être sélectionnés explicitement.')
            first, second = chosen['2025'], chosen['2024']
            a, b = _number(first), _number(second)
            content = _page(text, page)
            if content.count(_HEADERS[page]) != 1:
                raise RegistryError('En-tête période/unité absent ou ambigu.')
            # No guessed break: the supplied fragments must account for the full
            # numeric suffix of exactly one correctly labelled row on this page.
            lines = [line.strip() for line in content.splitlines() if line.strip().startswith(label + '  ')]
            if len(lines) != 1:
                raise RegistryError('Ligne absente ou dupliquée.')
            expected = re.escape(label) + r'\s+' + re.escape(first.strip()) + r'\s+' + re.escape(second.strip())
            if not re.fullmatch(expected, lines[0]):
                raise RegistryError('Les fragments ne reconstituent pas la ligne entière dans l’ordre indiqué.')
            values[metric] = {'page_texte_tiers': page, 'type': kind, 'values': {'2025': str(a), '2024': str(b)},
                              'selection_manuelle': True, 'statut': 'candidat_non_verifie'}
        except RegistryError as exc:
            errors[metric] = str(exc)
    return {'schema_version': 1, 'method': 'sonatel_selection_manuelle_texte_tiers_v1',
            'source_pdf_url_declaree': _SOURCE,
            'source_text': {k: manifest[k] for k in ('repository', 'commit', 'path', 'text_sha256')},
            'unit': 'millions FCFA selon en-têtes du texte tiers', 'scope': 'groupe consolidé selon document ; à confirmer',
            'basis': 'IFRS selon attestation du document ; à confirmer', 'periods': ['2025', '2024'],
            'values': values, 'row_errors': errors, 'qualification': 'non_evaluee',
            'limitations': ["Les limites de colonnes sont choisies manuellement : un alignement textuel ne valide pas la colonne PDF.",
                            "Le texte tiers n'est pas le PDF ; vérifier visuellement page, identité, signes, unité et périmètre.",
                            "Ne pas confondre résultat consolidé total et résultat attribuable aux propriétaires de la mère.",
                            "Aucun import dans le registre ni recommandation financière."]}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description='Contrôler les sélections de cellules sur le texte tiers Sonatel.')
    p.add_argument('--storage', type=Path, default=Path('.sigma-data/third-party-text'))
    p.add_argument('--manifest', required=True)
    p.add_argument('--selections', type=Path, required=True)
    args = p.parse_args(argv)
    try:
        if args.selections.is_symlink() or not args.selections.is_file() or args.selections.stat().st_size > 100_000:
            raise RegistryError('Fichier de sélections invalide ou trop volumineux.')
        selections = json.loads(args.selections.read_text(encoding='utf8'))
        manifest, text = read_archived_text(args.storage, args.manifest)
        result = inspect_cells(manifest, text, selections)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if result['row_errors'] else 0
    except (RegistryError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f'Erreur : {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
