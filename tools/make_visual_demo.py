"""Add an optional visual-cues project without modifying the baseline demo/media."""
from pathlib import Path
import hashlib,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from filmcue.storage import load_project,save_project

root=Path(__file__).resolve().parents[1]
target=root/'demo'/'Visual Cues.filmcue'
if target.exists():raise SystemExit('Visual demo already exists; no files changed.')
project=load_project(root/'demo'/'The Arrival.filmcue')
project.title='The Arrival · visual cues'
project.media_fingerprint=hashlib.sha256(Path(project.media_path).read_bytes()).hexdigest()
for marker in project.markers:
    marker.streamer=True;marker.punch=True;marker.streamer_width=2;marker.punch_size=20
    marker.cue_color='#ffcc00' if marker.priority=='critical' else '#75e6ce'
save_project(project,target)
print(target)
