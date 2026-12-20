import json
import unittest

from node_a_telemetry import normalize, parse_line, stale


def sample(**changes):
    data = dict(schema_version=1, uptime_ms=24000, sequence=12, channel_id=1,
                valid=True, voltage_v=220.0, current_a=0.25, power_w=50.0,
                energy_kwh=0.01, frequency_hz=50.0, power_factor=0.91,
                raw_P=50.0, input_P=50.0, source='PZEM_REAL',
                model='fan-high-power-v1', model_scope='fan',
                decision_valid=True, alarm=1, mean_power_w=48.0,
                score_w=6.8, threshold_w=0.7374992370605469,
                node_b_status='ONLINE', presence_valid=True, presence=False,
                lux_valid=True, lux=152.5)
    data.update(changes)
    return data


class NodeATests(unittest.TestCase):
    def test_real_data_and_uptime(self):
        data = parse_line('SEG_JSON,' + json.dumps(sample()))
        self.assertEqual(data['raw_P'], data['input_P'])
        self.assertEqual(data['uptime_ms'], 24000)
        self.assertNotIn('sample_ts_ms', data)
        self.assertIs(data['presence'], False)

    def test_warmup_is_unknown_even_if_alarm_zero(self):
        data = normalize(sample(decision_valid=False, alarm=0))
        self.assertEqual(data['alarm'], 'UNKNOWN')
        self.assertEqual(data['score_w'], 'UNKNOWN')

    def test_stale_node_b_never_means_absent(self):
        data = normalize(sample(node_b_status='STALE', presence=False))
        self.assertFalse(data['presence_valid'])
        self.assertEqual(data['presence'], 'UNKNOWN')
        self.assertEqual(data['lux'], 'UNKNOWN')
        self.assertTrue(data['decision_valid'])

    def test_independent_sensor_validity(self):
        data = normalize(sample(presence_valid=False))
        self.assertEqual(data['presence'], 'UNKNOWN')
        self.assertEqual(data['lux'], 152.5)

    def test_adapter_cannot_use_fan_decision(self):
        data = normalize(sample(channel_id=2))
        self.assertFalse(data['decision_valid'])
        self.assertEqual(data['alarm'], 'UNKNOWN')

    def test_bad_pzem_sample(self):
        data = normalize(sample(valid=False))
        self.assertEqual(data['power_w'], 'UNKNOWN')
        self.assertEqual(data['raw_P'], 'UNKNOWN')
        self.assertEqual(data['alarm'], 'UNKNOWN')

    def test_usb_loss_invalidates_old_values(self):
        data = normalize(stale(sample()))
        for key in ('alarm', 'presence', 'lux', 'power_w'):
            self.assertEqual(data[key], 'UNKNOWN')
        self.assertFalse(data['decision_valid'])

    def test_reject_malformed_and_nonfinite(self):
        for data in (sample(valid=1), sample(sequence=-1), sample(power_w=float('nan')),
                     sample(alarm=True), sample(schema_version=2), sample(lux=float('inf')),
                     sample(input_P=60), sample(raw_P=49), sample(extra=float('inf'))):
            with self.assertRaises(ValueError):
                normalize(data)
        with self.assertRaises(ValueError):
            parse_line('SEG_JSON,{bad json}')

    def test_debug_logs_do_not_create_telemetry(self):
        self.assertIsNone(parse_line('DATA,24000,12,1,220,0.25,50,0.01,50,0.91,1'))
        self.assertIsNone(parse_line('[AI_STATE] decision_valid=0 | alarm=UNKNOWN'))

    def test_new_fields_round_trip_and_missing_classifier_is_unknown(self):
        data = normalize(sample(load_class='ADAPTER', classification_valid=True,
            classifier_model='test-fixture', transition_count=47,
            high_power_limit_w=41.95, ai_status='ready', buzzer_muted=True))
        self.assertEqual(data['load_class'], 'ADAPTER')
        self.assertEqual(data['transition_count'], 47)
        self.assertEqual(data['high_power_limit_w'], 41.95)
        self.assertTrue(data['buzzer_muted'])
        self.assertEqual(normalize(sample(load_class='FAN'))['load_class'], 'UNKNOWN')

    def test_reject_bad_new_fields(self):
        for changes in ({'transition_count': True}, {'transition_count': -1},
                        {'classification_valid': 1}, {'load_class': 'MAYBE_FAN'},
                        {'high_power_limit_w': float('nan')}, {'ai_status': False},
                        {'node_b_absence_ms': -1}, {'buzzer_muted': 1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                normalize(sample(**changes))


if __name__ == '__main__':
    unittest.main()
