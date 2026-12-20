import unittest

from energy_alerts import EnergyAlerts
from test_node_a_telemetry import sample


class EnergyAlertTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.alerts = EnergyAlerts(lambda: self.now, lambda: 1800000000 + self.now)

    def send(self, seconds, **changes):
        self.now = seconds
        values = dict(uptime_ms=24000 + int(seconds * 1000), sequence=12 + int(seconds / 2),
                      load_class='FAN', classification_valid=True, classifier_model='test-fixture-only',
                      transition_count=4, ai_status='ready', node_b_absence_ms=seconds * 1000,
                      node_b_boot_id='b-session-1')
        values.update(changes)
        return self.alerts.update(sample(**values))

    def test_exact_30_seconds_and_independent_abnormal_alarm(self):
        for seconds in range(0, 30, 2):
            data = self.send(seconds, alarm=0)
            self.assertEqual(data['fan_waste_state'], 'CLEAR')
            self.assertEqual(data['abnormal_consumption_state'], 'CLEAR')
        data = self.send(30, alarm=0)
        self.assertEqual(data['fan_waste_state'], 'ACTIVE')
        self.assertEqual(data['abnormal_consumption_state'], 'CLEAR')
        data = self.send(32, alarm=1, presence=True)
        self.assertEqual(data['fan_waste_state'], 'CLEAR')
        self.assertEqual(data['abnormal_consumption_state'], 'ACTIVE')

    def test_invalid_inputs_reset_absence_without_false_absent(self):
        for change in ({'node_b_status': 'STALE'}, {'presence_valid': False},
                       {'valid': False}, {'classification_valid': False},
                       {'source': 'SIM_HIGH_60W'}, {'load_class': 'UNKNOWN'},
                       {'node_b_absence_ms': 'UNKNOWN'}):
            with self.subTest(change=change):
                self.setUp()
                for t in range(0, 30, 2):
                    self.send(t)
                self.assertEqual(self.send(30, **change)['fan_waste_state'], 'UNKNOWN')
                self.assertEqual(self.send(32)['fan_absence_seconds'], 0)

    def test_gap_restart_and_b_reboot_restart(self):
        for t in range(0, 30, 2):
            self.send(t)
        self.assertEqual(self.send(36)['fan_absence_seconds'], 0)
        self.assertEqual(self.send(38, node_b_boot_id='b-session-2')['fan_absence_seconds'], 0)

    def test_stale_watchdog_and_duplicate_do_not_refresh(self):
        self.send(0)
        self.now = 5
        duplicate = sample(load_class='FAN', classification_valid=True, classifier_model='fixture')
        self.assertIsNone(self.alerts.update(duplicate))
        self.now = 6.01
        data = self.alerts.expire()
        self.assertEqual(data['fan_waste_state'], 'UNKNOWN')
        self.assertEqual(data['abnormal_consumption_state'], 'UNKNOWN')
        self.assertEqual(data['node_a_status'], 'STALE')
        self.assertIsNone(self.alerts.expire())

    def test_fast_replay_cannot_satisfy_wall_time(self):
        for n in range(16):
            self.now = n / 100
            data = self.alerts.update(sample(uptime_ms=24000+n*2000, sequence=12+n,
                load_class='FAN', classification_valid=True, classifier_model='fixture',
                node_b_absence_ms=n*2000))
        self.assertEqual(data['fan_waste_state'], 'CLEAR')

    def test_presence_edge_seen_only_by_b_restarts_proof(self):
        for t in range(0, 30, 2):
            self.send(t)
        self.assertEqual(self.send(30, node_b_absence_ms=500)['fan_waste_state'], 'CLEAR')
        self.assertEqual(self.send(32, node_b_absence_ms=2500)['fan_absence_seconds'], 2.5)

    def test_no_classifier_never_fabricates_fan(self):
        data = self.alerts.update(sample())
        self.assertEqual(data['load_class'], 'UNKNOWN')
        self.assertEqual(data['transition_count'], 'UNKNOWN')
        self.assertEqual(data['fan_waste_state'], 'UNKNOWN')

    def test_old_mqtt_buffered_packet_is_not_restamped_as_fresh(self):
        data = self.send(0, gateway_rx_ts_ms=1799999993000)
        self.assertEqual(data['node_a_status'], 'STALE')
        self.assertEqual(data['abnormal_consumption_state'], 'UNKNOWN')
        self.assertEqual(data['gateway_rx_ts_ms'], 1799999993000)

    def test_fresh_usb_timestamp_is_preserved(self):
        data = self.send(0, gateway_rx_ts_ms=1799999999500)
        self.assertEqual(data['gateway_rx_ts_ms'], 1799999999500)
        self.assertEqual(data['abnormal_consumption_state'], 'ACTIVE')


if __name__ == '__main__':
    unittest.main()
