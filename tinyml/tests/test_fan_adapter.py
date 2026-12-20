"""Transition counter and combined alarm tests, independent of hardware."""

import json
import unittest
from itertools import product

from pipeline.paths import FAN_ADAPTER_ARTIFACTS
from pipeline.train_fan_adapter import replay, transition_features


class FanAdapterTests(unittest.TestCase):
    def test_all_eight_sample_state_patterns(self):
        for window in product((0, 3, 20), repeat=8):
            definite = [value for value in window if value != 3]
            expected = sum(left != right for left, right in zip(definite, definite[1:]))
            self.assertEqual(transition_features(window)["transition_count"], expected, window)

    def test_boundaries(self):
        for window, count in [
            ([2, 5, 3, 5, 2, 4, 5, 2], 0),
            ([0, 2, 5, 6, 3, 1, 5, 6], 3),
            ([20, 0, 2, 5, 20, 0, 0, 20], 4),
        ]:
            self.assertEqual(transition_features(window)["transition_count"], count)

    def test_alarm_edges_and_gap(self):
        model = json.loads((FAN_ADAPTER_ARTIFACTS / "model.json").read_text())
        cases = [(7, 3, 12), (8, 4, 12), (9, 5, 12), (10, 0, 12), (11, 0, 12),
                 (12, 0, 50), (13, 0, 50), (14, 7, 50), (23, 0, 12)]
        rows = [dict(session_id="unit", channel_id="1", t1_ms=seq*2000, seq1=seq,
                     transition_count=count, mean_power_w=mean) for seq, count, mean in cases]
        results = list(replay(rows, model))
        self.assertEqual([r["seq1"] for r in results if r["alarm_started"]], [8, 13])
        self.assertEqual([r["seq1"] for r in results if r["alarm_cleared"]], [11])
        self.assertEqual([r["seq1"] for r in results if r["predicted_class"] == "unnormal"], [8, 9, 14])
        self.assertFalse(results[-1]["alarm_active"])
