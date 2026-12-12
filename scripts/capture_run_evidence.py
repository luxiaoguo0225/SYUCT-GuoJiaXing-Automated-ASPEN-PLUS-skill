"""Run a reviewed Aspen V14 work copy and capture same-run numerical evidence."""

import argparse
from datetime import datetime, timezone
import math
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4
import json

from check_delivery import digest
from history_check import decode_history, his_verdict
from run_diagnostics import checks, native_tears, read_json, validate_plan


STREAM_FIELDS = {
    'temperature': 'RES_TEMP', 'pressure': 'RES_PRES', 'mole_flow': 'RES_MOLEFLOW',
    'mass_flow': 'RES_MASSFLOW', 'vapor_fraction': 'RES_VFRAC',
    'enthalpy_flow_mixed': r'HMX_FLOW\MIXED',
}
RADFRAC_FIELDS = {
    'condenser_duty': 'COND_DUTY', 'reboiler_duty': 'REB_DUTY', 'reflux_ratio': 'MOLE_RR',
}
RADFRAC_SPEC = {'target': 'VALUE', 'active': 'SPEC_ACTIVE', 'type': 'SPEC_TYPE'}
RADFRAC_VARY = {'lower': 'LB', 'upper': 'UB', 'active': 'VARY_ACTIVE', 'type': 'VARTYPE'}


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def read_signal(aspen, path):
    try:
        value, unit = aspen.get(path)
        if value is None:
            raise ValueError('Aspen returned an empty value')
        if not isinstance(unit, str) or not isinstance(value, (float, int, bool, str)):
            raise ValueError('Expected a scalar and native unit string')
        if isinstance(value, float) and not math.isfinite(value):
            raise ValueError('Aspen returned a nonfinite value')
        return {'status': 'READ', 'value': value, 'unit': unit, 'path': path}
    except Exception as exc:
        return {'status': 'UNVERIFIED', 'path': path, 'reason': str(exc)}


def signal_paths(aspen, plan):
    for key in ('components', 'radfrac'):
        ids = plan.get(key, [])
        if not isinstance(ids, list) or not all(isinstance(item, str) and item.strip() for item in ids):
            raise ValueError(f'{key} must be a list of IDs')
    paths = {}
    for stream in aspen.list_streams():
        prefix = rf'\Data\Streams\{stream}\Output'
        for label, leaf in STREAM_FIELDS.items():
            paths[f'stream.{stream}.{label}'] = prefix + '\\' + leaf
        for component in plan.get('components', []):
            paths[f'stream.{stream}.mole_flow.{component}'] = rf'{prefix}\MOLEFLOW\MIXED\{component}'
    blocks = [block.Name for block in aspen.node(r'\Data\Blocks').Elements]
    unknown = set(plan.get('radfrac', [])).union(plan.get('radfrac_specs', {})) - set(blocks)
    if unknown:
        raise ValueError(f'Unknown block IDs in RadFrac plan: {sorted(unknown)}')
    for block in blocks:
        paths[f'block.{block}.status'] = rf'\Data\Blocks\{block}\Output\BLKSTAT'
    for block in plan.get('radfrac', []):
        for label, leaf in RADFRAC_FIELDS.items():
            paths[f'block.{block}.{label}'] = rf'\Data\Blocks\{block}\Output\{leaf}'
    for block, selections in plan.get('radfrac_specs', {}).items():
        if not isinstance(selections, dict) or selections.keys() - {'spec', 'vary'}:
            raise ValueError(f'Expected spec/vary row selections for {block}')
        for kind, fields in (('spec', RADFRAC_SPEC), ('vary', RADFRAC_VARY)):
            rows = selections.get(kind, [])
            if not isinstance(rows, list):
                raise ValueError(f'{block}.{kind} must be a list of row IDs')
            for row in rows:
                for label, leaf in fields.items():
                    paths[f'block.{block}.{kind}.{row}.{label}'] = rf'\Data\Blocks\{block}\Input\{leaf}\{row}'
                if kind == 'spec':
                    paths[f'block.{block}.spec.{row}.actual'] = rf'\Data\Blocks\{block}\Output\SPEC\{row}'
    for name, path in plan.get('signals', {}).items():
        if name in paths:
            raise ValueError(f'Custom signal shadows a standard signal: {name}')
        if not name.strip() or not isinstance(path, str) or not path.strip():
            raise ValueError(f'Invalid custom signal: {name!r}')
        paths[name] = path
    validate_plan(plan, paths)
    return paths


def capture_signals(aspen, plan, *, paths=None):
    if paths is None:
        paths = signal_paths(aspen, plan)
    return {name: read_signal(aspen, path) for name, path in paths.items()}


