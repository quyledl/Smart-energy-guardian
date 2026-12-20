import importlib.util
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ExportTests(unittest.TestCase):
    def load(self, path):
        return json.loads((ROOT / path).read_text(encoding='utf-8'))

    def test_dashboard_covers_all_fields_and_two_way_mute(self):
        fields = self.load('dashboard/telemetry_fields.json')
        dashboard = self.load('dashboard/smart_energy_guardian_dashboard.json')
        widgets = list(dashboard['configuration']['widgets'].values())
        latest = next(widget for widget in widgets if widget['type'] == 'latest')
        keys = {key['name'] for key in latest['config']['datasources'][0]['dataKeys']}
        self.assertEqual(keys, {field[0] for field in fields})
        self.assertTrue({'load_class', 'transition_count', 'high_power_limit_w', 'fan_waste_state'} <= keys)
        bundle = self.load('dashboard/seg_widgets_bundle.json')
        rpc = next(widget for widget in bundle['widgetTypes'] if widget['descriptor']['type'] == 'rpc')
        script = rpc['descriptor']['controllerScript']
        self.assertIn('sendTwoWayCommand', script)
        self.assertNotIn('sendOneWayCommand', script)
        self.assertIn('15000', script)
        self.assertIn("typeof result !== 'boolean'", script)

    def test_two_independent_alarm_types_and_no_power_threshold_rule(self):
        chain = self.load('coreiot/smart_energy_guardian_rule_chain.json')
        self.assertFalse(chain['ruleChain']['root'])
        metadata = chain['metadata']
        nodes = metadata['nodes']
        alarm_types = {node['configuration']['alarmType'] for node in nodes
                       if node['type'].endswith('TbCreateAlarmNode')}
        self.assertEqual(alarm_types, {'ABNORMAL_CONSUMPTION', 'FAN_ENERGY_WASTE'})
        for connection in metadata['connections']:
            self.assertLess(connection['fromIndex'], len(nodes))
            self.assertLess(connection['toIndex'], len(nodes))
        text = json.dumps(chain)
        self.assertNotIn('OVER_POWER', text)
        self.assertNotIn('power_w >', text)
        self.assertIn('Number(msg.fan_absence_seconds) >= 30', text)
        self.assertIn('msg.node_b_absence_ms >= 30000', text)
        self.assertIn('fan-adapter-v2', text)

    def test_exports_regenerate_without_differences(self):
        paths = [ROOT / 'dashboard' / name for name in (
            'smart_energy_guardian_dashboard.json', 'seg_widgets_bundle.json',
            'telemetry_widget.json', 'mute_ack_widget.json')]
        paths += [ROOT / 'coreiot/smart_energy_guardian_rule_chain.json', ROOT / 'iot/backend/static/index.html']
        before = {path: path.read_bytes() for path in paths}
        spec = importlib.util.spec_from_file_location('export_coreiot', ROOT / 'tools/export_coreiot.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        module.generate_dashboard()
        module.generate_rules()
        self.assertEqual(before, {path: path.read_bytes() for path in paths})


if __name__ == '__main__':
    unittest.main()
