"""Reference features for Smart Energy Guardian, stage 3. Python standard library."""

from collections import deque
from math import isfinite, sqrt
from statistics import fmean, pstdev


FEATURES = ("mean_power_w", "std_power_w")
WINDOW = 8
STRIDE = 1
PERIOD_MS = 2000
MIN_DT_MS = 1500
MAX_DT_MS = 2500
SCALE_FLOOR_W = 0.1


class PowerWindow:
    """One chronological stream. Create a new instance for each session/channel."""

    def __init__(self, size=WINDOW, stride=STRIDE):
        if size < 2 or stride < 1:
            raise ValueError("size must be >= 2 and stride >= 1")
        self.size = size
        self.stride = stride
        self.samples = deque(maxlen=size)
        self.reset()

    def reset(self):
        self.samples.clear()
        self.count = 0

    def push(self, t_ms, sequence, power_w, valid):
        """Return one causal feature row or None. Input times are integer ms."""
        if (not valid or power_w is None or not isfinite(power_w) or power_w < 0
                or t_ms is None or sequence is None or t_ms < 0 or sequence < 0):
            self.reset()
            return None
        if self.samples:
            prev_t, prev_seq, _ = self.samples[-1]
            if t_ms <= prev_t or sequence <= prev_seq:
                self.reset()
                return None
            if sequence != prev_seq + 1 or not MIN_DT_MS <= t_ms - prev_t <= MAX_DT_MS:
                self.reset()

        self.samples.append((t_ms, sequence, power_w))
        self.count += 1
        if self.count < self.size or (self.count - self.size) % self.stride:
            return None

        # Two passes avoid subtracting nearly equal values in E[P^2] - E[P]^2.
        mean = sum(p for _, _, p in self.samples) / self.size
        variance = sum((p - mean) ** 2 for _, _, p in self.samples) / self.size
        start_t, start_seq, _ = self.samples[0]
        return dict(t0_ms=start_t, t1_ms=t_ms, seq0=start_seq, seq1=sequence,
                    mean_power_w=mean, std_power_w=sqrt(variance))


def fit_reference_profiles(reference_windows):
    """Estimate a center and scale per feature for each known reference mode."""
    groups = {}
    for row in reference_windows:
        if row["split"] != "reference":
            raise ValueError("Only reference windows may be used for fitting")
        groups.setdefault(row["scenario_id"], []).append(row)
    if not groups:
        raise ValueError("Empty reference set")
    profiles = {}
    for mode, rows in sorted(groups.items()):
        columns = [[row[k] for row in rows] for k in FEATURES]
        std = [pstdev(column) for column in columns]
        profiles[mode] = dict(
            n_reference_windows=len(rows),
            center_w=[fmean(column) for column in columns],
            raw_scale_w=std,
            inv_scale_per_w=[1.0 / max(s, SCALE_FLOOR_W) for s in std],
        )
    return profiles


def normalize(features, profile):
    """The caller tries each stored profile. No true operating mode is needed."""
    if len(features) != len(FEATURES):
        raise ValueError("Expected mean_power_w and std_power_w, in that order")
    return [(x - center) * inv for x, center, inv in
            zip(features, profile["center_w"], profile["inv_scale_per_w"])]
