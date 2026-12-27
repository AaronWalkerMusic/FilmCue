from fractions import Fraction as F
import json
import pytest
import mido
from filmcue.storage import save_project, load_project
from filmcue.exports import export_bundle, quantized_map, read_midi
from filmcue.model import Project, Marker, Constraints
from filmcue.timing import Rate
from filmcue.solver import solve, Candidate, Segment, evaluate

def test_save_reopen_all_fields_and_media_link(tmp_path):
    media=tmp_path/'local scene.mov';media.write_bytes(b'original')
    p=Project(title='Betrayal — cue 7',rate=Rate(30000,1001,True),frame_count=10000,source_start=107892,cue_start=300,media_path=str(media),markers=[Marker(frame=550,label='Door',mood='Warmth',subtext='Suspicion',notes='Leave room for dialogue',locked=True)])
    path=tmp_path/'test.filmcue';save_project(p,path);q=load_project(path)
    assert q==p
    assert media.read_bytes()==b'original'
    assert json.loads(path.read_text('utf-8'))['media_path']=='local scene.mov'

def test_failed_save_preserves_previous_bytes(tmp_path):
    path=tmp_path/'test.filmcue';p=Project();save_project(p,path);before=path.read_bytes()
    p.markers=[Marker(frame=-1)]
    with pytest.raises(ValueError):save_project(p,path)
    assert path.read_bytes()==before

@pytest.mark.parametrize('payload',['{oops','{"schema":999}','[]'])
def test_corrupt_or_future_project_is_rejected(tmp_path,payload):
    path=tmp_path/'bad.filmcue';path.write_text(payload)
    with pytest.raises(ValueError):load_project(path)

def test_midi_roundtrip_cue_origin_meter_marker_and_tempo(tmp_path):
    p=Project(rate=Rate(24000,1001),frame_count=24000,cue_start=240,source_start=86400,markers=[Marker(frame=240,label='Cue'),Marker(frame=1817,label='Révélation'),Marker(frame=23700,label='End')])
    c=solve(p)[0];folder=tmp_path/'export';report=export_bundle(p,c,folder)
    parsed=read_midi(folder/'tempo_map.mid')
    assert parsed['meters'][0][1:]==list(c.meter)
    assert parsed['markers'][0]['seconds']==0
    assert parsed['markers'][1]['text']=='Révélation'
    for got,m in zip(parsed['markers'],p.markers):
        assert abs(got['seconds']-p.time(m.frame))<F(1,5000)
    assert report['max_marker_drift_ms']<.2
    assert json.loads((folder/'markers.json').read_text('utf-8'))['source_start_timecode']=='01:00:00:00'
    assert (folder/'spotting_report.html').exists()
    assert mido.MidiFile(folder/'tempo_map.mid',charset='utf-8').ticks_per_beat==9600

def test_two_hour_drift_reimport_and_quantization_report(tmp_path):
    p=Project(rate=Rate(60000,1001,True),frame_count=432000,markers=[Marker(frame=431999,label='Two hour tail')])
    c=evaluate(Candidate('Test',(4,4),[Segment(F(0),F(0),F(1201234,10000))]),p)
    q=quantized_map(c)
    assert abs(q.time_at(F(14400))-c.time_at(F(14400)))<F(1,100)
    report=export_bundle(p,c,tmp_path/'long')
    assert report['max_marker_drift_ms']<.2
    assert report['end_tempo_drift_ms']<10

def test_blocked_export_and_existing_folder_preserved(tmp_path):
    p=Project(markers=[Marker(frame=1,locked=True)],constraints=Constraints(tolerance_frames=F(0)))
    with pytest.raises(ValueError):export_bundle(p,solve(p)[0],tmp_path/'bad')
    assert not (tmp_path/'bad').exists()
    folder=tmp_path/'existing';folder.mkdir();(folder/'keep').write_text('yes')
    with pytest.raises(FileExistsError):export_bundle(Project(),solve(Project())[0],folder)
    assert (folder/'keep').read_text()=='yes'

def test_report_escapes_untrusted_notes_and_csv_formula(tmp_path):
    p=Project(markers=[Marker(label='=DANGER()',notes='<script>alert(1)</script>')])
    export_bundle(p,solve(p)[0],tmp_path/'safe')
    assert '<script>' not in (tmp_path/'safe'/'spotting_report.html').read_text('utf-8')
    assert "'=DANGER()" in (tmp_path/'safe'/'markers.csv').read_text('utf-8-sig')

def test_export_cancellation_leaves_no_package(tmp_path):
    from filmcue.solver import Cancelled
    with pytest.raises(Cancelled):export_bundle(Project(),solve(Project())[0],tmp_path/'cancelled',cancel=lambda:True)
    assert not (tmp_path/'cancelled').exists()
