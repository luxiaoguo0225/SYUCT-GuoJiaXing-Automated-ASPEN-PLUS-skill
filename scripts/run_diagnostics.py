"""Independent numerical checks over one or more Aspen run evidence records."""

import argparse
import json
import math
from pathlib import Path
import re


def read_json(path):
    def unique_fields(pairs):
        fields = {}
        for name, value in pairs:
            if name in fields:
                raise ValueError(f'{path}: duplicate JSON key: {name}')
            fields[name] = value
        return fields

    data = json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=unique_fields)
    if not isinstance(data, dict):
        raise ValueError(f'{path}: expected a JSON object')
    return data


def combined_status(statuses):
    values = set(statuses)
    if 'FAIL' in values:
        return 'FAIL'
    return 'PASS' if values == {'PASS'} else 'UNVERIFIED'


def number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f'Finite numeric value required, got {value!r}')
    return value


def reading_for(record, name):
    reading = record['signals'].get(name)
    if not isinstance(reading, dict) or reading.get('status') != 'READ':
        raise ValueError(f'Current signal unavailable: {name}')
    if not isinstance(reading.get('path'), str) or not reading['path'].strip():
        raise ValueError(f'Missing native source for {name}')
    return reading


def signal(record, name, expected_unit=None):
    reading = reading_for(record, name)
    unit = reading['unit']
    if not isinstance(unit, str) or (expected_unit is not None and unit != expected_unit):
        raise ValueError(f'Unit mismatch for {name}: {unit!r}, expected {expected_unit!r}')
    return number(reading['value']), unit


def limit(tolerance, scale):
    absolute = number(tolerance['absolute'])
    relative = number(tolerance['relative'])
    if min(absolute, relative) < 0:
        raise ValueError('Compare with nonnegative tolerances')
    return number(absolute + relative * abs(scale))


def residual(actual, target, unit, tolerance):
    delta = number(actual - target)
    allowed = limit(tolerance, max(abs(actual), abs(target)))
    return {'status': 'PASS' if abs(delta) <= allowed else 'FAIL',
            'actual': actual, 'reference': target, 'signed_residual': delta,
            'limit': allowed, 'unit': unit}


def distinct_sources(record, names):
    seen = {}
    for name in names:
        path = (record['signals'].get(name) or {}).get('path') or name
        if path in seen:
            raise ValueError(f'{seen[path]} and {name} reuse the same source: {path}')
        seen[path] = name


def balance_terms(record, plan):
    terms = plan['terms']
    if not isinstance(terms, dict) or len(terms) < 2 or not isinstance(plan['boundary'], str) or not plan['boundary'].strip():
        raise ValueError('Declare the boundary and its signed terms')
    distinct_sources(record, terms)
    if any(number(weight) == 0 for weight in terms.values()):
        raise ValueError('Zero weight excludes a declared boundary term')
    return terms


def balance(record, plan):
    unit = plan['unit']
    terms = balance_terms(record, plan)
    contributions = {name: number(signal(record, name, unit)[0] * weight)
                     for name, weight in terms.items()}
    incoming = math.fsum(value for value in contributions.values() if value > 0)
    outgoing = -math.fsum(value for value in contributions.values() if value < 0)
    return {**residual(incoming, outgoing, unit, plan['tolerance']),
            'boundary': plan['boundary'], 'contributions': contributions}


