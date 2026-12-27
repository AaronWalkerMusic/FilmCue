"""Build a local .app on the Mac; no developer account or distribution signing."""
from pathlib import Path
from datetime import datetime
import hashlib
import json
import platform
import subprocess
import sys


def main():
    if sys.platform != 'darwin':
        raise SystemExit('A Mac .app must be built on the Mac. Use the developer handoff there.')
    root = Path(__file__).resolve().parents[1]
    if sys.prefix == sys.base_prefix:
        raise SystemExit('Use the kit environment: bash "Build Mac App.command"')
    output = root / 'mac-builds' / datetime.now().strftime('%Y%m%d-%H%M%S')
    output.mkdir(parents=True, exist_ok=False)
    command = [sys.executable, '-m', 'PyInstaller', '--windowed', '--onedir', '--name', 'Film Cue',
        '--osx-bundle-identifier', 'com.soundandsignalmedia.filmcue', '--target-arch', platform.machine(),
        '--distpath', str(output / 'dist'), '--workpath', str(output / 'work'), '--specpath', str(output),
        '--add-data', str(root / 'demo') + ':demo',
        '--exclude-module', 'PySide6.QtWebEngineCore', '--exclude-module', 'PySide6.QtWebEngineWidgets',
        '--exclude-module', 'PySide6.QtQml', '--exclude-module', 'PySide6.QtQuick',
        '--exclude-module', 'PySide6.QtPdf', '--exclude-module', 'PySide6.QtPdfWidgets',
        str(root / 'run_filmcue.py')]
    with (output / 'build.log').open('w') as log:
        subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, check=True)
    app = output / 'dist/Film Cue.app'
    assert (app / 'Contents/MacOS/Film Cue').is_file()
    assert (app / 'Contents/Resources/demo/The Arrival.filmcue').is_file()
    identity = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted((root / 'filmcue').glob('*.py'))}
    identity['run_filmcue.py'] = hashlib.sha256((root / 'run_filmcue.py').read_bytes()).hexdigest()
    (output / 'BUILD_RECEIPT.json').write_text(json.dumps({'app': str(app),
        'architecture': platform.machine(), 'source_hashes': identity,
        'distribution_signed': False, 'notarized': False}, indent=2) + '\n')
    print('Built local developer app: ' + str(app))
    print('Open it to check video, clicks, visual cues and exports on this Mac.')


if __name__ == '__main__':
    main()
