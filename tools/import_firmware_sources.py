"""Import source files from the two supplied archives, never build outputs or binaries."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import shutil
from datetime import datetime, timezone
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--node-a', type=Path, required=True)
    parser.add_argument('--node-b', type=Path, required=True)
    args = parser.parse_args()
    sources = [(args.node_a, 'smart-energy-guardian-idf-node-a', 'node_a'),
               (args.node_b, 'smart-energy-guardian-node-b', 'node_b')]
    for source, prefix, target in sources:
        if not source.is_file():
            parser.error('Missing archive: ' + str(source))
    backup = ROOT / 'backups' / ('before_schema2_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    backup.mkdir(parents=True)
    for folder in ('iot', 'coreiot', 'dashboard', 'test', 'tools'):
        shutil.copytree(ROOT / folder, backup / folder,
                        ignore=shutil.ignore_patterns('__pycache__', '*.exe'))
    if (ROOT / 'README.md').exists():
        shutil.copy2(ROOT / 'README.md', backup / 'README.md')
    manifest = {'backup': backup.relative_to(ROOT).as_posix(), 'archives': []}
    for source, prefix, target in sources:
        imported = []
        with zipfile.ZipFile(source) as archive:
            for info in archive.infolist():
                parts = PurePosixPath(info.filename).parts
                if info.is_dir() or not parts or parts[0] != prefix or '..' in parts:
                    continue
                relative = PurePosixPath(*parts[1:])
                top_level = relative.as_posix() in ('CMakeLists.txt', 'sdkconfig', 'sdkconfig.defaults',
                                                    'dependencies.lock', 'README.md')
                source_file = (relative.parts[0] in ('main', 'datasets') and
                               relative.suffix.lower() in ('.c', '.h', '.cpp', '.py', '.md', '.json', '.yml', '.csv', '.txt'))
                if not (top_level or source_file) or relative.name == 'espnow_keys.h':
                    continue
                if info.file_size > 2_000_000:
                    raise ValueError('Unexpected large source: ' + info.filename)
                destination = (ROOT / 'iot/firmware' / target / relative).resolve()
                destination.relative_to(ROOT / 'iot/firmware' / target)
                data = archive.read(info)
                # Some supplied text files have CRCRLF; normalize line endings only.
                if relative.suffix.lower() != '.csv':
                    data = re.sub(rb'\r+\n', b'\n', data)
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(data)
                imported.append(dict(path=destination.relative_to(ROOT).as_posix(),
                                     imported_sha256=hashlib.sha256(data).hexdigest()))
        manifest['archives'].append(dict(name=source.name, sha256=hashlib.sha256(source.read_bytes()).hexdigest(), files=imported))
    # The v2 archive supplies rpc_handler.c. Keep only that USB reader in firmware.
    for name in ('serial_rpc.c', 'serial_rpc.h'):
        old = ROOT / 'iot/firmware/node_a/main' / name
        if old.exists():
            old.unlink()
    (ROOT / 'iot/firmware/SOURCE_IMPORT.json').write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print('Backup:', manifest['backup'])
    print('Imported:', [(entry['name'], len(entry['files'])) for entry in manifest['archives']])


if __name__ == '__main__':
    main()