def tower_spec(record, plan):
    distinct_sources(record, [plan['actual'], plan['target']])
    actual, unit = signal(record, plan['actual'], plan['unit'])
    target = signal(record, plan['target'], unit)[0]
    vary, vary_unit = signal(record, plan['vary'], plan['vary_unit'])
    lower = signal(record, plan['lower'], vary_unit)[0]
    upper = signal(record, plan['upper'], vary_unit)[0]
    if lower > upper:
        raise ValueError('Inverted Vary bounds')
    margin = limit(plan['bound_tolerance'], max(abs(vary), abs(lower), abs(upper)))
    if vary < lower - margin or vary > upper + margin:
        position = 'OUTSIDE'
    elif abs(vary - lower) <= margin and abs(vary - upper) <= margin:
        position = 'BOTH_BOUNDS'
    elif abs(vary - lower) <= margin:
        position = 'AT_LOWER'
    elif abs(vary - upper) <= margin:
        position = 'AT_UPPER'
    else:
        position = 'INTERIOR'
    result = residual(actual, target, unit, plan['tolerance'])
    result['target_status'] = result['status']
    if position == 'OUTSIDE' or lower == upper:
        result['status'] = 'FAIL'
        result['reason'] = 'Vary has no operating range' if lower == upper else 'Vary outside bounds'
    activity = plan.get('activity', {})
    flags = []
    for name, expected in activity.items():
        try:
            value = reading_for(record, name)['value']
        except (ValueError, KeyError):
            flags.append('UNVERIFIED')
        else:
            flags.append('PASS' if value == expected else 'FAIL')
    result['activity_status'] = combined_status(flags)
    if result['activity_status'] == 'FAIL':
        result['status'] = 'FAIL'
    elif result['status'] == 'PASS' and result['activity_status'] == 'UNVERIFIED':
        result['status'] = 'UNVERIFIED'
    return {**result, 'vary': {'signal': plan['vary'], 'value': vary, 'unit': vary_unit,
                               'lower': lower, 'upper': upper, 'position': position}}


def recycle(record, plan):
    rows = []
    for item in plan['tears']:
        try:
            distinct_sources(record, [item['returned'], item['guess']])
            returned, unit = signal(record, item['returned'], item['unit'])
            guess = signal(record, item['guess'], unit)[0]
            row = residual(returned, guess, unit, item['tolerance'])
            row['residual_over_limit'] = abs(row['signed_residual']) / row['limit'] if row['limit'] else None
        except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
            row = {'status': 'UNVERIFIED', 'reason': str(exc)}
        rows.append({'name': item['name'], 'returned_signal': item['returned'],
                     'guess_signal': item['guess'], **row})
    if not rows:
        raise ValueError('Declare the computed and guessed sides of each tear')
    order = {'FAIL': 2, 'UNVERIFIED': 1, 'PASS': 0}
    rows.sort(key=lambda row: (order[row['status']], row.get('residual_over_limit') or 0), reverse=True)
    return {'status': rows[0]['status'],
            'loop': plan['loop'], 'tears': rows}


FORTRAN = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:(?:[EeDd])?[+-]\d+|[EeDd]\d+)?'
TEAR_VALUES = re.compile(rf'^(.*?)\s+({FORTRAN})\s+({FORTRAN})\s+({FORTRAN})\s*$')


def native_number(value):
    value = value.replace('D', 'E').replace('d', 'e')
    if 'e' not in value.lower():
        value = re.sub(r'(?<=[\d.])([+-]\d+)$', r'E\1', value)
    return number(float(value))


def native_tears(text):
    """Read Aspen V14 FINAL VALUES; preserve its ERR/TOL and displayed precision."""
    loops = {}
    loop = None
    in_values = False
    for line in text.splitlines():
        tag = re.match(r'^\s*CONVERGENCE BLOCK:\s*(\S+)(?:\s+\((CONTINUED)\))?', line)
        if tag:
            if tag[1] != loop or not tag[2]:
                in_values = False
            loop = tag[1]
        if '*** FINAL VALUES ***' in line and loop:
            loops.setdefault(loop, {'rows': [], 'unparsed_rows': []})
            in_values = True
            continue
        if '*** ITERATION HISTORY ***' in line:
            in_values = False
        if not in_values or not re.match(r'^\s*\d+\s+', line):
            continue
        match = TEAR_VALUES.match(line)
        parts = re.split(r'\s{2,}', match[1].strip()) if match else []
        if len(parts) not in (5, 6):
            loops[loop]['unparsed_rows'].append(line.strip())
            continue
        try:
            value, previous, error = map(native_number, match.groups()[1:])
        except ValueError:
            loops[loop]['unparsed_rows'].append(line.strip())
            continue
        loops[loop]['rows'].append({'variable_id': parts[0], 'variable': parts[1], 'stream': parts[2],
                                    'substream': parts[3], 'component': parts[4] if len(parts) == 6 else None,
                                    'unit': parts[-1], 'value': value, 'previous_value': previous,
                                    'displayed_change': value - previous, 'native_err_over_tol': error})
    for data in loops.values():
        data['rows'].sort(key=lambda row: abs(row['native_err_over_tol']), reverse=True)
        data['status'] = 'PARSED' if data['rows'] and not data['unparsed_rows'] else 'UNVERIFIED'
    return loops


