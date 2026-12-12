"""Behavioral property admission tests; no Aspen or live UI calls."""
import copy
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import Mock
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from check_delivery import STAGE_CHECKS, contract_digest, digest
from check_process_gate import evaluate_gate
from capture_property_readback import expanded_readback
from aspen_plus_bridge import AspenPlus
import test_delivery_loop as fixtures


class ProcessGate(unittest.TestCase):
    def setUp(self):
        self.f=fixtures.DeliveryLoop()
        self.f.setUp()
        self.addCleanup(self.f.tearDown)
        f=self.f
        self.frozen=f.root/'property_snapshot.json'
        self.current=f.root/'current_readback.json'
        self.settings={'components':['A','B'],'methods':{'global':'NRTL'},
            'scope':{'T_C':[20,100],'P_kPa':[100,110],'phases':['V','L']},
            'parameters':[{'pair':['A','B'],'source_type':'database','source':'native IG bank','Aij':1,'Aji':2}],
            'source_inventory':{'binary_parameters_required':True,
                'user_parameter_count':0,'unresolved_source_count':0,
                'available':['native IG bank','other available bank'],
                'enabled':['native IG bank','other available bank']}}
        self.frozen.write_text(json.dumps(self.settings))
        self.current.write_text(json.dumps(self.settings,indent=2))
        f.contract['validation_stage']='properties'
        f.contract['required_checks']=[{'id':key,'kind':'review','description':'Synthetic property check','owner_modules':['M01']} for key in STAGE_CHECKS['properties']]
        f.candidate['results']={'purity':f.candidate['results']['purity']}
        for key in STAGE_CHECKS['properties']:
            f.candidate['results'][key]={'status':'PASS','method':'Synthetic fixture scope',
                'conclusion':'Fixture, not physical validation','evidence':[f.ev(self.frozen)]}
        f.candidate['contract_sha256']=contract_digest(f.contract)
        f.candidate['property_snapshot']={'path':str(self.frozen),'sha256':digest(self.frozen)}
        self.contract=f.root/'property-contract.json'
        self.candidate=f.root/'property-candidate.json'
        self.request_path=f.root/'gate-request.json'
        self.request={'property_contract':str(self.contract),'property_candidate':str(self.candidate),
                      'current_property_snapshot':str(self.current)}
        self.save()

    def save(self):
        self.contract.write_text(json.dumps(self.f.contract))
        self.candidate.write_text(json.dumps(self.f.candidate))
        self.request_path.write_text(json.dumps(self.request))

    def verdict(self):
        self.save()
        return evaluate_gate(self.request)

    def test_current_passed_property_stage_allows_process(self):
        self.assertEqual(self.verdict()['next_state'],'PROCESS_READY')

    def test_unexplained_zero_cannot_be_overridden_by_good_numeric_result(self):
        self.f.candidate['results']['PROP-ZEROS']['status']='UNVERIFIED'
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_inapplicable_nonzero_record_blocks_process(self):
        self.f.candidate['results']['PROP-APPLICABILITY']['status']='FAIL'
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_missing_stage_file_blocks_process(self):
        self.request['property_contract']=str(self.f.root/'absent.json')
        self.assertFalse(evaluate_gate(self.request)['process_run_allowed'])

    def test_numeric_final_deliver_cannot_replace_property_stage(self):
        self.f.contract['validation_stage']='final'
        self.f.candidate['contract_sha256']=contract_digest(self.f.contract)
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_changed_source_blocks_old_approval(self):
        self.settings['parameters'][0]['table']='NRTL-1'
        self.settings['scope']['binary_table_blocks']={'NRTL-1':['T1']}
        self.refresh_snapshots()
        changed=copy.deepcopy(self.settings)
        changed['parameters'][0]['source']='different bank'
        self.current.write_text(json.dumps(changed))
        result=self.verdict()
        self.assertFalse(result['process_run_allowed'])
        self.assertEqual(result['differences'][0]['path'],'parameters.NRTL-1[A -> B].source')
        self.assertEqual(result['differences'][0]['affected_blocks'],['T1'])

    def test_expanded_temperature_envelope_requires_recheck(self):
        changed=copy.deepcopy(self.settings)
        changed['scope']['T_C'][1]=200
        self.current.write_text(json.dumps(changed))
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_relabelled_frozen_snapshot_without_stage_evidence_does_not_pass(self):
        self.frozen.write_text(json.dumps({**self.settings,'methods':{'global':'OTHER'}}))
        self.f.candidate['property_snapshot']['sha256']=digest(self.frozen)
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_snapshot_not_bound_to_every_check_blocks_process(self):
        self.f.candidate['results']['PROP-PHYSICAL']['evidence']=[self.f.ev(self.f.data)]
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_same_snapshot_path_is_not_a_fresh_readback(self):
        self.request['current_property_snapshot']=str(self.frozen)
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_snapshot_with_no_scope_blocks_process(self):
        self.settings.pop('scope')
        for path in (self.frozen,self.current):path.write_text(json.dumps(self.settings))
        self.f.candidate['property_snapshot']['sha256']=digest(self.frozen)
        for key in STAGE_CHECKS['properties']:
            self.f.candidate['results'][key]['evidence']=[self.f.ev(self.frozen)]
        self.assertFalse(self.verdict()['process_run_allowed'])

    def refresh_snapshots(self):
        for path in (self.frozen,self.current):path.write_text(json.dumps(self.settings))
        self.f.candidate['property_snapshot']['sha256']=digest(self.frozen)
        for key in STAGE_CHECKS['properties']:
            self.f.candidate['results'][key]['evidence']=[self.f.ev(self.frozen)]

    def test_partial_source_enablement_blocks_process_even_if_reviews_say_pass(self):
        self.settings['source_inventory']['enabled'].pop()
        self.refresh_snapshots()
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_missing_source_inventory_blocks_process(self):
        self.settings.pop('source_inventory')
        self.refresh_snapshots()
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_pure_component_model_does_not_require_invented_binary_records(self):
        self.settings['components']=['A']
        self.settings['parameters']=[]
        self.settings['source_inventory']={'binary_parameters_required':False,'reason':'Single pure component',
            'user_parameter_count':0,'unresolved_source_count':0}
        self.refresh_snapshots()
        self.assertTrue(self.verdict()['process_run_allowed'])

    def test_user_source_is_forbidden_even_when_all_reviews_pass(self):
        self.settings['parameters'][0]['source']='USER'
        self.settings['allow_user']=True
        self.refresh_snapshots()
        result=self.verdict()
        self.assertFalse(result['process_run_allowed'])
        self.assertIn('USER',result['reason'])

    def test_manual_and_regressed_source_types_have_no_waiver(self):
        for kind in ['USER','manual','regression','literature']:
            with self.subTest(kind=kind):
                self.settings['parameters'][0]['source_type']=kind
                self.refresh_snapshots()
                self.assertFalse(self.verdict()['process_run_allowed'])

    def test_user_field_cannot_hide_inside_a_database_labelled_pair(self):
        self.settings['parameters'][0]['field_sources']={'AIJ':'native IG bank','AJI':' user '}
        self.refresh_snapshots()
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_native_user_literal_cannot_hide_as_field_source(self):
        self.settings['parameters'][0]['field_sources']={'AIJ':'0$1.2'}
        self.refresh_snapshots()
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_pure_component_user_override_is_also_forbidden(self):
        self.settings['components']=['A']
        self.settings['parameters']=[{'property':'CP','source_type':'database','source':'USER'}]
        self.settings['source_inventory']={'binary_parameters_required':False,'reason':'Single component',
            'user_parameter_count':0,'unresolved_source_count':0}
        self.refresh_snapshots()
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_missing_source_or_missing_source_audit_cannot_pass(self):
        self.settings['parameters'][0].pop('source')
        self.refresh_snapshots()
        self.assertFalse(self.verdict()['process_run_allowed'])
        self.settings['parameters'][0]['source']='native IG bank'
        self.settings['source_inventory'].pop('user_parameter_count')
        self.refresh_snapshots()
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_positive_user_override_count_blocks_process(self):
        self.settings['source_inventory']['user_parameter_count']=1
        self.refresh_snapshots()
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_unknown_sources_cannot_pass_as_database_only(self):
        self.settings['source_inventory']['unresolved_source_count']=1
        self.refresh_snapshots()
        self.assertFalse(self.verdict()['process_run_allowed'])

    def test_bridge_never_calls_run2_with_user_property_input(self):
        self.settings['parameters'][0]['source']='USER'
        self.refresh_snapshots()
        self.save()
        bridge=self.bridge()
        with self.assertRaises(ValueError):bridge.run(property_gate_request=self.request_path)
        bridge.app.Run2.assert_not_called()

    def bridge(self):
        bridge=AspenPlus.__new__(AspenPlus)
        bridge.app=Mock()
        bridge.open(self.f.source)
        return bridge

    def bind_native_readback(self, bridge, state):
        self.settings['native_readback']={'input_sha256':digest(self.f.source),'state':state}
        bridge.readback=Mock(return_value=copy.deepcopy(state))
        self.refresh_snapshots()
        self.save()

    def test_bridge_refuses_run2_without_property_admission(self):
        bridge=self.bridge()
        with self.assertRaises(ValueError):bridge.run()
        bridge.app.Run2.assert_not_called()

    def test_bridge_refuses_run2_when_property_check_failed(self):
        self.f.candidate['results']['PROP-ZEROS']['status']='FAIL'
        self.save()
        bridge=self.bridge()
        with self.assertRaises(ValueError):bridge.run(property_gate_request=self.request_path)
        bridge.app.Run2.assert_not_called()

    def test_bridge_only_calls_run2_after_current_pass(self):
        bridge=self.bridge()
        self.bind_native_readback(bridge, {'native_binary_tables':{}, 'input_sections':{'PROPERTIES IDEAL':[[]]}})
        bridge.run(property_gate_request=self.request_path)
        self.assertTrue(bridge.last_property_gate['live_model_checked'])
        bridge.app.Run2.assert_called_once_with(False)

    def test_live_capture_can_supply_current_readback_without_json_copy(self):
        bridge=self.bridge()
        self.bind_native_readback(bridge, {'native_binary_tables':{}})
        self.request.pop('current_property_snapshot')
        self.save()
        bridge.run(property_gate_request=self.request_path)
        self.assertTrue(bridge.last_property_gate['live_model_checked'])
        self.assertNotIn('current_snapshot_path', bridge.last_property_gate)
        bridge.app.Run2.assert_called_once_with(False)

    def test_old_review_without_native_capture_cannot_start_live_run(self):
        bridge=self.bridge()
        with self.assertRaisesRegex(ValueError, 'Capture native readback'):
            bridge.run(property_gate_request=self.request_path)
        bridge.app.Run2.assert_not_called()

    def test_live_coefficient_change_returns_table_pair_and_field(self):
        bridge=self.bridge()
        state={'native_binary_tables':{}, 'expanded_parameters':{'NRTL-1':{'records':{'A -> B':{'THIGH':'120'}}}}}
        self.bind_native_readback(bridge, state)
        bridge.readback.return_value['expanded_parameters']['NRTL-1']['records']['A -> B']['THIGH']='150'
        with self.assertRaises(ValueError):
            bridge.run(property_gate_request=self.request_path)
        bridge.app.Run2.assert_not_called()
        self.assertEqual(bridge.last_property_gate['differences'][0]['path'],
                         'native_readback.state.expanded_parameters.NRTL-1.records.A -> B.THIGH')

    def test_live_case_with_different_bytes_cannot_use_old_review(self):
        bridge=self.bridge()
        self.bind_native_readback(bridge, {'native_binary_tables':{}})
        other=self.f.root/'other.inp'
        other.write_text('unreviewed input')
        bridge.open(other)
        with self.assertRaisesRegex(ValueError, 'native_readback.input_sha256'):
            bridge.run(property_gate_request=self.request_path)
        bridge.app.Run2.assert_not_called()

    def test_live_user_marker_rejected_even_if_the_bound_snapshot_matches(self):
        bridge=self.bridge()
        self.bind_native_readback(bridge, {
            'native_binary_tables':{'NRTL-1':{'records':{'NRTL[A -> B]':{'VAL1':{'kind':'user'}}}}}
        })
        with self.assertRaisesRegex(ValueError, 'USER binary input'):
            bridge.run(property_gate_request=self.request_path)
        bridge.app.Run2.assert_not_called()

    def test_pending_com_edit_requires_save_and_reopen(self):
        bridge=self.bridge()
        self.bind_native_readback(bridge, {'native_binary_tables':{}})
        bridge.set(r'\Data\Blocks\T1\Input\TEMP', 42)
        with self.assertRaisesRegex(ValueError, 'Save and reopen'):
            bridge.run(property_gate_request=self.request_path)
        bridge.app.Run2.assert_not_called()

    def test_expanded_input_tracks_direction_units_range_and_local_block_input(self):
        text=("; Date and path from export\nCOMPONENTS\n    A A / B B\nPROPERTIES NRTL\n"
              "PROP-DATA NRTL-1\n    IN-UNITS SI TEMPERATURE=F\n    PROP-LIST NRTL\n"
              "    BPVAL A B 0 1 .3 0 0 0 &\n        59 249\n"
              "    BPVAL B A 0 2 .3 0 0 0 59 249\n"
              "BLOCK T1 RADFRAC\n    PARAM OPS=LOCAL\n")
        result=expanded_readback(text.replace('\n','\r\n'))
        table=result['expanded_parameters']['NRTL-1']
        self.assertEqual(table['records']['A -> B']['field_2'], '1')
        self.assertEqual(table['records']['B -> A']['field_2'], '2')
        self.assertEqual(table['records']['A -> B']['THIGH'], '249')
        self.assertIn('IN-UNITS SI TEMPERATURE=F', table['table_input'])
        self.assertEqual(result['input_sections']['BLOCK T1 RADFRAC'], [['PARAM OPS=LOCAL']])

if __name__=='__main__':unittest.main()
