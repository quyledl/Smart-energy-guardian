"""Evaluate the frozen stage-4 detectors on development validation or new sessions."""
import argparse
import csv
import hashlib
import json
from bisect import bisect_right
from collections import defaultdict
from pathlib import Path
from statistics import median

from .feature_engineering import FEATURES, MAX_DT_MS, MIN_DT_MS, PERIOD_MS, STRIDE, WINDOW
from .paths import FAN_DATA, REPORTS
from .train_models import METHODS, make_windows, scores

ENTER = 2
CLEAR = 2


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def load_inputs(model_path, directory, independent):
    model = json.loads(model_path.read_text(encoding="utf-8"))
    contract = (model["feature_order"], model["stride"], model["window_samples"],
                model["nominal_period_ms"], model["min_dt_ms"], model["max_dt_ms"], model["sd_ddof"])
    if contract != (list(FEATURES), STRIDE, WINDOW, PERIOD_MS, MIN_DT_MS, MAX_DT_MS, 0):
        raise ValueError("Feature contract differs from the current extractor")
    if model["version"] != "pzem-fan-stage4-v1" or model["comparison"] != "score > threshold":
        raise ValueError("Unsupported model version or threshold convention")
    manifest = {(r["session_id"], r["channel_id"]): r["split"] for r in model["sessions"]}
    used_ids = {sid for sid, channel in manifest}
    sources = model["source_sha256"]
    paths = sorted(directory.glob("*.csv")) if independent else [directory / name for name in sources]
    sessions = defaultdict(list)
    for path in paths:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if independent and digest in sources.values():
            raise ValueError(f"Development CSV supplied as test: {path.name}")
        if not independent and digest != sources[path.name]:
            raise ValueError(f"Source differs from the calibration data: {path.name}")
        for row in read_csv(path):
            key = row["session_id"], row["channel_id"]
            if independent and key[0] in used_ids:
                raise ValueError(f"Development session supplied as test: {key}")
            if not independent and manifest[key] != "validation":
                continue
            row.setdefault("scenario_id", "unknown")
            sessions[key].append(row)
    if not sessions:
        raise ValueError("No sessions to evaluate")
    return model, sessions


def evaluate_stream(model, sessions, role):
    windows = make_windows(sessions, dict.fromkeys(sessions, role))
    decisions, events = [], []
    for method in METHODS:
        prev = active = None
        high = low = 0
        for w in windows:
            key = w["session_id"], w["channel_id"]
            continuous = (prev is not None and prev[:2] == key and w["seq1"] == prev[2] + 1
                          and MIN_DT_MS <= w["t1_ms"] - prev[3] <= MAX_DT_MS)
            if not continuous:
                active = None
                high = low = 0
            score = scores(model["profiles"], [w[f] for f in FEATURES])[method]
            flag = score > model["thresholds"][method]
            high = high + 1 if flag else 0
            low = 0 if flag else low + 1
            if active is None and high == ENTER:
                active = dict(method=method, session_id=key[0], channel_id=key[1],
                              scenario_id=w["scenario_id"], alert_seq=w["seq1"],
                              alert_ms=w["t1_ms"], end_ms=w["t1_ms"], end_reason="end_or_gap")
                events.append(active)
            elif active is not None and low == CLEAR:
                active.update(end_ms=w["t1_ms"], end_reason="cleared")
                active = None
            if active is not None:
                active["end_ms"] = w["t1_ms"]
            decisions.append(dict(method=method, session_id=key[0], channel_id=key[1],
                                  scenario_id=w["scenario_id"], seq1=w["seq1"], t1_ms=w["t1_ms"],
                                  score=score, flag=int(flag), alarm_active=int(active is not None),
                                  elapsed_ms=w["t1_ms"] - prev[3] if continuous else 0))
            prev = (*key, w["seq1"], w["t1_ms"])
    return decisions, events


def summarize(rows, events):
    result = []
    for method in METHODS:
        subset = [r for r in rows if r["method"] == method]
        for mode in [None, *sorted({r["scenario_id"] for r in subset})]:
            group = [r for r in subset if mode is None or r["scenario_id"] == mode]
            n, flags = len(group), sum(r["flag"] for r in group)
            exposure = sum(r["elapsed_ms"] for r in group) / 1000
            count = sum(e["method"] == method and (mode is None or e["scenario_id"] == mode) for e in events)
            result.append(dict(method=method, scenario=mode or "ALL", n_windows=n, flagged=flags,
                               flagged_fraction=flags/n if n else None, ready_seconds=exposure,
                               alert_starts=count, alert_starts_per_hour=count*3600/exposure if exposure else None))
    return result


def load_intervals(path, sessions):
    """Explicit reviewed intervals [start_ms, end_ms). Uncovered time is unknown."""
    intervals = defaultdict(list)
    bounds = {}
    for key, samples in sessions.items():
        times = [int(r["timestamp_ms"]) for r in samples if r["timestamp_ms"].isdigit()]
        if times:
            bounds[key] = min(times), max(times) + 1
    for line, row in enumerate(read_csv(path), 2):
        key = row["session_id"], row["channel_id"]
        a, b = int(row["start_ms"]), int(row["end_ms"])
        if key not in bounds or not bounds[key][0] <= a < b <= bounds[key][1]:
            raise ValueError(f"Invalid annotation range at line {line}")
        if row["label"] not in {"normal","abnormal"} or not row["scenario"].strip():
            raise ValueError(f"Invalid annotation label/scenario at line {line}")
        intervals[key].append(dict(start=a, end=b, label=row["label"], scenario=row["scenario"]))
    for parts in intervals.values():
        parts.sort(key=lambda r:r["start"])
        if any(a["end"] > b["start"] for a,b in zip(parts,parts[1:])):
            raise ValueError("Overlapping annotations in one stream")
    return intervals