def rate_constant(terms, temperature):
    energy = number(terms['E_J_per_mol'])
    prefactor = number(terms['A'])
    if prefactor < 0:
        raise ValueError('Use nonnegative directional rate prefactors')
    if 'Tref_K' in terms:
        reference = number(terms['Tref_K'])
        if reference <= 0:
            raise ValueError('Reference temperature must be positive')
        inverse_delta = (reference - temperature) / (temperature * reference)
    else:
        inverse_delta = 1 / temperature
    return prefactor * math.exp(-energy * inverse_delta / 8.31446261815324)


def directional_rate(record, terms, temperature):
    activities = []
    for factor in terms.get('factors', []):
        value = signal(record, factor['signal'], factor['unit'])[0]
        if value < 0:
            raise ValueError(f'Negative rate-law factor: {factor["signal"]}')
        activities.append(value ** number(factor['order']))
    return number(rate_constant(terms, temperature) * math.prod(activities))


def kinetics(record, plan):
    temperature = signal(record, plan['temperature'], plan['temperature_unit'])[0]
    offsets = {'K': 0, 'C': 273.15, 'degC': 273.15}
    kelvin = temperature + offsets[plan['temperature_unit']]
    if kelvin <= 0 or not isinstance(plan['basis'], str) or not plan['basis'].strip():
        raise ValueError('Specify positive absolute temperature and rate basis')
    forward = directional_rate(record, plan['forward'], kelvin)
    reverse = directional_rate(record, plan['reverse'], kelvin) if 'reverse' in plan else 0.0
    unit = plan['rate_unit']
    actual = signal(record, plan['native_rate'], unit)[0]
    return {**residual(actual, forward - reverse, unit, plan['tolerance']),
            'T_K': kelvin, 'basis': plan['basis'], 'forward': forward, 'reverse': reverse,
            'independent_net': forward - reverse}


DIAGNOSTICS = {'balances': balance, 'tower_specs': tower_spec, 'recycles': recycle, 'kinetics': kinetics}


def diagnostic_items(plan):
    seen = set()
    for category, check in DIAGNOSTICS.items():
        if not isinstance(plan.get(category, {}), dict):
            raise ValueError(f'{category} must be an object keyed by diagnostic identifier')
        for name, config in plan.get(category, {}).items():
            if not name.strip() or not isinstance(config, dict):
                raise ValueError(f'Invalid {category} entry: {name!r}')
            if name in seen:
                raise ValueError(f'Duplicate diagnostic identifier: {name}')
            seen.add(name)
            yield category, name, check, config


