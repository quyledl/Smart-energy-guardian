import unittest
import rpc_bridge


class RpcTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.commands = []
        self.responses = []
        self.bridge = rpc_bridge
        self.bridge.setup(self.send, self.receive, time_function=self.get_time)

    def receive(self, request_id, result):
        self.responses.append((request_id, result))

    def get_time(self):
        return self.now

    def send(self, command):
        self.commands.append(command)
        return True

    def request(self, key="1", method="setStateMUTE", params=True):
        self.bridge.request(key, {"method": method, "params": params}, True)

    def ack(self, index=0, result=True):
        return self.bridge.acknowledge({"request_id": self.commands[index]["request_id"],
                                        "result": result})

    def test_confirmation_and_duplicate(self):
        self.request()
        self.request()
        self.assertEqual(len(self.commands), 1)
        self.assertEqual(self.responses, [])
        self.assertTrue(self.ack())
        self.assertEqual(self.responses, [("1", True)])
        self.assertFalse(self.ack())
        self.request()
        self.assertEqual(len(self.commands), 1)
        self.assertEqual(self.responses[-1], ("1", True))

    def test_out_of_order_get_and_set(self):
        self.request("1", "getStateMUTE", None)
        self.request("2", params=False)
        self.ack(1, False)
        self.ack(0, True)
        self.assertEqual(self.responses, [("2", False), ("1", True)])

    def test_timeout_late_ack_and_cache_expiry(self):
        self.request()
        self.now = 10
        self.bridge.expire()
        self.assertIn("timeout", self.responses[0][1]["error"])
        self.assertFalse(self.ack())
        self.assertEqual(self.bridge.pending, {})
        self.now = 131
        self.request()
        self.assertEqual(len(self.commands), 2)
        self.assertNotEqual(self.commands[0]["request_id"], self.commands[1]["request_id"])

    def test_invalid_requests(self):
        for request in ([], None, {"method": "other"},
                        {"method": "setStateMUTE", "params": 1},
                        {"method": "setStateMUTE", "params": "false"}):
            self.bridge.request("1", request, True)
        self.assertEqual(len(self.responses), 5)
        self.assertEqual(self.commands, [])

    def test_bad_ack_does_not_consume_request(self):
        self.request()
        for ack in ([], {"request_id": []}, {"request_id": "unknown", "result": True},
                    {"request_id": self.commands[0]["request_id"], "result": "true"}):
            self.assertFalse(self.bridge.acknowledge(ack))
        self.assertTrue(self.ack(result={"error": "device failure"}))
        self.assertEqual(self.responses[0][1], {"error": "device failure"})

    def test_disconnect(self):
        self.request()
        self.bridge.disconnected()
        self.assertIn("disconnected", self.responses[0][1]["error"])
        self.assertFalse(self.ack())
        self.bridge.request("2", {"method": "getStateMUTE"}, False)
        self.assertEqual(len(self.commands), 1)

    def test_publish_failure(self):
        self.bridge.send_command = lambda command: False
        self.request()
        self.assertIn("publish failed", self.responses[0][1]["error"])
        self.assertEqual(self.bridge.pending, {})

    def test_capacity(self):
        for index in range(129):
            self.request(str(index))
        self.assertEqual(len(self.commands), 128)
        self.assertIn("busy", self.responses[0][1]["error"])


if __name__ == "__main__":
    unittest.main()
