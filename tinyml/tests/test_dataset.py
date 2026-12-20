"""Check byte-level data provenance after a Git checkout."""

import csv
import hashlib
import unittest

from pipeline.paths import ROOT


class DatasetTests(unittest.TestCase):
    def test_file_manifest(self):
        manifest = ROOT / "docs/dataset_review/file_manifest.csv"
        with manifest.open(encoding="utf-8-sig", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertTrue(rows)
        for row in rows:
            with self.subTest(path=row["path"]):
                source = ROOT / row["path"]
                self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), row["sha256"])
