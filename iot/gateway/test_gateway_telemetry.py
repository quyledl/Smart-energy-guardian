"""Exercise gateway routing without requiring MQTT dependencies or credentials."""
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

from test_node_a_telemetry import sample
from test_schema2 import sample_v2


class GatewayTelemetryTests(unittest.TestCase):
    def setUp(self):
        mqtt = MagicMock()
        modules = {'paho': MagicMock(), 'paho.mqtt': MagicMock(), 'paho.mqtt.client': mqtt}
        spec = importlib.util.spec_from_file_location('gateway_under_test', Path(__file__).with_name('gateway.py'))
        self.gateway = importlib.util.module_from_spec(spec)
        with patch.dict('sys.modules', modules):
            spec.loader.exec_module(self.gateway)
        self.gateway.cloud_client = MagicMock()
        self.gateway.cloud_client.is_connected.return_value = True

    def deliver(self, data):
        self.gateway.handle_message('local', SimpleNamespace(
            topic='seg/telemetry', payload=json.dumps(data).encode(), retain=False))

    def test_real_packet_reaches_cloud_with_unknown_state(self):
        self.deliver(sample(decision_valid=False, alarm=0, node_b_status='STALE'))
        args, kwargs = self.gateway.cloud_client.publish.call_args
        self.assertEqual(args[0], 'v1/devices/me/telemetry')
        data = json.loads(args[1])
        self.assertEqual(data['alarm'], 'UNKNOWN')
        self.assertEqual(data['presence'], 'UNKNOWN')
        self.assertEqual(kwargs['qos'], 1)

    def test_malformed_schema_is_not_forwarded(self):
        self.deliver(sample(valid='false'))
        self.gateway.cloud_client.publish.assert_not_called()

    def test_legacy_mock_still_forwarded(self):
        self.deliver({'power_w': 400, 'buzzer_muted': False})
        self.gateway.cloud_client.publish.assert_called_once()
        data = json.loads(self.gateway.cloud_client.publish.call_args.args[1])
        self.assertEqual(data['fan_waste_state'], 'UNKNOWN')
        self.assertEqual(data['alarm'], 'UNKNOWN')

    def test_retained_telemetry_does_not_restart_absence_timer(self):
        self.gateway.handle_message('local', SimpleNamespace(
            topic='seg/telemetry', payload=json.dumps(sample()).encode(), retain=True))
        self.gateway.cloud_client.publish.assert_not_called()

    def test_local_dashboard_receives_same_derived_state(self):
        self.deliver(sample())
        local_args = self.gateway.local_client.publish.call_args.args
        cloud_args = self.gateway.cloud_client.publish.call_args.args
        self.assertEqual(local_args[0], 'seg/state')
        self.assertEqual(local_args[1], cloud_args[1])

    def test_schema2_supplied_packet_reaches_cloud(self):
        self.deliver(sample_v2())
        data = json.loads(self.gateway.cloud_client.publish.call_args.args[1])
        self.assertEqual(data['model'], 'fan-adapter-v2')
        self.assertEqual(data['load_class'], 'high_power')
        self.assertEqual(data['transition_count'], 0)
        self.assertEqual(data['abnormal_consumption_state'], 'ACTIVE')
        self.assertEqual(data['fan_waste_state'], 'CLEAR')
        self.assertTrue(data['buzzer_active'])

    def test_schema2_replay_never_creates_production_alarm(self):
        self.deliver(sample_v2(source='REPLAY_LOG'))
        data = json.loads(self.gateway.cloud_client.publish.call_args.args[1])
        self.assertEqual(data['abnormal_consumption_state'], 'UNKNOWN')
        self.assertEqual(data['fan_waste_state'], 'UNKNOWN')


if __name__ == '__main__':
    unittest.main()
