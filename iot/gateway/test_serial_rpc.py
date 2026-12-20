import json
import unittest
from unittest.mock import Mock

import rpc_bridge
from serial_rpc import SerialRPC


class SerialRPCTests(unittest.TestCase):
    def setUp(self):
        self.acks = []
        self.now = 0
        self.rpc = SerialRPC(self.acks.append, lambda: self.now)

    def enqueue(self, **changes):
        command = dict(request_id='cloud-test', method='setStateMUTE', params=True)
        command.update(changes)
        self.rpc.enqueue(json.dumps(command))

    def test_only_device_ack_confirms_state(self):
        self.enqueue()
        stream = Mock()
        stream.write.side_effect = len
        self.rpc.drain(stream)
        self.assertEqual(self.acks, [])
        wire = stream.write.call_args.args[0]
        self.assertTrue(wire.startswith(b'SEG_CMD,'))
        self.assertTrue(self.rpc.receive('SEG_ACK,{"request_id":"cloud-test","result":true}'))
        self.assertEqual(self.acks, [{'request_id': 'cloud-test', 'result': True}])

    def test_retained_and_bad_acks_ignored(self):
        self.rpc.enqueue('{"request_id":"x","method":"setStateMUTE","params":true}', retained=True)
        for line in ('SEG_ACK,[]', 'SEG_ACK,{}', 'SEG_ACK,{broken',
                     'SEG_ACK,{"request_id":"x","result":"true"}'):
            self.rpc.receive(line)
        self.assertEqual(self.acks, [])
        self.assertTrue(self.rpc.commands.empty())

    def test_expired_or_partial_write_never_reports_success(self):
        self.enqueue()
        self.now = 3
        stream = Mock()
        self.rpc.drain(stream)
        stream.write.assert_not_called()
        self.assertIn('expired', self.acks[-1]['result']['error'])
        self.enqueue()
        stream.write.return_value = 1
        self.rpc.drain(stream)
        self.assertIn('partial', self.acks[-1]['result']['error'])

    def test_cloud_to_usb_ack_returns_original_cloud_id(self):
        responses = []
        self.rpc = SerialRPC(rpc_bridge.acknowledge, lambda: self.now)
        def send(command):
            self.rpc.enqueue(json.dumps(command))
            return True
        rpc_bridge.setup(send, lambda key, result: responses.append((key, result)), time_function=lambda: self.now)
        rpc_bridge.request('42', {'method': 'setStateMUTE', 'params': True}, True)
        stream = Mock()
        stream.write.side_effect = len
        self.rpc.drain(stream)
        command = json.loads(stream.write.call_args.args[0][8:])
        self.assertEqual(responses, [])
        self.rpc.receive('SEG_ACK,' + json.dumps({'request_id': command['request_id'], 'result': True}))
        self.assertEqual(responses, [('42', True)])


if __name__ == '__main__':
    unittest.main()
