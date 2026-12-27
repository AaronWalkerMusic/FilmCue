"""Mac-only setup and launch, confined to this developer kit's environment."""
from pathlib import Path
import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
import sysconfig
import venv

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / '.venv-mac'
PYTHON = ENV / 'bin/python'


def validate_machine():
    if sys.platform != 'darwin':
        raise SystemExit('Run this developer kit on your Mac. It does not install Apple tools on Windows.')
    if not (3, 12) <= sys.version_info[:2] < (3, 16) or sysconfig.get_config_var('Py_GIL_DISABLED'):
        raise SystemExit('Use standard Python 3.12–3.15; Python 3.14 from python.org is recommended.')
    if int(platform.mac_ver()[0].split('.')[0]) < 14:
        raise SystemExit('This pinned Qt/PyAV build needs macOS 14 or newer.')
    if platform.machine() not in ('arm64', 'x86_64'):
        raise SystemExit('This kit supports Apple Silicon and Intel Macs.')


def verify_initial_files():
    path = ROOT / 'HANDOFF_MANIFEST.json'
    if not path.exists():
        return
    for name, expected in json.loads(path.read_text('utf-8'))['files'].items():
        file = (ROOT / name).resolve()
        if not file.is_relative_to(ROOT) or not file.is_file():
            raise SystemExit('Handoff is incomplete: ' + name)
        if hashlib.sha256(file.read_bytes()).hexdigest() != expected:
            raise SystemExit('Handoff file changed before first setup: ' + name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['setup', 'run', 'check', 'test', 'build'])
    args = parser.parse_args()
    validate_machine()
    if args.action == 'setup':
        if not ENV.exists():
            verify_initial_files()
            venv.EnvBuilder(with_pip=True).create(ENV)
        if not PYTHON.is_file():
            raise SystemExit('.venv-mac is incomplete. Preserve it for diagnosis and use a fresh extracted kit.')
        subprocess.run([str(PYTHON), '-m', 'pip', 'install', '--only-binary=:all:', '--require-hashes',
                        '-r', str(ROOT / 'mac/requirements-macos.txt')], cwd=ROOT, check=True)
        subprocess.run([str(PYTHON), '-m', 'pip', 'check'], cwd=ROOT, check=True)
        subprocess.run([str(PYTHON), str(ROOT / 'mac/check_environment.py')], cwd=ROOT, check=True)
        print('Setup complete. Run: bash "Run Film Cue.command"')
        return
    if not PYTHON.is_file():
        raise SystemExit('Run Setup Mac.command first.')
    if args.action == 'run':
        os.execv(str(PYTHON), [str(PYTHON), str(ROOT / 'run_filmcue.py'), '--demo'])
    commands = {'check': [str(ROOT / 'mac/check_environment.py')],
                'test': ['-m', 'pytest', '-q'], 'build': [str(ROOT / 'tools/build_macos.py')]}
    subprocess.run([str(PYTHON), *commands[args.action]], cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
