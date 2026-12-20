import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
A = ROOT / 'iot/firmware/node_a'
B = ROOT / 'iot/firmware/node_b'


class FirmwareSourceTests(unittest.TestCase):
    def test_model_implementation_and_constants_are_unchanged_from_supplied_archive(self):
        manifest = json.loads((ROOT / 'iot/firmware/SOURCE_IMPORT.json').read_text(encoding='utf-8'))
        imported = {entry['path']: entry['imported_sha256'] for entry in manifest['archives'][0]['files']}
        for name in ('include/anomaly_detector.h', 'src/anomaly_detector.cpp', 'src/model_data.h', 'model.json'):
            path = A / 'main/tinyml' / name
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), imported[path.relative_to(ROOT).as_posix()])

    def test_all_nine_training_source_hashes_match_model_manifest(self):
        model = json.loads((A / 'main/tinyml/model.json').read_text(encoding='utf-8'))
        self.assertEqual(model['version'], 'fan-adapter-v2')
        self.assertEqual(model['min_transitions'], 3)
        self.assertEqual(len(model['source_sha256']), 9)
        for name, expected in model['source_sha256'].items():
            paths = list((A / 'datasets').rglob(Path(name).name))
            self.assertEqual(len(paths), 1)
            self.assertEqual(hashlib.sha256(paths[0].read_bytes()).hexdigest(), expected)

    def test_both_boards_keep_identical_wire_protocol(self):
        self.assertEqual((A / 'main/seg_b_protocol.h').read_bytes(), (B / 'main/seg_b_protocol.h').read_bytes())
        self.assertIn('SEG_B_PACKET_SIZE 44U', (A / 'main/seg_b_protocol.h').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
