"""Create a portable, source-only Mac developer handoff. Never overwrite one."""
from pathlib import Path
import argparse
import hashlib
import json
import re
import zipfile


def build_handoff(root, destination):
    root, destination = Path(root).resolve(), Path(destination).resolve()
    if destination.exists():
        raise FileExistsError('Handoff already exists; choose a new output path.')
    content = {}
    for folder, patterns in {'filmcue': ['*.py'], 'tests': ['*.py'], 'tools': ['*.py'],
                             'demo': ['*'], 'mac': ['*']}.items():
        for pattern in patterns:
            for path in sorted((root / folder).glob(pattern)):
                if path.is_file():
                    if not path.resolve().is_relative_to(root):
                        raise ValueError('Source link leaves the project: ' + str(path))
                    content[path.relative_to(root).as_posix()] = path.read_bytes()
    for name in ['run_filmcue.py', 'pytest.ini', 'THIRD_PARTY_NOTICES.md']:
        content[name] = (root / name).read_bytes()
    review_root = root / 'reviews'
    if not (review_root / 'fixtures').is_dir():
        review_root = root.parent / 'review_snapshot'
    for path in sorted(review_root.glob('test_*.py')):
        content['reviews/' + path.name] = path.read_bytes()
    for name in ['review_offset_audio_2997.mov', 'review_offset_audio_2997.json']:
        path = review_root / 'fixtures' / name
        content['reviews/fixtures/' + name] = path.read_bytes()
    license_path = root / 'LICENSE.txt'
    if not license_path.exists():
        license_path = root / 'public-release/legal/FILM_CUE_LICENSE.txt'
    content['LICENSE.txt'] = license_path.read_bytes()
    content['START_ON_MAC.md'] = (root / 'mac/START_ON_MAC.md').read_bytes()
    for name, action in [('Setup Mac.command', 'setup'), ('Run Film Cue.command', 'run'),
                         ('Build Mac App.command', 'build'), ('Check Mac.command', 'check')]:
        content[name] = ("#!/bin/bash\nset -euo pipefail\ncd -- \"$(dirname -- \"$0\")\"\n"
            "if [ -x .venv-mac/bin/python ]; then\n  interpreter=.venv-mac/bin/python\nelse\n"
            "  interpreter=''\n  for candidate in python3.14 python3.15 python3.13 python3.12 python3; do\n"
            "    if command -v \"$candidate\" >/dev/null 2>&1 && \"$candidate\" -c 'import sys; raise SystemExit(not ((3,12) <= sys.version_info[:2] < (3,16)))' 2>/dev/null; then\n"
            "      interpreter=\"$candidate\"; break\n    fi\n  done\n"
            "  if [ -z \"$interpreter\" ]; then\n    echo 'Install Python 3.14 from python.org, then run this command again. See START_ON_MAC.md.'\n    exit 1\n  fi\nfi\n"
            f'exec "$interpreter" mac/manage.py {action}\n').encode('utf-8')
    version = re.search(r"^VERSION='([^']+)'", (root / 'filmcue/app.py').read_text('utf-8'), re.M).group(1)
    manifest = {'product': 'Film Cue Mac developer handoff', 'application_version': version,
        'mac_runtime_tested': False, 'minimum_macos': '14.0', 'architectures': ['arm64', 'x86_64'],
        'files': {name: hashlib.sha256(data).hexdigest() for name, data in sorted(content.items())}}
    content['HANDOFF_MANIFEST.json'] = (json.dumps(manifest, indent=2) + '\n').encode('utf-8')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(content.items()):
            item = zipfile.ZipInfo('FilmCue-Mac-Developer/' + name)
            item.create_system = 3
            item.external_attr = (0o100755 if name.endswith('.command') else 0o100644) << 16
            item.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(item, data)
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    manifest = build_handoff(Path(__file__).resolve().parents[1], args.output)
    print(json.dumps({'output': str(args.output.resolve()), 'files': len(manifest['files']),
        'sha256': hashlib.sha256(args.output.read_bytes()).hexdigest(), 'mac_runtime_tested': False}, indent=2))
