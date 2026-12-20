"""The supplied schema-2 packet plus explicit synthetic cases for routing logic."""
import json
from pathlib import Path
import unittest

from node_a_telemetry import normalize, parse_line, stale
from energy_alerts import EnergyAlerts


def sample_v2(**changes):
    path = Path(__file__).resolve().parents[2] / 'test/node_a_schema2_sample.log'
    data = json.loads(path.read_text(encoding='utf-8').strip()[len('SEG_JSON,'):])
    data.update(changes)
    return data


class Schema2Tests(unittest.TestCase):
    def test_supplied_packet_is_accepted_without_score_or_classification_metadata(self):
        data = parse_line('SEG_JSON,' + json.dumps(sample_v2()))
        self.assertEqual(data['schema_version'], 2)
        self.assertEqual(data['load_class'], 'high_power')
        self.assertEqual(data['transition_count'], 0)
        self.assertEqual(data['alarm'], 1)
        self.assertTrue(data['decision_valid'])
        self.assertTrue(data['buzzer_active'])
        self.assertEqual(data['score_w'], 'UNKNOWN')
        self.assertEqual(data['threshold_w'], 'UNKNOWN')
        self.assertFalse(data['classification_valid'])

    def test_real_model_labels_are_preserved_but_only_identity_labels_are_classified(self):
        for label in ('no_load', 'adapter', 'fan', 'unknown', 'high_power', 'unnormal'):
            with self.subTest(label=label):
                data = normalize(sample_v2(load_class=label))
                self.assertEqual(data['load_class'], label)
                self.assertEqual(data['classification_valid'], label in ('no_load', 'adapter', 'fan'))
        for label in ('unavailable', 'UNKNOWN'):
            data = normalize(sample_v2(load_class=label))
            self.assertFalse(data['decision_valid'])
            self.assertEqual(data['alarm'], 'UNKNOWN')

    def test_reject_malformed_v2_contract(self):
        for changes in ({'schema_version': 3}, {'model': 'other'}, {'model_scope': 'fan'},
                        {'load_class': 'FAN'}, {'transition_count': 8}, {'transition_count': 0.5},
                        {'transition_count': True}, {'buzzer_active': 'true'}, {'alarm': True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                normalize(sample_v2(**changes))

    def test_invalid_warmup_and_stale_erase_old_decisions(self):
        for changes in ({'valid': False}, {'decision_valid': False}, {'ai_status': 'warming_up'},
                        {'channel_id': 2}):
            data = normalize(sample_v2(**changes))
            self.assertEqual(data['alarm'], 'UNKNOWN')
            self.assertEqual(data['load_class'], 'UNKNOWN')
            self.assertEqual(data['transition_count'], 'UNKNOWN')
        data = normalize(stale(sample_v2()))
        self.assertEqual(data['buzzer_active'], 'UNKNOWN')
        self.assertEqual(data['mean_power_w'], 'UNKNOWN')

    def test_supplied_high_power_is_abnormal_but_presence_prevents_waste(self):
        data = EnergyAlerts().update(sample_v2())
        self.assertEqual(data['abnormal_consumption_state'], 'ACTIVE')
        self.assertEqual(data['fan_waste_state'], 'CLEAR')
        self.assertEqual(data['load_class'], 'high_power')

    def test_fan_30_seconds_then_high_power_does_not_fabricate_identity(self):
        now = [0]
        alerts = EnergyAlerts(lambda: now[0])
        for seconds in range(0, 32, 2):
            now[0] = seconds
            data = alerts.update(sample_v2(uptime_ms=48174+seconds*1000, sequence=24+seconds//2,
                load_class='fan', presence=False, node_b_absence_ms=seconds*1000,
                node_b_boot_id='b1', alarm=0))
            self.assertEqual(data['fan_waste_state'], 'ACTIVE' if seconds >= 30 else 'CLEAR')
        now[0] = 32
        data = alerts.update(sample_v2(uptime_ms=80174, sequence=40, presence=False,
                                     node_b_absence_ms=32000, node_b_boot_id='b1'))
        self.assertEqual(data['fan_waste_state'], 'UNKNOWN')
        self.assertEqual(data['abnormal_consumption_state'], 'ACTIVE')

    def test_original_v2_without_absence_extension_cannot_activate_waste(self):
        data = EnergyAlerts().update(sample_v2(load_class='fan', presence=False))
        self.assertEqual(data['fan_waste_state'], 'UNKNOWN')

    def test_identity_metadata_can_explicitly_invalidate_classification(self):
        data = normalize(sample_v2(load_class='fan', classification_valid=False))
        self.assertFalse(data['classification_valid'])
        self.assertEqual(data['load_class'], 'fan')


if __name__ == '__main__':
    unittest.main()
