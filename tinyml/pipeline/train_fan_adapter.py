"""Fit and replay a session-split PZEM load classifier for the two-device demo."""

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from .feature_engineering import MAX_DT_MS, MIN_DT_MS, PERIOD_MS, STRIDE, WINDOW
from .paths import FAN_ADAPTER_ARTIFACTS, FAN_MODEL, ROOT
from .train_models import FILES, f32, load_data, make_windows, split_sessions

ADAPTER_FILES = (
    "adapter_no_load_01.csv", "phone_idle_01.csv", "phone_active_01.csv", "powerbank_charge_01.csv",
)
CLASSES = ("no_load", "adapter", "fan")
VERSION = "fan-adapter-v2"
LOW_W = 2.0
HIGH_W = 5.0
MIN_TRANSITIONS = 4


def transition_features(powers):
    """Count N/A changes strictly within the current window, skipping the dead band."""
    state = None
    changes = 0
    for power in powers:
        power = f32(power)
        if LOW_W <= power <= HIGH_W:
            continue
        new_state = power > HIGH_W
        if state is not None and state != new_state:
            changes += 1
        state = new_state
    return {"transition_count": changes}


def read_sessions(path):
    groups = defaultdict(list)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            groups[row["session_id"], row["channel_id"]].append(row)
    if not groups:
        raise ValueError(f"Empty CSV: {path}")
    return groups


def mean_f32(row):
    return f32(row["mean_power_w"])


def fit(windows, high_limit):
    reference = {name: [] for name in CLASSES}
    for row in windows:
        if row["split"] == "reference":
            reference[row["expected_class"]].append(mean_f32(row))
    bands = {name: [min(values), max(values)] for name, values in reference.items()}
    idle_max = bands["no_load"][1]
    adapter_min, adapter_max = bands["adapter"]
    fan_min, _ = bands["fan"]
    if not idle_max < adapter_min <= adapter_max < fan_min < high_limit:
        raise ValueError("Reference bands overlap or exceed the usable load range")
    gap = fan_min - adapter_max
    return dict(version=VERSION, feature="mean_power_w", window_samples=WINDOW, stride_samples=STRIDE,
                period_ms=PERIOD_MS, reference_bands_w=bands,
                no_load_max_w=f32((idle_max + adapter_min) / 2),
                adapter_max_w=f32(adapter_max + gap / 4),
                fan_min_w=f32(fan_min - gap / 4), high_power_limit_w=high_limit,
                enter_windows=2, clear_windows=2, comparison="mean_power_w > high_power_limit_w",
                transition_low_w=LOW_W, transition_high_w=HIGH_W, min_transitions=MIN_TRANSITIONS,
                transition_rule="N below low, A above high, skip other samples within window",
                transition_label="unnormal", transition_alarm_enter_windows=1)


def classify(mean, model):
    if mean <= model["no_load_max_w"]:
        return "no_load"
    if mean <= model["adapter_max_w"]:
        return "adapter"
    if mean < model["fan_min_w"]:
        return "unknown"
    if mean <= model["high_power_limit_w"]:
        return "fan"
    return "high_power"


def replay(windows, model):
    """Rapid switching opens immediately. High power and recovery require persistence."""
    prev = None
    for row in windows:
        key = row["session_id"], row["channel_id"]
        continuous = (prev is not None and prev[:3] == (*key, row["seq1"] - STRIDE)
                      and MIN_DT_MS <= row["t1_ms"] - prev[3] <= MAX_DT_MS)
        if not continuous:
            streak = 0
            active = False
        mean = mean_f32(row)
        base_class = classify(mean, model)
        switching = row["transition_count"] >= model["min_transitions"]
        predicted = "unnormal" if switching else base_class
        abnormal = switching or base_class == "high_power"
        streak = 0 if abnormal == active else streak + 1
        before = active
        if switching or streak == model["enter_windows" if abnormal else "clear_windows"]:
            active = abnormal
            streak = 0
        prev = (*key, row["seq1"], row["t1_ms"])
        yield dict(row, base_class=base_class, predicted_class=predicted, alarm_active=int(active),
                   alarm_started=int(active and not before), alarm_cleared=int(before and not active))


def run(root, out):
    sessions, fan_hashes = load_data(root / "data/raw/fan")
    roles = split_sessions(sessions)
    classes = {k: ("no_load" if rows[0]["scenario_id"] == "FAN_OFF" else "fan")
               for k, rows in sessions.items()}
    hashes = {f"data/raw/fan/{name}": fan_hashes[name] for name in FILES}
    for name in ADAPTER_FILES:
        path = root / "data/raw/adapter" / name
        groups = read_sessions(path)
        if sessions.keys() & groups.keys():
            raise ValueError(f"Repeated session in {path}")
        keys = sorted(groups, key=lambda key: groups[key][0]["received_at_utc"])
        # Keep the lower-power powerbank session in reference to cover that operating regime.
        # The earlier powerbank session and the later phone-active session are held out.
        reference = keys[-1] if name == "powerbank_charge_01.csv" else keys[0]
        for key in keys:
            roles[key] = "reference" if key == reference else "validation"
            classes[key] = "no_load" if name == "adapter_no_load_01.csv" else "adapter"
        sessions.update(groups)
        hashes[f"data/raw/adapter/{name}"] = hashlib.sha256(path.read_bytes()).hexdigest()
    interruption = root / "data/raw/interruption/charging_interruption_01.csv"
    groups = read_sessions(interruption)
    if sessions.keys() & groups.keys():
        raise ValueError("Interruption session overlaps train or validation")
    for key in groups:
        roles[key], classes[key] = "unreviewed_replay", ""
    sessions.update(groups)
    hashes["data/raw/interruption/charging_interruption_01.csv"] = hashlib.sha256(interruption.read_bytes()).hexdigest()

    windows = make_windows(sessions, roles, extra_features=transition_features)
    for row in windows:
        key = row["session_id"], row["channel_id"]
        row["expected_class"] = classes[key]
        row["source_label"] = sessions[key][0]["label"]
    # Preserve the calibrated upper limit for the fan demo when adding an adapter below it.
    calibration = root / FAN_MODEL.relative_to(ROOT)
    previous = json.loads(calibration.read_text(encoding="utf-8"))
    if previous["source_sha256"] != fan_hashes:
        raise ValueError("Fan data differs from the dataset used to calibrate the old high limit")
    model = fit(windows, f32(previous["effective_mean_limit_w"]))
    model["sessions"] = [dict(session_id=k[0], channel_id=k[1], split=roles[k], expected_class=classes[k],
                              source_label=sessions[k][0]["label"]) for k in sorted(roles)]
    model["source_sha256"] = hashes
    predictions = list(replay(windows, model))
    counts = Counter((r["split"], r["expected_class"], r["predicted_class"]) for r in predictions)
    summary = [dict(split=split, expected=expected, predicted=predicted, windows=n)
               for (split, expected, predicted), n in sorted(counts.items())]
    out.mkdir(parents=True, exist_ok=True)
    (out / "model.json").write_text(json.dumps(model, indent=2) + "\n", encoding="utf-8", newline="\n")
    for name, rows in (("predictions.csv", predictions), ("summary.csv", summary)):
        with (out / name).open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    for row in summary:
        print(row)
    return model, predictions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=FAN_ADAPTER_ARTIFACTS)
    args = parser.parse_args()
    run(ROOT, args.out)
