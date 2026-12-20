"""Train the stage-4 fan power baseline and one-class model with standard Python."""

import argparse
import csv
import hashlib
import json
import math
import struct
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from .feature_engineering import (
    FEATURES, MAX_DT_MS, MIN_DT_MS, PERIOD_MS, SCALE_FLOOR_W, STRIDE, WINDOW,
    PowerWindow, fit_reference_profiles,
)
from .paths import FAN_DATA, REPORTS

FILES = ["fan_off_01.csv"] + [f"fan_speed{i}_01.csv" for i in (1, 2, 3)]
METHODS = ("baseline", "one_class")
Q = 0.99


def load_data(directory):
    sessions = defaultdict(list)
    digests = {}
    for name in FILES:
        path = directory / name
        digests[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                key = (row["session_id"], row["channel_id"])
                sessions[key].append(row)
    return sessions, digests


def split_sessions(sessions):
    by_mode = defaultdict(list)
    bounds = {}
    for key, rows in sessions.items():
        modes = {r["scenario_id"] for r in rows}
        if len(modes) != 1 or any(r["label"] != "normal" for r in rows):
            raise ValueError(f"{key}: expected a single mode and source label normal")
        times = [datetime.fromisoformat(r["received_at_utc"]) for r in rows]
        bounds[key] = (min(times), max(times))
        by_mode[modes.pop()].append(key)
    if set(by_mode) != {"FAN_OFF", "FAN_SPEED_1", "FAN_SPEED_2", "FAN_SPEED_3"}:
        raise ValueError("Expected OFF and all three fan speeds")
    roles = {}
    for mode, keys in by_mode.items():
        if len(keys) != 2:
            raise ValueError(f"{mode}: this experiment expects two sessions per mode")
        first, second = sorted(keys, key=lambda k: bounds[k][0])
        roles[first], roles[second] = "reference", "validation"
    end_train = max(bounds[k][1] for k in roles if roles[k] == "reference")
    start_val = min(bounds[k][0] for k in roles if roles[k] == "validation")
    if end_train >= start_val:
        raise ValueError("Reference and validation time ranges overlap")
    return roles


def parse_sample(row):
    try:
        t, seq = int(row["timestamp_ms"]), int(row["sequence"])
        power = float(row["power_w"])
    except (TypeError, ValueError):
        return None
    if row["valid"] != "1" or t < 0 or seq < 0 or not math.isfinite(power) or power < 0:
        return None
    return t, seq, power


def make_windows(sessions, roles, *, extra_features=None):
    windows = []
    for (sid, channel), rows in sessions.items():
        buffer = PowerWindow()
        for row in rows:
            sample = parse_sample(row)
            if sample is None:
                buffer.reset()
                continue
            features = buffer.push(*sample, valid=True)
            if features is not None:
                if extra_features is not None:
                    features.update(extra_features([power for _, _, power in buffer.samples]))
                windows.append(dict(split=roles[sid, channel], session_id=sid, channel_id=channel,
                                    scenario_id=row["scenario_id"], **features))
    return windows


def fit_parameters(reference):
    profiles = fit_reference_profiles(reference)  # rejects validation rows
    powers = defaultdict(list)
    for row in reference:
        powers[row["scenario_id"]].append(row[FEATURES[0]])
    if len(profiles) != 4:
        raise ValueError("Each reference mode must produce at least one window")
    return {mode: dict(band_w=[min(powers[mode]), max(powers[mode])],
                       center=profile["center_w"], inv_scale=profile["inv_scale_per_w"])
            for mode, profile in profiles.items()}


def f32(value):
    return struct.unpack("<f", struct.pack("<f", value))[0]


def compact_parameters(parameters):
    return {mode: {key: [f32(x) for x in values] for key, values in profile.items()}
            for mode, profile in parameters.items()}


def scores(parameters, features, *, binary32=True):
    """Score a feature pair against every mode. No scenario label at inference."""
    cast = f32 if binary32 else float
    mean, std = map(cast, features)
    if not all(math.isfinite(x) and x >= 0 for x in (mean, std)):
        raise ValueError("Expected two finite, nonnegative power features")
    baseline = one_class = math.inf
    for p in parameters.values():
        low, high = p["band_w"]
        gap = max(cast(low - mean), 0.0, cast(mean - high))
        z0 = cast(cast(mean - p["center"][0]) * p["inv_scale"][0])
        z1 = cast(cast(std - p["center"][1]) * p["inv_scale"][1])
        squared = cast(cast(z0 * z0) + cast(z1 * z1))
        baseline, one_class = min(baseline, gap), min(one_class, squared)
    return dict(baseline=baseline, one_class=one_class)


def score_windows(parameters, windows, *, binary32=True):
    return [dict(row, **scores(parameters, [row[k] for k in FEATURES], binary32=binary32))
            for row in windows]


def calibrate(scored, q=Q):
    if not 0 < q <= 1:
        raise ValueError("Expected quantile in (0,1]")
    validation = [row for row in scored if row["split"] == "validation"]
    if not validation:
        raise ValueError("Validation windows required")
    index = math.ceil(q * len(validation)) - 1
    return {m: sorted(r[m] for r in validation)[index] for m in METHODS}


def build_artifact(params, thresholds, roles, digests):
    return dict(version="pzem-fan-stage4-v1", status="development_calibration",
                feature_version="pzem-fan-features-v1", feature_order=list(FEATURES),
                window_samples=WINDOW, stride=STRIDE, nominal_period_ms=PERIOD_MS,
                min_dt_ms=MIN_DT_MS, max_dt_ms=MAX_DT_MS, sd_ddof=0, scale_floor_w=SCALE_FLOOR_W,
                profile_order=sorted(params), profiles=params,
                score_definitions={"baseline": "min_k max(L_k-mean,0,mean-U_k) [W]",
                                   "one_class": "min_k sum_j ((x_j-center_kj)*inv_scale_kj)^2 [unitless]"},
                thresholds=thresholds, comparison="score > threshold",
                calibration={"split":"validation","quantile":Q,"method":"nearest_rank","unit":"window"},
                arithmetic="binary32 parameters, features, intermediate scores and thresholds; no FMA",
                sessions=[dict(session_id=k[0], channel_id=k[1], split=roles[k]) for k in sorted(roles)],
                source_sha256=digests)


def save_results(directory, artifact, scored):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "model.json"
    # Stage 5 records the SHA-256 of this file. Keep it identical on Linux and Windows.
    path.write_text(json.dumps(artifact, indent=2, allow_nan=False) + "\n", encoding="utf-8", newline="\n")
    rows = [dict(row, **{f"{m}_flag":int(row[m] > artifact["thresholds"][m]) for m in METHODS})
            for row in scored]
    with (directory / "window_scores.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    return path


def verify_export(directory):
    artifact = json.loads((directory / "model.json").read_text(encoding="utf-8"))
    if artifact["feature_order"] != list(FEATURES):
        raise ValueError("Unexpected feature order")
    count = 0
    with (directory / "window_scores.csv").open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            result = scores(artifact["profiles"], [float(row[k]) for k in artifact["feature_order"]])
            for m in METHODS:
                decision = result[m] > artifact["thresholds"][m]
                if result[m] != float(row[m]) or decision != bool(int(row[f"{m}_flag"])):
                    raise ValueError(f"Replay mismatch: {row['session_id']}, {row['seq1']}, {m}")
            count += 1
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=FAN_DATA)
    parser.add_argument("--out", type=Path, default=REPORTS / "stage4_results")
    args = parser.parse_args()
    sessions, digests = load_data(args.data)
    roles = split_sessions(sessions)
    windows = make_windows(sessions, roles)
    params = compact_parameters(fit_parameters([r for r in windows if r["split"] == "reference"]))
    scored = score_windows(params, windows)
    thresholds = calibrate(scored)
    artifact = build_artifact(params, thresholds, roles, digests)
    save_results(args.out, artifact, scored)
    print("Windows:", dict(Counter(r["split"] for r in scored)))
    print("Validation thresholds:", thresholds)
    print("Verified exported windows:", verify_export(args.out))


if __name__ == "__main__":
    main()