def history_files(root):
    return {path.relative_to(root): path.read_bytes()
            for path in sorted(root.rglob('*.his')) if path.is_file()}


def capture_history(workdir, before, output):
    logs = []
    for relative, content in history_files(workdir).items():
        previous = before.get(relative)
        if not content or content == previous:
            continue
        if previous and content.startswith(previous):
            current = content[len(previous):]
            origin = 'appended segment'
        else:
            current = content
            origin = 'created' if not previous else 'replaced'
        copy = output / f'run-{len(logs) + 1}.his'
        copy.write_bytes(current)
        verdict = his_verdict(current)
        logs.append({'path': str(copy), 'sha256': digest(copy), 'native_path': str(relative),
                     'origin': origin, **verdict})
    if any(log['status'] == 'FAIL' for log in logs):
        status = 'FAIL'
    elif len(logs) == 1 and logs[0]['status'] == 'PASS' and logs[0]['calculation_trace']:
        status = 'PASS'
    else:
        status = 'UNVERIFIED'
    trace_only = (len(logs) == 1 and logs[0]['calculation_trace'] and
                  not logs[0]['unclassified_message_lines'] and logs[0]['status'] == 'UNVERIFIED')
    return {'status': status, 'trace_only': trace_only, 'logs': logs}


def export_artifact(aspen, export_type, target):
    try:
        aspen.app.Export(export_type, str(target))
        return {'path': str(target), 'sha256': digest(target), 'status': 'CAPTURED_FOR_REVIEW'}
    except Exception as exc:
        return {'status': 'UNVERIFIED', 'reason': str(exc)}


def write_json(path, value):
    with path.open('x', encoding='utf-8') as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)


def capture_run(source, request, output, plan, cold=False):
    from aspen_plus_bridge import AspenPlus

    source, request, output = (path.resolve() for path in (source, request, output))
    source_hash = digest(source)
    output.mkdir(parents=True)
    write_json(output / 'plan.json', plan)
    record = {'run_id': str(uuid4()), 'input_path': str(source), 'input_sha256': source_hash,
              'plan_sha256': digest(output / 'plan.json'), 'cold_reinit': cold,
              'started_utc': utc_now(), 'outcome': 'UNVERIFIED', 'signals': {}}
    previous_directory = Path.cwd()
    with TemporaryDirectory(prefix='aspen-run-evidence-', ignore_cleanup_errors=True) as temp:
        workdir = Path(temp)
        copy = workdir / source.name
        shutil.copyfile(source, copy)
        aspen = None
        try:
            if digest(copy) != source_hash:
                raise ValueError('Model changed during copy')
            os.chdir(workdir)
            aspen = AspenPlus()
            aspen.open(copy)
            paths = signal_paths(aspen, plan)
            if cold:
                aspen.app.Engine.Reinit(4)
            before = history_files(workdir)
            aspen.run(property_gate_request=request)
            record['outcome'] = 'RUN_RETURNED'
            record['signals'] = capture_signals(aspen, plan, paths=paths)
            record['checks'] = checks(record, plan)
            report_file = output / 'aspen.rep'
            record['aspen_report'] = export_artifact(aspen, 2, report_file)
            if record['aspen_report']['status'] == 'CAPTURED_FOR_REVIEW':
                report_text, _ = decode_history(report_file.read_bytes())
                record['native_tear_report'] = native_tears(report_text)
            record['control_panel'] = export_artifact(aspen, 6, output / 'control-panel.cpm')
        except Exception as exc:
            record['outcome'] = 'ERROR'
            record['reason'] = str(exc)
        finally:
            if aspen is not None:
                record['property_gate'] = getattr(aspen, 'last_property_gate', None)
                if getattr(aspen, 'last_run_dispatched', False):
                    try:
                        record['history'] = capture_history(workdir, before, output)
                    except OSError as exc:
                        record['history'] = {'status': 'UNVERIFIED', 'reason': str(exc)}
                aspen.close()
            os.chdir(previous_directory)
    record['finished_utc'] = utc_now()
    write_json(output / 'run.json', record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--open', required=True, type=Path)
    parser.add_argument('--property-gate-request', required=True, type=Path)
    parser.add_argument('--plan', type=Path)
    parser.add_argument('--output-dir', required=True, type=Path)
    parser.add_argument('--cold-reopen', action='store_true')
    args = parser.parse_args()
    try:
        plan = read_json(args.plan) if args.plan else {}
        record = capture_run(args.open, args.property_gate_request, args.output_dir, plan, args.cold_reopen)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(record['outcome'], args.output_dir / 'run.json')
    if 'reason' in record:
        print(record['reason'])
    return 0 if record['outcome'] == 'RUN_RETURNED' else 2


if __name__ == '__main__':
    raise SystemExit(main())
