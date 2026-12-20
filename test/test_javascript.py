"""Execute the exported JavaScript; this is not a browser layout test."""
import json
from pathlib import Path
import re
import unittest

try:
    import quickjs
except ImportError:
    quickjs = None

ROOT = Path(__file__).resolve().parents[1]


@unittest.skipIf(quickjs is None, 'install test/requirements.txt for JS execution')
class JavaScriptTests(unittest.TestCase):
    def setUp(self):
        self.ctx = quickjs.Context()
        self.ctx.set_time_limit(2)
        self.ctx.set_memory_limit(20 * 1024 * 1024)
        self.ctx.eval('Date.now = function() {return 1800000000000;};')
        self.chain = json.loads((ROOT / 'coreiot/smart_energy_guardian_rule_chain.json').read_text(encoding='utf-8'))

    def state(self, **changes):
        state = dict(schema_version=1, gateway_rx_ts_ms=1800000000000, node_a_status='ONLINE', valid=True,
                     source='PZEM_REAL', decision_valid=True, ai_status='ready',
                     channel_id=1, model='fan-high-power-v1', model_scope='fan',
                     alarm=1, abnormal_consumption_state='ACTIVE',
                     classification_valid=True, classifier_model='test-only', load_class='FAN',
                     node_b_status='ONLINE', presence_valid=True, presence=False,
                     lux_valid=True, lux=81.67, node_b_absence_ms=30000,
                     fan_absence_seconds=30, fan_waste_state='ACTIVE')
        state.update(changes)
        return state

    def rule(self, name, data):
        node = next(node for node in self.chain['metadata']['nodes'] if node['name'] == name)
        self.ctx.eval('var script = ' + json.dumps(node['configuration']['jsScript']) + ';')
        return self.ctx.eval('new Function("msg", "metadata", "msgType", script)(' + json.dumps(data) + ', {}, "POST_TELEMETRY_REQUEST")')

    def test_independent_alarm_activation(self):
        self.assertTrue(self.rule('ABNORMAL_CONSUMPTION active?', self.state()))
        self.assertTrue(self.rule('FAN_ENERGY_WASTE active?', self.state(alarm=0, abnormal_consumption_state='CLEAR')))
        self.assertFalse(self.rule('FAN_ENERGY_WASTE active?', self.state(fan_absence_seconds=29.99)))

    def test_unknown_stale_or_simulated_never_activate_or_clear(self):
        for changes in ({'source': 'SIM_HIGH_60W'}, {'gateway_rx_ts_ms': 1799999993000},
                        {'node_a_status': 'STALE'}, {'valid': False}):
            for name in ('ABNORMAL_CONSUMPTION active?', 'ABNORMAL_CONSUMPTION clear?',
                         'FAN_ENERGY_WASTE active?', 'FAN_ENERGY_WASTE clear?'):
                self.assertFalse(self.rule(name, self.state(**changes)), (name, changes))
        for changes in ({'presence': 'UNKNOWN', 'presence_valid': False},
                        {'load_class': 'UNKNOWN', 'classification_valid': False},
                        {'node_b_status': 'STALE'}, {'node_b_absence_ms': 'UNKNOWN'}):
            self.assertFalse(self.rule('FAN_ENERGY_WASTE active?', self.state(**changes)))

    def test_clear_requires_definite_evidence_not_restart_grace(self):
        self.assertTrue(self.rule('ABNORMAL_CONSUMPTION clear?', self.state(alarm=0, abnormal_consumption_state='CLEAR')))
        self.assertTrue(self.rule('FAN_ENERGY_WASTE clear?', self.state(presence=True, fan_waste_state='CLEAR')))
        self.assertTrue(self.rule('FAN_ENERGY_WASTE clear?', self.state(load_class='ADAPTER', fan_waste_state='CLEAR')))
        self.assertFalse(self.rule('FAN_ENERGY_WASTE clear?', self.state(fan_absence_seconds=0, fan_waste_state='CLEAR')))
        self.assertFalse(self.rule('ABNORMAL_CONSUMPTION active?', self.state(power_w=5000, decision_valid=False, alarm='UNKNOWN')))

    def test_widget_scripts_and_local_html_compile(self):
        bundle = json.loads((ROOT / 'dashboard/seg_widgets_bundle.json').read_text(encoding='utf-8'))
        for widget in bundle['widgetTypes']:
            self.ctx.eval('new Function(' + json.dumps(widget['descriptor']['controllerScript']) + ');')
        html = (ROOT / 'iot/backend/static/index.html').read_text(encoding='utf-8')
        script = re.search(r'<script>(.*?)</script>', html, re.S).group(1)
        self.ctx.eval('new Function(' + json.dumps(script) + ');')

    def test_dashboard_never_turns_unknown_presence_into_absence(self):
        self.ctx.eval((ROOT / 'dashboard/telemetry_view.js').read_text(encoding='utf-8'))
        def display(key, **changes):
            return self.ctx.eval('segDisplay(' + json.dumps(self.state(**changes)) + ',' + json.dumps(key) + ', "", Date.now())')
        self.assertEqual(display('presence'), 'Không có người')
        self.assertEqual(display('presence', presence='UNKNOWN'), 'UNKNOWN')
        self.assertEqual(display('presence', presence_valid=False), 'UNKNOWN')
        self.assertEqual(display('presence', node_b_status='STALE'), 'UNKNOWN')
        self.assertEqual(display('load_class', classification_valid=False), 'UNKNOWN')
        self.assertEqual(display('alarm', decision_valid=False), 'UNKNOWN')
        self.assertEqual(display('fan_waste_state', gateway_rx_ts_ms=1799999993000), 'UNKNOWN')

    def setup_control(self):
        self.ctx.eval('''
        function Element(tag) {this.tag = tag; this.children = []; this.textContent = '';}
        Element.prototype.appendChild = function(child) {this.children.push(child);};
        var document = {createElement: function(tag) {return new Element(tag);}};
        var container = new Element('div'), resolveAck;
        ''')
        self.ctx.eval((ROOT / 'dashboard/mute_control.js').read_text(encoding='utf-8'))
        self.ctx.eval('''
        segMuteControl(container, function(method, params) {
            return new Promise(function(resolve) {resolveAck = resolve;});
        });
        var button = container.children[1], reply = container.children[4];
        button.onclick();
        ''')

    def flush(self):
        while self.ctx.execute_pending_job():
            pass

    def test_mute_widget_waits_for_boolean_ack(self):
        self.setup_control()
        self.assertTrue(self.ctx.eval('button.disabled'))
        self.assertIn('Đang chờ ACK', self.ctx.eval('reply.textContent'))
        self.ctx.eval('resolveAck(true);')
        self.flush()
        self.assertIn('ACK Node A: đã tắt tiếng', self.ctx.eval('reply.textContent'))
        self.assertFalse(self.ctx.eval('button.disabled'))

    def test_error_object_is_not_accepted_as_mute_success(self):
        self.setup_control()
        self.ctx.eval('resolveAck({error:"device ACK timeout"});')
        self.flush()
        self.assertIn('UNKNOWN', self.ctx.eval('reply.textContent'))
        self.assertIn('timeout', self.ctx.eval('reply.textContent'))

    def test_schema2_high_power_and_switching_use_alarm_without_fan_inference(self):
        for label in ('high_power', 'unnormal'):
            state = self.state(schema_version=2, model='fan-adapter-v2', model_scope='fan_adapter',
                load_class=label, classification_valid=False, classifier_model='fan-adapter-v2')
            self.assertTrue(self.rule('ABNORMAL_CONSUMPTION active?', state))
            self.assertFalse(self.rule('FAN_ENERGY_WASTE active?', state))
            self.assertFalse(self.rule('FAN_ENERGY_WASTE clear?', dict(state, fan_waste_state='CLEAR')))

    def test_schema2_fan_and_presence_clear(self):
        state = self.state(schema_version=2, model='fan-adapter-v2', model_scope='fan_adapter',
            load_class='fan', classifier_model='fan-adapter-v2')
        self.assertTrue(self.rule('FAN_ENERGY_WASTE active?', state))
        self.assertFalse(self.rule('FAN_ENERGY_WASTE active?', dict(state, node_b_absence_ms=29999)))
        self.assertTrue(self.rule('FAN_ENERGY_WASTE clear?', dict(state, presence=True,
            load_class='high_power', classification_valid=False, fan_waste_state='CLEAR')))

    def test_schema2_widget_preserves_abnormal_label_and_window_count(self):
        self.ctx.eval((ROOT / 'dashboard/telemetry_view.js').read_text(encoding='utf-8'))
        state = self.state(schema_version=2, model='fan-adapter-v2', model_scope='fan_adapter',
            load_class='high_power', classification_valid=False, transition_count=3, buzzer_active=True)
        self.ctx.eval('var v2 = ' + json.dumps(state) + ';')
        self.assertEqual(self.ctx.eval('segDisplay(v2,"load_class","",Date.now())'), 'high_power')
        self.assertEqual(self.ctx.eval('segDisplay(v2,"transition_count","",Date.now())'), '3/7')
        self.assertEqual(self.ctx.eval('segDisplay(v2,"buzzer_active","",Date.now())'), 'Đang phát còi')


if __name__ == '__main__':
    unittest.main()
