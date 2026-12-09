"""Compare selected Sonatel text candidates with third-party normalized CSV rows.

Neither side is independently verified: the same underlying PDF is involved.
Never replace an observation or treat agreement as PDF validation.
"""
from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from .coverage_audit import _load
from .sonatel_manual_cells import _SOURCE
from .store import RegistryError

# Exact row labels preserve entity scope; avoid mapping generic 'net income' to
# the amount attributable to the parent or vice versa.
_TARGETS = {
    'chiffre_affaires': ('chiffre_affaires', "Chiffre d'affaires"),
    'resultat_net_consolide': ('resultat_net', "Résultat net de l'ensemble consolidé"),
    'total_actif': ('total_bilan', "Total de l'actif"),
    'capitaux_propres_mere': ('capitaux_propres', 'Capitaux propres attribuables aux propriétaires de la société mère'),
}


def _decimal(value: Any) -> Decimal:
    if not isinstance(value, str) or len(value) > 50 or not value:
        raise RegistryError('Valeur numérique absente ou invalide.')
    try:
        n = Decimal(value)
    except InvalidOperation as exc:
        raise RegistryError('Valeur numérique invalide.') from exc
    if not n.is_finite():
        raise RegistryError('Valeur numérique non finie.')
    return n


def compare(candidate: dict[str, Any], source_rows: list[dict[str, str]]) -> dict[str, Any]:
    if (not isinstance(candidate, dict) or candidate.get('method') != 'sonatel_selection_manuelle_texte_tiers_v1'
            or candidate.get('qualification') != 'non_evaluee' or candidate.get('source_pdf_url_declaree') != _SOURCE
            or not isinstance(candidate.get('values'), dict) or not isinstance(source_rows, list)):
        raise RegistryError('Données candidates incohérentes.')
    out = []
    for metric, (indicator, label) in _TARGETS.items():
        matches = [r for r in source_rows if isinstance(r, dict) and r.get('ticker') == 'SNTS.sn' and
                   r.get('exercice') == '2025' and r.get('periode') == 'A' and r.get('url') == _SOURCE and
                   r.get('indicateur') == indicator and r.get('libelle') == label]
        try:
            selected = candidate['values'][metric]
            if selected.get('statut') != 'candidat_non_verifie' or len(matches) != 1:
                raise RegistryError('Sélection manquante ou ligne source absente/dupliquée.')
            a = _decimal(selected['values']['2025'])
            b = _decimal(matches[0]['valeur'])
            out.append({'metric': metric, 'status': 'identique' if a == b else 'different',
                        'selected_candidate_millions': str(a), 'source_candidate_millions': str(b),
                        'source_minus_selected_millions': str(b - a),
                        'source_control_declared': matches[0].get('controle', ''),
                        'source_unit_declared': matches[0].get('unite_source', '')})
        except (RegistryError, KeyError, TypeError, AttributeError) as exc:
            out.append({'metric': metric, 'status': 'indisponible', 'reason': str(exc)})
    return {'schema_version': 1, 'method': 'sonatel_comparaison_candidats_v1', 'rows': out,
            'qualification': 'non_evaluee',
            'limitations': ['Le CSV annonce des valeurs converties en millions FCFA ; conversion non vérifiée ici.',
                            'Les deux extractions concernent le même document et ne sont pas des confirmations indépendantes.',
                            'Une différence nécessite une revue ; aucune correction ni validation automatique.']}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Comparer deux extractions candidates de Sonatel 2025.')
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--chiffres', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if args.candidate.is_symlink() or not args.candidate.is_file() or args.candidate.stat().st_size > 1_000_000:
            raise RegistryError('Fichier candidat invalide ou trop volumineux.')
        candidate = json.loads(args.candidate.read_text(encoding='utf8'))
        rows, digest = _load(args.chiffres, 'chiffres')
        result = compare(candidate, rows)
        result['chiffres_sha256'] = digest
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 2 if any(r['status'] == 'indisponible' for r in result['rows']) else 0
    except (RegistryError, OSError, UnicodeError, json.JSONDecodeError) as exc:
        print(f'Erreur : {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
