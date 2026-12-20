import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from fastapi import HTTPException
from pydantic import ValidationError
import app


class BackendTests(unittest.TestCase):
    def setUp(self):
        app.pending.clear()
        app.latest.clear()
        self.client = Mock()
        self.client.is_connected.return_value = True

    def deliver(self, topic, payload, retained=False):
        app.on_message(None, None, SimpleNamespace(topic=topic,
            payload=json.dumps(payload).encode(), retain=retained))

    def test_energy_uses_gateway_state_and_retained_is_ignored(self):
        self.deliver('seg/state', {'fan_waste_state': 'UNKNOWN', 'presence': 'UNKNOWN'})
        self.assertEqual(app.energy()['presence'], 'UNKNOWN')
        self.deliver('seg/state', {'presence': False}, retained=True)
        self.assertEqual(app.energy()['presence'], 'UNKNOWN')

    def test_boolean_ack_is_required_and_false_is_successful_result(self):
        def publish(topic, payload, **kwargs):
            command = json.loads(payload)
            self.assertEqual(topic, 'seg/cmd')
            self.assertFalse(kwargs['retain'])
            self.deliver('seg/ack', {'request_id': command['request_id'], 'result': False})
            return SimpleNamespace(rc=0)
        self.client.publish.side_effect = publish
        with patch.object(app, 'client', self.client):
            response = app.rpc(app.RPCRequest(method='setStateMUTE', params=False))
        self.assertIs(response['result'], False)
        self.assertEqual(app.pending, {})

    def test_bad_or_missing_ack_times_out(self):
        self.client.publish.return_value.rc = 0
        event = Mock()
        event.wait.return_value = False
        with patch.object(app, 'client', self.client), patch.object(app.threading, 'Event', return_value=event):
            with self.assertRaises(HTTPException) as caught:
                app.rpc(app.RPCRequest(method='getStateMUTE'))
        self.assertEqual(caught.exception.status_code, 504)
        self.assertEqual(app.pending, {})

    def test_device_error_is_not_success(self):
        def publish(topic, payload, **kwargs):
            command = json.loads(payload)
            self.deliver('seg/ack', {'request_id': command['request_id'], 'result': {'error':'cannot apply mute'}})
            return SimpleNamespace(rc=0)
        self.client.publish.side_effect = publish
        with patch.object(app, 'client', self.client), self.assertRaises(HTTPException) as caught:
            app.rpc(app.RPCRequest(method='setStateMUTE', params=True))
        self.assertEqual(caught.exception.status_code, 502)

    def test_strict_boolean_params(self):
        for params in (1, 'true', 'false'):
            with self.assertRaises(ValidationError):
                app.RPCRequest(method='setStateMUTE', params=params)


if __name__ == '__main__':
    unittest.main()
