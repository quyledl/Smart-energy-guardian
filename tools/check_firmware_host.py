"""Build/run firmware C logic on the host; not an ESP-IDF or hardware build."""
import argparse
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--node-a-zip', type=Path, default=ROOT.parent / 'smart-energy-guardian-idf-node-a.zip')
    args = parser.parse_args()
    build = ROOT / 'test/.build'
    build.mkdir(exist_ok=True)
    # Use the exact cJSON dependency provided in the archive, including its license header.
    with zipfile.ZipFile(args.node_a_zip) as archive:
        for name in ('cJSON.c', 'cJSON.h'):
            matches = [p for p in archive.namelist() if p.endswith('/cJSON/' + name) and '/managed_components/' in p]
            if len(matches) != 1:
                raise ValueError('Expected one supplied ' + name)
            (build / name).write_bytes(archive.read(matches[0]))
    executable = build / 'firmware_host.exe'
    subprocess.run(['gcc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-pedantic',
        '-I' + str(ROOT / 'test/support'), '-I' + str(build),
        str(ROOT / 'test/firmware_host.c'), str(build / 'cJSON.c'), '-lm', '-o', str(executable)], check=True)
    subprocess.run([str(executable)], check=True)
    tinyml = ROOT / 'iot/firmware/node_a/main/tinyml'
    options = ['g++', '-std=c++11', '-O2', '-Wall', '-Wextra', '-Werror', '-pedantic', '-fno-fast-math',
               '-I' + str(tinyml / 'include'), '-I' + str(tinyml)]
    smoke = build / 'detector_smoke.exe'
    subprocess.run(options + [str(tinyml / 'src/anomaly_detector.cpp'), str(tinyml / 'ai_bridge.cpp'),
                             str(ROOT / 'test/detector_smoke.cpp'), '-o', str(smoke)], check=True)
    subprocess.run([str(smoke)], check=True)
    replay = build / 'model_replay.exe'
    subprocess.run(options + [str(tinyml / 'src/anomaly_detector.cpp'), str(ROOT / 'test/model_replay.cpp'),
                             '-o', str(replay)], check=True)
    subprocess.run([str(replay), str(tinyml / 'tests/golden_replay.csv')], check=True)


if __name__ == '__main__':
    main()