def evaluate_truth(intervals, rows, events):
    starts = {key:[p["start"] for p in parts] for key,parts in intervals.items()}
    def locate(key, t):
        i = bisect_right(starts.get(key, []), t) - 1
        if i >= 0 and t < intervals[key][i]["end"]:
            return intervals[key][i]
        return None

    def ratio(a,b):
        return a/b if b else None

    result = {}
    for method in METHODS:
        tn = fp = fn = tp = unknown = false_alerts = unknown_alerts = duplicates = 0
        normal_ms = 0
        matched = {}
        observed = set()
        for r in rows:
            if r["method"] != method:
                continue
            key = r["session_id"],r["channel_id"]
            # Intersect ready time with reviewed intervals; omit gaps and unknown time.
            right = r["t1_ms"]
            left = right - r["elapsed_ms"]
            parts = intervals.get(key, [])
            i = max(0, bisect_right(starts.get(key, []), left) - 1)
            while i < len(parts) and parts[i]["start"] < right:
                part = parts[i]
                if part["label"] == "normal":
                    normal_ms += max(0, min(right, part["end"]) - max(left, part["start"]))
                i += 1
            p = locate(key,r["t1_ms"])
            if p is None:
                unknown += 1
                continue
            observed.add((*key,p["start"]))
            positive = p["label"] == "abnormal"
            if positive:
                tp += r["flag"]
                fn += 1-r["flag"]
            else:
                fp += r["flag"]
                tn += 1-r["flag"]
        for e in events:
            if e["method"] != method:
                continue
            key = e["session_id"], e["channel_id"]
            p = locate(key,e["alert_ms"])
            if p is None:
                unknown_alerts += 1
            elif p["label"] == "normal":
                false_alerts += 1
            elif (*key,p["start"]) in matched:
                duplicates += 1
            else:
                matched[*key,p["start"]] = (e["alert_ms"]-p["start"])/1000
        faults = []
        for key,parts in intervals.items():
            for p in parts:
                if p["label"] == "abnormal":
                    ident = (*key,p["start"])
                    faults.append(dict(session_id=key[0], channel_id=key[1], **p,
                                       has_ready_window=ident in observed, latency_s=matched.get(ident)))
        delays = list(matched.values())
        result[method] = dict(
            window_confusion={"TN":tn,"FP":fp,"FN":fn,"TP":tp}, unreviewed_windows=unknown,
            precision=ratio(tp,tp+fp), recall=ratio(tp,tp+fn), f1=ratio(2*tp,2*tp+fp+fn),
            fpr=ratio(fp,fp+tn), fnr=ratio(fn,tp+fn),
            annotated_events=len(faults), detected_events=len(delays), missed_events=len(faults)-len(delays),
            event_recall=ratio(len(delays),len(faults)), median_detection_latency_s=median(delays) if delays else None,
            reviewed_normal_ready_seconds=normal_ms/1000,
            false_alert_starts_per_normal_hour=ratio(false_alerts*3600000, normal_ms),
            alert_starts_in_normal=false_alerts, alert_starts_in_unknown=unknown_alerts,
            repeat_alerts_in_same_event=duplicates, event_details=faults)
    return result


def run(model_path, data_dir, out_dir, independent=False, truth=None):
    if truth and not independent:
        raise ValueError("Use independent test sessions with a reviewed annotation file")
    model, sessions = load_inputs(model_path, data_dir, independent)
    role = "independent_test" if independent else "calibration_validation"
    rows, events = evaluate_stream(model, sessions, role)
    summary = summarize(rows, events)
    report = dict(split=role, model_sha256=hashlib.sha256(model_path.read_bytes()).hexdigest(),
                  thresholds=model["thresholds"], consecutive_high_to_enter=ENTER,
                  consecutive_low_to_clear=CLEAR, sessions=len(sessions),
                  source_label_counts={}, summary=summary, reviewed_truth=None)
    for samples in sessions.values():
        for sample in samples:
            label = sample.get("label") or "unspecified"
            report["source_label_counts"][label] = report["source_label_counts"].get(label,0)+1
    if truth is not None:
        report["reviewed_truth"] = evaluate_truth(load_intervals(truth,sessions),rows,events)
    out_dir.mkdir(parents=True,exist_ok=True)
    (out_dir/"evaluation.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n",encoding="utf-8", newline="\n")
    write_csv(out_dir/"alerts.csv",["method","session_id","channel_id","scenario_id","alert_seq",
                                   "alert_ms","end_ms","end_reason"],events)
    write_csv(out_dir/"decisions.csv",["method","session_id","channel_id","scenario_id","seq1","t1_ms",
                                      "score","flag","alarm_active","elapsed_ms"],rows)
    return report,rows,events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=REPORTS / "stage4_results/model.json")
    parser.add_argument("--data",type=Path,default=FAN_DATA,help="original calibration data")
    parser.add_argument("--test-data",type=Path,help="directory of new raw PZEM CSVs only")
    parser.add_argument("--truth",type=Path,help="optional reviewed annotation CSV for test sessions")
    parser.add_argument("--out",type=Path)
    args = parser.parse_args()
    test = args.test_data is not None
    directory = args.test_data if test else args.data
    out = args.out or REPORTS / ("stage5_test_results" if test else "stage5_results")
    report,_,_ = run(args.model,directory,out,test,args.truth)
    print("Split:",report["split"],"| Sessions:",report["sessions"])
    for s in report["summary"]:
        if s["scenario"] == "ALL":
            print(s["method"],"| flagged:",s["flagged"],"/",s["n_windows"],
                  "| alerts:",s["alert_starts"],"| ready seconds:",round(s["ready_seconds"],3))
    print("Output:",out)


if __name__ == "__main__":
    main()
