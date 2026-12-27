"""Create the original-scene manual-lock example without replacing any file."""
from pathlib import Path
import sys
from fractions import Fraction as F
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from filmcue.model import Project,Marker,Constraints,MusicPosition,ManualOverride
from filmcue.storage import save_project,set_selected_map
from filmcue.solver import solve

def main():
    output=ROOT/'demo'/'Manual Overrides.filmcue'
    if output.exists():raise SystemExit('Manual example already exists; no bytes changed.')
    start=Marker(frame=0,label='Cue starts',priority='critical',target='downbeat',locked=True,mood='Unease',subtext='Suspicion')
    a=Marker(frame=48,label='Locked 90 BPM starts',priority='critical',target='downbeat',locked=True,mood='Fear',subtext='Being followed')
    b=Marker(frame=96,label='Return to solver control',target='free',mood='Wonder',subtext='A hidden truth')
    c=Marker(frame=144,label='Next required downbeat',priority='critical',target='downbeat',locked=True,mood='Joy',subtext='Relief')
    p=Project(title='Manual Overrides - hold the middle, fit both sides',frame_count=1440,
        source_start=86400,media_path=str(ROOT/'demo'/'arrival_24.mp4'),markers=[start,a,b,c],
        # The 90 BPM lock ends at beat 7. The final beat needs 150 BPM to
        # land on frame 144, so this example permits that 60 BPM jump.
        constraints=Constraints(initial_bpm=120,max_jump=60,meters=[(4,4)],tolerance_frames=F(1,10)))
    p.manual_overrides=[ManualOverride(name='Four-four throughout',tempo_mode='auto',meter_mode='lock',meter=(4,4)),
        ManualOverride(name='Hold 90 between hits',bpm=F(90),start=MusicPosition(kind='hit',marker_id=a.id),end=MusicPosition(kind='hit',marker_id=b.id))]
    candidates=solve(p)
    if not all(c.valid for c in candidates):raise RuntimeError([c.warnings for c in candidates])
    set_selected_map(p,candidates[0]);save_project(p,output)
    for candidate in candidates:
        print(candidate.name,[(str(s.seconds),str(s.bpm)) for s in candidate.segments])
    print(output)

if __name__=='__main__':main()
