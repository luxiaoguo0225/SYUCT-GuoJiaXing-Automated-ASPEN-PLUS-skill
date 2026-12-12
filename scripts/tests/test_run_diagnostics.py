import copy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aspen_plus_bridge import AspenPlus
from capture_run_evidence import capture_history, capture_run, signal_paths
from run_diagnostics import checks, compare_runs, native_tears, read_json, recheck, tower_response


EXACT = {'absolute': 0, 'relative': 0}


class RunDiagnostics(unittest.TestCase):
    def setUp(self):
        self.record = {'run_id': 'base', 'input_sha256': 'a' * 64, 'outcome': 'RUN_RETURNED',
                       'property_gate': {'live_model_checked': True, 'process_run_allowed': True,
                                         'property_input_sha256': 'a' * 64},
                       'history': {'status': 'PASS'}, 'cold_reinit': False, 'signals': {}}

    def signal(self, name, value, unit=''):
        self.record['signals'][name] = {'status': 'READ', 'value': value, 'unit': unit,
                                        'path': rf'\Data\Test\{name}'}

    def cold_run(self):
        return {**copy.deepcopy(self.record), 'run_id': 'cold', 'cold_reinit': True}

    def test_cold_separates_numbers_history_and_admission(self):
        self.signal('flow', 10, 'kg/hr')
        cold = self.cold_run()
        plan = {'flow': EXACT}
        self.assertEqual(compare_runs(self.record, cold, plan)['status'], 'PASS')
        cold['history'] = {'status': 'UNVERIFIED', 'trace_only': True}
        result = compare_runs(self.record, cold, plan)
        self.assertEqual((result['numerical_status'], result['status']), ('PASS', 'UNVERIFIED'))
        cold['history']['status'] = 'FAIL'
        self.assertEqual(compare_runs(self.record, cold, plan)['status'], 'FAIL')
        cold = self.cold_run()
        cold['property_gate']['property_input_sha256'] = 'b' * 64
        self.assertEqual(compare_runs(self.record, cold, plan)['status'], 'FAIL')
        del cold['property_gate']
        self.assertEqual(compare_runs(self.record, cold, plan)['status'], 'UNVERIFIED')
        cold['signals']['flow']['value'] = 11
        self.assertEqual(compare_runs(self.record, cold, plan)['status'], 'FAIL')

    def test_cold_requires_same_native_path_and_true_reinit(self):
        self.signal('flow', 10, 'kg/hr')
        cold = self.cold_run()
        for path in (None, '', r'\Data\Test\other'):
            with self.subTest(path=path):
                cold['signals']['flow']['path'] = path
                result = compare_runs(self.record, cold, {'flow': EXACT})
                self.assertEqual(result['status'], 'UNVERIFIED')
                self.assertIn('source', result['signals']['flow']['reason'])
        cold['cold_reinit'] = 'false'
        with self.assertRaisesRegex(ValueError, 'reinitialized'):
            compare_runs(self.record, cold, {'flow': EXACT})

    def test_preflight_prevents_bad_run_and_closes_only_owned_session(self):
        aspen = Mock(last_run_dispatched=False, last_property_gate=None)
        aspen.list_streams.return_value = ['FEED', 'OUT']
        aspen.node.return_value.Elements = []
        plan = {'balances': {'mass': {'terms': {'stream.FEED.mass_flow': 1, 'typo': -1},
                                     'boundary': 'plant', 'unit': 'kg/hr', 'tolerance': EXACT}}}
        original = Path.cwd()
        with TemporaryDirectory() as directory, patch('aspen_plus_bridge.AspenPlus', return_value=aspen):
            root = Path(directory)
            source = root / 'work.bkp'
            source.write_bytes(b'test input')
            record = capture_run(source, root / 'gate.json', root / 'out', plan, cold=True)
            self.assertEqual(record['outcome'], 'ERROR')
            self.assertIn('balances.mass', record['reason'])
            self.assertIn('typo', record['reason'])
            aspen.run.assert_not_called()
            aspen.app.Engine.Reinit.assert_not_called()
            aspen.close.assert_called_once()
            self.assertEqual(Path.cwd(), original)
            self.assertEqual(source.read_bytes(), b'test input')
        plan['balances']['mass']['terms'] = {'stream.FEED.mass_flow': 1, 'stream.OUT.mass_flow': -1}
        self.assertIn('stream.OUT.mass_flow', signal_paths(aspen, plan))
        aspen.get.assert_not_called()

    def test_reject_duplicate_json_fields_and_invalid_plan(self):
        with TemporaryDirectory() as directory:
            plan = Path(directory) / 'plan.json'
            plan.write_text('{"signals":{"rate":"path1","rate":"path2"}}', encoding='utf-8-sig')
            with self.assertRaisesRegex(ValueError, 'duplicate JSON key: rate'):
                read_json(plan)
        aspen = Mock()
        aspen.list_streams.return_value = []
        aspen.node.return_value.Elements = []
        for plan in ({'balance': {}}, {'radfrac': 'T1'},
                     {'balances': {'mass': {'tolerance': {**EXACT, 'relative': -1}}}}):
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                signal_paths(aspen, plan)

    def test_radfrac_preflight_checks_real_block_names_and_row_lists(self):
        aspen = Mock()
        aspen.list_streams.return_value = []
        aspen.node.return_value.Elements = [SimpleNamespace(Name='C1')]
        plan = {'radfrac': ['C1'], 'radfrac_specs': {'C1': {'spec': [12], 'vary': [1]}}}
        paths = signal_paths(aspen, plan)
        self.assertEqual(paths['block.C1.spec.12.target'], r'\Data\Blocks\C1\Input\VALUE\12')
        with self.assertRaisesRegex(ValueError, 'Unknown block IDs'):
            signal_paths(aspen, {**plan, 'radfrac': ['C2']})
        plan['radfrac_specs']['C1']['spec'] = '12'
        with self.assertRaisesRegex(ValueError, 'list of row IDs'):
            signal_paths(aspen, plan)

    def test_recheck_rejects_self_comparisons_and_signal_remapping(self):
        self.signal('feed', 10)
        self.signal('other', 10)
        self.record['signals']['other']['path'] = self.record['signals']['feed']['path']
        plan = {'balances': {'mass': {'terms': {'feed': 1, 'other': -1}, 'unit': '',
                                     'boundary': 'test', 'tolerance': EXACT}},
                'recycles': {'loop': {'loop': 'loop', 'tears': [{'name': 'flow', 'unit': '',
                              'returned': 'feed', 'guess': 'other', 'tolerance': EXACT}]}},
                'tower_specs': {'purity': {'actual': 'feed', 'target': 'other'}}}
        result = recheck(self.record, plan)
        self.assertEqual(result['status'], 'UNVERIFIED')
        for row in result['checks'].values():
            self.assertEqual(row['status'], 'UNVERIFIED')
            self.assertIn('same source', str(row))
        for invalid in ({}, {'signals': {'feed': 'new'}}):
            with self.assertRaises(ValueError):
                recheck(self.record, invalid)

    def test_cli_recheck_reports_status_without_mutating_record(self):
        self.signal('feed', 7)
        self.signal('out', 7)
        script = Path(__file__).resolve().parents[1] / 'run_diagnostics.py'
        with TemporaryDirectory() as directory:
            source = Path(directory) / 'run.json'
            plan = Path(directory) / 'checks.json'
            source.write_text(json.dumps(self.record), encoding='utf-8')
            before = source.read_bytes()
            for key, weight, status in [('out', -1, 'PASS'), ('out', -2, 'FAIL'), ('lost', -1, 'UNVERIFIED')]:
                config = {'terms': {'feed': 1, key: weight}, 'unit': '', 'boundary': 'test', 'tolerance': EXACT}
                plan.write_text(json.dumps({'balances': {'mass': config}}), encoding='utf-8')
                proc = subprocess.run([sys.executable, '-B', str(script), str(source), '--mode', 'recheck',
                                       '--plan', str(plan)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0 if status == 'PASS' else 1, proc.stderr)
                self.assertEqual(json.loads(proc.stdout)['status'], status)
                self.assertEqual(source.read_bytes(), before)

    def test_missing_flow_and_unit_mismatch_are_unverified(self):
        plan = {'balances': {'plant': {'boundary': 'plant', 'unit': 'kg/s', 'tolerance': EXACT,
                                       'terms': {'feed': 1, 'product': -1}}}}
        self.signal('feed', 5, 'kg/s')
        self.assertEqual(checks(self.record, plan)['plant']['status'], 'UNVERIFIED')
        self.signal('product', 5, 'kg/hr')
        self.assertEqual(checks(self.record, plan)['plant']['status'], 'UNVERIFIED')
        self.signal('product', 5, 'kg/s')
        self.assertEqual(checks(self.record, plan)['plant']['status'], 'PASS')

    def test_tower_readback_reports_bound_and_disabled_spec(self):
        for name, value in {'target': .99, 'actual': .99, 'lower': 1, 'upper': 4, 'rr': 4, 'active': 'NO'}.items():
            self.signal(name, value)
        spec = {'target': 'target', 'actual': 'actual', 'unit': '', 'vary': 'rr', 'lower': 'lower',
                'upper': 'upper', 'vary_unit': '', 'activity': {'active': 'YES'},
                'tolerance': EXACT, 'bound_tolerance': EXACT}
        result = checks(self.record, {'tower_specs': {'t1': spec}})['t1']
        self.assertEqual((result['status'], result['target_status'], result['vary']['position']),
                         ('FAIL', 'PASS', 'AT_UPPER'))
        spec['activity'] = {'missing': 'YES', 'active': 'YES'}
        result = checks(self.record, {'tower_specs': {'t1': spec}})['t1']
        self.assertEqual(result['activity_status'], 'FAIL')
        self.signal('active', 'YES')
        spec['activity'] = {'active': 'YES'}
        self.signal('lower', 4)
        result = checks(self.record, {'tower_specs': {'t1': spec}})['t1']
        self.assertEqual((result['status'], result['vary']['position']), ('FAIL', 'BOTH_BOUNDS'))

    def test_active_specs_sharing_native_manipulator_are_flagged(self):
        for name, value in {'target': .99, 'actual': .99, 'lower': 1, 'upper': 4,
                            'rr': 2, 'same_rr': 2, 'active': 'YES'}.items():
            self.signal(name, value)
        for name in ('rr', 'same_rr'):
            self.record['signals'][name]['path'] = r'\Data\Blocks\T1\Output\MOLE_RR'
        spec = {'target': 'target', 'actual': 'actual', 'unit': '', 'vary': 'rr', 'lower': 'lower',
                'upper': 'upper', 'vary_unit': '', 'activity': {'active': 'YES'},
                'tolerance': EXACT, 'bound_tolerance': EXACT}
        plans = {'tower_specs': {'purity': spec, 'recovery': {**spec, 'vary': 'same_rr'}}}
        result = checks(self.record, plans)
        self.assertEqual(result['purity']['shared_vary_with'], ['recovery'])
        self.assertEqual(result['recovery']['status'], 'FAIL')

    def test_recycle_ranks_signed_residual_and_preserves_missing_rows(self):
        self.signal('guess', 100, 'kmol/hr')
        self.signal('returned', 98, 'kmol/hr')
        def tear(name, returned):
            return {'name': name, 'guess': 'guess', 'returned': returned, 'unit': 'kmol/hr',
                    'tolerance': {'absolute': 1, 'relative': 0}}
        plan = {'recycles': {'audit': {'loop': 'R1', 'tears': [tear('missing', 'other'), tear('water', 'returned')]}}}
        result = checks(self.record, plan)['audit']
        self.assertEqual(result['tears'][0]['signed_residual'], -2)
        self.assertEqual(result['tears'][1]['status'], 'UNVERIFIED')

    def test_native_convergence_pages_and_compressed_exponents(self):
        report = """ CONVERGENCE BLOCK: RD
 *** FINAL VALUES ***
   1  MOLE-FLOW  RECYCLE  MIXED  WATER  KMOL/HR  5.0-02  4.0-02  0.5
 CONVERGENCE BLOCK: RD (CONTINUED)
   2  MASS ENTHALPY  RECYCLE  MIXED  J/KG  -4.5+05  -4.0+05  -2.0
 *** ITERATION HISTORY ***
   1  0.99  this row is unrelated
 """
        rows = native_tears(report)['RD']['rows']
        self.assertEqual(len(rows), 2)
        self.assertIsNone(rows[0]['component'])
        self.assertEqual(rows[0]['native_err_over_tol'], -2)
        self.assertEqual(rows[0]['displayed_change'], -50000)
        self.assertEqual(rows[1]['component'], 'WATER')

    def test_reversible_reference_temperature_kinetics(self):
        for name, value, unit in (('T', 300, 'K'), ('a', .5, ''), ('b', .25, ''), ('r', .25, 'kmol/hr')):
            self.signal(name, value, unit)
        plan = {'kinetics': {'point': {'temperature': 'T', 'temperature_unit': 'K',
            'basis': 'wet catalyst inventory per stage', 'native_rate': 'r', 'rate_unit': 'kmol/hr',
            'tolerance': EXACT,
            'forward': {'A': 2, 'E_J_per_mol': 10000, 'Tref_K': 300,
                        'factors': [{'signal': 'a', 'unit': '', 'order': 2}]},
            'reverse': {'A': 1, 'E_J_per_mol': 0,
                        'factors': [{'signal': 'b', 'unit': '', 'order': 1}]}}}}
        result = checks(self.record, plan)['point']
        self.assertEqual((result['status'], result['forward'], result['reverse']), ('PASS', .5, .25))

    def test_cold_and_response_reject_wrong_model_or_changed_boundary(self):
        for key, value in {'feed': 100, 'rr': 2, 'purity': .98, 'block': 0}.items():
            self.signal(key, value)
        new = copy.deepcopy(self.record)
        new.update(run_id='cold', cold_reinit=True)
        self.assertEqual(compare_runs(self.record, new, {'purity': EXACT})['signals']['purity']['status'], 'PASS')
        new['input_sha256'] = 'b' * 64
        new['property_gate']['property_input_sha256'] = new['input_sha256']
        with self.assertRaisesRegex(ValueError, 'same input bytes'):
            compare_runs(self.record, new, {'purity': EXACT})
        new['signals']['rr']['value'] = 3
        new['signals']['purity']['value'] = .99
        plan = {'driver': 'rr', 'bounds': [1, 4], 'block_status': 'block',
                'held': {'feed': EXACT}, 'targets': ['purity']}
        self.assertAlmostEqual(tower_response(self.record, new, plan)['targets']['purity']['slope'], .01)
        self.assertEqual(tower_response(self.record, new, plan)['status'], 'PASS')
        with self.assertRaisesRegex(ValueError, 'response target'):
            tower_response(self.record, new, {**plan, 'targets': []})
        new['signals']['purity']['path'] = 'other'
        with self.assertRaisesRegex(ValueError, 'Changed source'):
            tower_response(self.record, new, plan)
        new['signals']['purity']['path'] = self.record['signals']['purity']['path']
        new['history'] = {'status': 'UNVERIFIED', 'trace_only': True}
        new['aspen_report'] = {'status': 'CAPTURED_FOR_REVIEW'}
        self.assertEqual(tower_response(self.record, new, plan)['status'], 'UNVERIFIED')
        new['history']['status'] = 'FAIL'
        with self.assertRaisesRegex(ValueError, 'history'):
            tower_response(self.record, new, plan)
        new['history'] = {'status': 'PASS'}
        new['signals']['feed']['value'] = 95
        with self.assertRaisesRegex(ValueError, 'Uncontrolled input'):
            tower_response(self.record, new, plan)

    def test_new_history_with_execution_trace_stays_unverified_without_summary(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'result.his').write_bytes(b'SIMULATION CALCULATIONS BEGIN\n UOS BLOCK T1 MODEL: RADFRAC\n')
            output = root / 'output'
            output.mkdir()
            history = capture_history(root, {}, output)
            self.assertTrue(history['trace_only'])
            self.assertEqual(history['status'], 'UNVERIFIED')

    def test_stream_enumeration_retains_first_object(self):
        aspen = AspenPlus.__new__(AspenPlus)
        aspen.node = Mock(return_value=SimpleNamespace(Elements=[
            SimpleNamespace(Name='BOT'), SimpleNamespace(Name='DIST'), SimpleNamespace(Name='FEED')]))
        self.assertEqual(aspen.list_streams(), ['BOT', 'DIST', 'FEED'])


if __name__ == '__main__':
    unittest.main()
