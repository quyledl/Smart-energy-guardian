"""Repository locations shared by the command-line entry points."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
FAN_DATA = RAW / "fan"
FAN_EXPERIMENT = ROOT / "experiments" / "fan_only"
REPORTS = FAN_EXPERIMENT / "reports"
FAN_MODEL = FAN_EXPERIMENT / "firmware" / "model.json"
FAN_ADAPTER_ARTIFACTS = ROOT / "artifacts" / "fan_adapter"
FIRMWARE = ROOT / "firmware"
DIST = ROOT / "dist"
