"""Read-only platform smoke check; no playback, host calls, or visible windows."""
from pathlib import Path
import importlib.metadata
import json
import os
import platform
import sys
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication
from PySide6.QtMultimedia import QMediaPlayer, QSoundEffect
import av
import mido
from filmcue.paths import resource_root

app = QApplication.instance() or QApplication([])
assets = resource_root(ROOT / 'filmcue/app.py', frozen=False) / 'demo'
with av.open(str(assets / 'arrival_24.mp4')) as movie:
    frame = next(movie.decode(video=0))
    assert (frame.width, frame.height) == (640, 360)
for name in ['click_downbeat.wav', 'click_group.wav', 'click_beat.wav', 'click_subdivision.wav']:
    with wave.open(str(assets / name)) as click:
        assert click.getnframes() > 0
print(json.dumps({'result': 'PASS', 'platform': platform.platform(), 'architecture': platform.machine(),
    'python': platform.python_version(), 'qt_widgets_multimedia_import': True,
    'demo_video_decode': True, 'click_files_read': True, 'audio_playback_tested': False,
    'versions': {name: importlib.metadata.version(name) for name in
        ['PySide6-Essentials', 'PySide6-Addons', 'av', 'mido', 'pyinstaller']}}, indent=2))
