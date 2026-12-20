import io
import json
import unittest
from unittest.mock import Mock, patch

import serial_publisher
from test_node_a_telemetry import sample
from test_schema2 import sample_v2


class SerialPublisherTests(unittest.TestCase):
    def test_partial_usb_records_are_assembled_and_shutdown_invalidates(self):
        line = ('SEG_JSON,' + json.dumps(sample()) + '\r\n').encode()
        port = Mock()
        port.readline.side_effect = [line[:100], line[100:200], line[200:], KeyboardInterrupt]
        serial_module = Mock()
        serial_module.Serial.return_value = port
        output = io.StringIO()
        with patch.dict('sys.modules', {'serial': serial_module}), patch('sys.argv', [
            'serial_publisher.py', '--port', 'COM-test', '--stdout']), patch('sys.stdout', output):
            serial_publisher.main()
        packets = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(len(packets), 2)
        self.assertEqual(packets[0]['node_a_status'], 'ONLINE')
        self.assertEqual(packets[1]['node_a_status'], 'STALE')
        self.assertEqual(packets[1]['alarm'], 'UNKNOWN')
        port.close.assert_called_once()

    def test_log_replay_cannot_claim_live_pzem_source(self):
        output = io.StringIO()
        text = 'SEG_JSON,' + json.dumps(sample()) + '\n'
        with patch('builtins.open', return_value=io.StringIO(text)), patch('sys.argv', [
            'serial_publisher.py', '--log', 'fixture.log', '--stdout']), patch('sys.stdout', output):
            serial_publisher.main()
        packet = json.loads(output.getvalue())
        self.assertEqual(packet['source'], 'REPLAY_LOG')
        self.assertEqual(packet['recorded_source'], 'PZEM_REAL')

    def test_schema2_serial_preserves_new_model_outputs(self):
        line = ('SEG_JSON,' + json.dumps(sample_v2()) + '\n').encode()
        port = Mock()
        port.readline.side_effect = [line[:150], line[150:], KeyboardInterrupt]
        serial_module = Mock()
        serial_module.Serial.return_value = port
        output = io.StringIO()
        with patch.dict('sys.modules', {'serial': serial_module}), patch('sys.argv', [
            'serial_publisher.py', '--port', 'COM-test', '--stdout']), patch('sys.stdout', output):
            serial_publisher.main()
        packets = [json.loads(record) for record in output.getvalue().splitlines()]
        self.assertEqual(packets[0]['schema_version'], 2)
        self.assertEqual(packets[0]['load_class'], 'high_power')
        self.assertEqual(packets[0]['transition_count'], 0)
        self.assertEqual(packets[1]['buzzer_active'], 'UNKNOWN')


if __name__ == '__main__':
    unittest.main()
