"""Stage 5 regression checks. Only the calibration replay uses measured outcomes."""

import csv
import tempfile
import unittest
from pathlib import Path

from pipeline.evaluate_models import evaluate_stream, evaluate_truth, load_inputs, load_intervals, run
from pipeline.paths import FAN_DATA as DATA, REPORTS

MODEL = REPORTS / "stage4_results" / "model.json"
SPEED3 = "20261123T164153572683Z", "1"


class EvaluationTests(unittest.TestCase):
    def test_frozen_validation_matches_saved_scores(self):
        with tempfile.TemporaryDirectory() as tmp:
            report, rows, alerts = run(MODEL, DATA, Path(tmp))
        with (MODEL.parent / "window_scores.csv").open(newline="") as stream:
            expected = {
                (r["session_id"], r["channel_id"], int(r["seq1"]), method):
                    (float(r[method]), int(r[f"{method}_flag"]))
                for r in csv.DictReader(stream) if r["split"] == "validation"
                for method in ("baseline", "one_class")
            }
        actual = {(r["session_id"], r["channel_id"], r["seq1"], r["method"]):
                  (r["score"], r["flag"]) for r in rows}
        self.assertEqual(len(rows), 1144)
        self.assertEqual(actual, expected)
        self.assertEqual(len(alerts), 2)
        for alert in alerts:
            self.assertEqual((alert["session_id"], alert["channel_id"]), SPEED3)
            self.assertEqual((alert["alert_seq"], alert["alert_ms"], alert["end_ms"]), (22, 44118, 54119))
            self.assertEqual(alert["end_reason"], "cleared")
        self.assertIsNone(report["reviewed_truth"])

    def test_active_alert_resets_on_gap_and_waits_for_new_window(self):
        model, sessions = load_inputs(MODEL, DATA, independent=False)
        # Remove one real sample in memory after the alarm starts.
        samples = [r for r in sessions[SPEED3] if int(r["sequence"]) != 23]
        rows, alerts = evaluate_stream(model, {SPEED3: samples}, "validation")
        self.assertEqual(len(alerts), 2)
        for alert in alerts:
            self.assertEqual((alert["alert_seq"], alert["end_ms"], alert["end_reason"]),
                             (22, 44118, "end_or_gap"))
        for method in ("baseline", "one_class"):
            first = next(r for r in rows if r["method"] == method and r["seq1"] > 22)
            self.assertEqual((first["seq1"], first["alarm_active"], first["elapsed_ms"]), (31, 0, 0))

    def test_rejects_original_and_renamed_development_csv(self):
        with self.assertRaisesRegex(ValueError, "Development CSV"):
            load_inputs(MODEL, DATA, independent=True)
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original = DATA / "fan_speed3_01.csv"
            target = directory / "renamed.csv"
            target.write_bytes(original.read_bytes())
            with self.assertRaisesRegex(ValueError, "Development CSV"):
                load_inputs(MODEL, directory, independent=True)
            with target.open("ab") as stream:
                stream.write(b"\n")
            with self.assertRaisesRegex(ValueError, "Development session"):
                load_inputs(MODEL, directory, independent=True)

    def test_reviewed_metrics_with_hand_calculated_timestamp_fixture(self):
        # Test fixture only. No sensor records or field labels are generated.
        key = "test-fixture", "1"
        intervals = {key: [
            dict(start=0, end=3000, label="normal", scenario="normal"),
            dict(start=3000, end=6500, label="abnormal", scenario="event"),
            dict(start=9000, end=10000, label="abnormal", scenario="no_ready_window"),
        ]}
        rows = [dict(method="baseline", session_id=key[0], channel_id=key[1],
                     t1_ms=t, flag=flag, elapsed_ms=2000 if t else 0)
                for t, flag in [(0, 0), (2000, 1), (4000, 0), (6000, 1), (8000, 1)]]
        alerts = [dict(method="baseline", session_id=key[0], channel_id=key[1], alert_ms=t)
                  for t in (2000, 6000, 8000)]
        report = evaluate_truth(intervals, rows, alerts)
        baseline = report["baseline"]
        self.assertEqual(baseline["window_confusion"], {"TN": 1, "FP": 1, "FN": 1, "TP": 1})
        self.assertEqual([baseline[k] for k in ("precision", "recall", "f1", "fpr", "fnr")], [0.5]*5)
        self.assertEqual(baseline["unreviewed_windows"], 1)
        self.assertEqual(baseline["reviewed_normal_ready_seconds"], 3)
        self.assertEqual(baseline["false_alert_starts_per_normal_hour"], 1200)
        self.assertEqual(baseline["alert_starts_in_unknown"], 1)
        self.assertEqual((baseline["event_recall"], baseline["median_detection_latency_s"]), (0.5, 3))
        self.assertFalse(baseline["event_details"][1]["has_ready_window"])
        self.assertIsNone(report["one_class"]["precision"])

    def test_rejects_overlapping_reviewed_intervals(self):
        _, sessions = load_inputs(MODEL, DATA, independent=False)
        start = int(sessions[SPEED3][0]["timestamp_ms"])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "annotations.csv"
            sid, channel = SPEED3
            p.write_text(
                "session_id,channel_id,start_ms,end_ms,label,scenario\n"
                f"{sid},{channel},{start},{start+5000},normal,steady\n"
                f"{sid},{channel},{start+4000},{start+7000},normal,steady\n",
                encoding="utf-8",
            )
            with self.assertRaisesRegex(ValueError, "Overlapping annotations"):
                load_intervals(p, sessions)


if __name__ == "__main__":
    unittest.main()