def validate_plan(plan, paths):
    unknown = plan.keys() - DIAGNOSTICS.keys() - {'components', 'radfrac', 'radfrac_specs', 'signals', 'metadata'}
    if unknown:
        raise ValueError(f'Unknown capture plan fields: {sorted(unknown)}')
    catalog = {'signals': {name: {'path': path} for name, path in paths.items()}}
    for category, name, check, config in diagnostic_items(plan):
        try:
            if check is not recycle:
                limit(config['tolerance'], 0)
            if check is balance:
                names = list(balance_terms(catalog, config))
            elif check is tower_spec:
                names = [config[key] for key in ('actual', 'target', 'vary', 'lower', 'upper')]
                distinct_sources(catalog, names[:2])
                names.extend(config.get('activity', {}))
                limit(config['bound_tolerance'], 0)
            elif check is recycle:
                names = []
                for tear in config['tears']:
                    pair = [tear['returned'], tear['guess']]
                    distinct_sources(catalog, pair)
                    names.extend(pair)
                    limit(tear['tolerance'], 0)
            else:
                names = [config['temperature'], config['native_rate']]
                for direction in ('forward', 'reverse'):
                    names.extend(factor['signal'] for factor in config.get(direction, {}).get('factors', []))
            missing = sorted(set(names) - paths.keys())
            if not names or missing:
                raise ValueError(f'Empty or unknown signal selection: {missing}')
        except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError) as exc:
            raise ValueError(f'{category}.{name}: {exc}') from exc


def checks(record, plan):
    result = {}
    for category, name, check, config in diagnostic_items(plan):
        try:
            result[name] = {'category': category, **check(record, config)}
        except (KeyError, TypeError, ValueError, AttributeError, ArithmeticError) as exc:
            result[name] = {'category': category, 'status': 'UNVERIFIED', 'reason': str(exc)}
    by_manipulator = {}
    for name, config in plan.get('tower_specs', {}).items():
        if result[name].get('activity_status') == 'PASS':
            alias = config['vary']
            path = record['signals'][alias].get('path') or alias
            by_manipulator.setdefault(path, []).append(name)
    for names in by_manipulator.values():
        if len(names) > 1:
            for name in names:
                result[name]['shared_vary_with'] = [other for other in names if other != name]
                result[name]['status'] = 'FAIL'
    return result


def paired_signal(reference, current, name):
    before, unit = signal(reference, name)
    after = signal(current, name, unit)[0]
    paths = [run['signals'][name].get('path') for run in (reference, current)]
    if paths[0] != paths[1]:
        raise ValueError(f'Changed source for {name}: {paths!r}')
    return before, after, unit


def run_evidence(run):
    gate = run.get('property_gate') or {}
    if gate.get('process_run_allowed') is False or gate.get('live_model_checked') is False:
        admission = 'FAIL'
    elif gate.get('property_input_sha256') and gate['property_input_sha256'] != run['input_sha256']:
        admission = 'FAIL'
    elif (gate.get('process_run_allowed') is True and gate.get('live_model_checked') is True
          and gate.get('property_input_sha256') == run['input_sha256']
          and re.fullmatch('[0-9a-fA-F]{64}', run['input_sha256'])):
        admission = 'PASS'
    else:
        admission = 'UNVERIFIED'
    history = combined_status([(run.get('history') or {}).get('status')])
    return {'history': history, 'live_admission': admission}


def recheck(run, plan):
    if run['outcome'] != 'RUN_RETURNED' or not run['run_id']:
        raise ValueError('Use a recorded run with returned results')
    if plan.keys() - DIAGNOSTICS.keys():
        raise ValueError('Recheck accepts diagnostic sections only; cannot redefine captured signals')
    results = checks(run, plan)
    if not results:
        raise ValueError('Declare at least one diagnostic check')
    numerical = combined_status(row['status'] for row in results.values())
    evidence = run_evidence(run)
    return {'status': combined_status([numerical, *evidence.values()]), 'numerical_status': numerical,
            'evidence': evidence, 'run_id': run['run_id'], 'input_sha256': run['input_sha256'],
            'mode': 'recheck', 'checks': results}


