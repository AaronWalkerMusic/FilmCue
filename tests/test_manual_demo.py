from pathlib import Path
from fractions import Fraction as F
from filmcue.storage import load_project,selected_candidate
from filmcue.exports import export_bundle

def test_shipped_manual_example_fits_and_exports_with_disclosed_rounding(tmp_path):
    p=load_project(Path(__file__).resolve().parents[1]/'demo'/'Manual Overrides.filmcue')
    c=selected_candidate(p)
    assert c and c.valid
    assert [c.tempo_at(F(t)) for t in (1,3,5)]==[120,90,150]
    assert all(e.seconds==0 for e in c.errors)
    report=export_bundle(p,c,tmp_path/'manual-demo')
    assert report['max_manual_tempo_rounding_bpm']<.001
    assert report['max_manual_boundary_rounding_ms']<.01
    assert len({m.mood for m in p.markers})==4