def compare_runs(reference, current, signals):
    if (not reference['input_sha256'] or reference['input_sha256'] != current['input_sha256']
            or not all(isinstance(run['run_id'], str) and run['run_id'].strip() for run in (reference, current))
            or reference['run_id'] == current['run_id']):
        raise ValueError('Cold comparison needs two distinct runs with the same input bytes')
    if not all(run['outcome'] == 'RUN_RETURNED' for run in (reference, current)) or current['cold_reinit'] is not True:
        raise ValueError('Use two recorded runs, with a reinitialized cold run as the second input')
    if not signals:
        raise ValueError('Declare which signals and tolerances to compare')
    comparisons = {}
    for name, tolerance in signals.items():
        try:
            before, after, unit = paired_signal(reference, current, name)
            comparisons[name] = {**residual(after, before, unit, tolerance), 'path': current['signals'][name]['path']}
        except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
            comparisons[name] = {'status': 'UNVERIFIED', 'reason': str(exc)}
    numerical = combined_status(row['status'] for row in comparisons.values())
    evidence = {'reference': run_evidence(reference), 'current': run_evidence(current)}
    status = combined_status([numerical, *evidence['reference'].values(), *evidence['current'].values()])
    return {'status': status, 'numerical_status': numerical, 'evidence': evidence,
            'reference_run_id': reference['run_id'], 'current_run_id': current['run_id'],
            'input_sha256': current['input_sha256'], 'signals': comparisons}


def tower_response(base, variant, plan):
    """Finite-difference technical evidence from two independently captured runs."""
    if not base['run_id'] or not variant['run_id'] or base['run_id'] == variant['run_id']:
        raise ValueError('Use two distinct operating points')
    if not isinstance(plan['targets'], list) or not plan['targets']:
        raise ValueError('Declare at least one response target')
    if any(paired_signal(base, variant, plan['block_status'])[:2]):
        raise ValueError('The perturbed tower must have a normal block status')
    for run in (base, variant):
        history = run.get('history', {})
        trace_evidence = (history.get('status') == 'UNVERIFIED' and history.get('trace_only') is True
                          and run.get('aspen_report', {}).get('status') == 'CAPTURED_FOR_REVIEW')
        if run['outcome'] != 'RUN_RETURNED' or (history.get('status') != 'PASS' and not trace_evidence):
            raise ValueError('A perturbation point has missing or failed history evidence')
    if not plan['held']:
        raise ValueError('Declare the unchanged boundary and other fixed manipulators')
    for name, tolerance in plan['held'].items():
        nominal, moved, unit = paired_signal(base, variant, name)
        if residual(moved, nominal, unit, tolerance)['status'] != 'PASS':
            raise ValueError(f'Uncontrolled input changed: {name}')
    driver = plan['driver']
    before, after, driver_unit = paired_signal(base, variant, driver)
    distinct_sources(base, [driver, *plan['held'], *plan['targets']])
    low, high = map(number, plan['bounds'])
    if not low <= min(before, after) < max(before, after) <= high:
        raise ValueError('Perturbation is zero or outside the declared bounds')
    responses = {}
    for name in plan['targets']:
        nominal, moved, unit = paired_signal(base, variant, name)
        responses[name] = {'delta': moved - nominal, 'unit': unit,
                           'slope': (moved - nominal) / (after - before)}
    evidence = {'base': run_evidence(base), 'variant': run_evidence(variant)}
    return {'status': combined_status([*evidence['base'].values(), *evidence['variant'].values()]),
            'evidence': evidence,
            'base_run_id': base['run_id'], 'variant_run_id': variant['run_id'],
            'driver': driver, 'driver_delta': after - before, 'driver_unit': driver_unit,
            'targets': responses, 'history_status': [run['history']['status'] for run in (base, variant)]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('current', type=Path, nargs='?')
    parser.add_argument('--plan', type=Path, required=True)
    parser.add_argument('--mode', choices=('cold', 'tower-response', 'recheck'), required=True)
    args = parser.parse_args()
    if (args.mode == 'recheck') != (args.current is None):
        parser.error('recheck needs one run; cold and tower-response need two runs')
    try:
        left, plan = read_json(args.baseline), read_json(args.plan)
        if args.mode == 'recheck':
            result = recheck(left, plan)
        else:
            method = compare_runs if args.mode == 'cold' else tower_response
            result = method(left, read_json(args.current), plan)
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
        return 0 if result['status'] == 'PASS' else 1
    except (OSError, KeyError, TypeError, ValueError, ArithmeticError, AttributeError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    raise SystemExit(main())
