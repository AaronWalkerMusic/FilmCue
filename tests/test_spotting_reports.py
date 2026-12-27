from dataclasses import asdict
from fractions import Fraction as F
import copy
import csv
import json
import pytest
from filmcue import exports
from filmcue.model import Project, Marker, Constraints, ManualOverride, MusicPosition, TempoEffect
from filmcue.solver import Candidate, Segment, MeterChange, evaluate, solve, Cancelled
from filmcue.storage import set_selected_map
from filmcue.timing import Rate


def data(folder, name='markers.json'):
    return json.loads((folder/name).read_text('utf-8'))


def spotting(p, folder, **kwargs):
    assert hasattr(exports, 'export_spotting_bundle'), 'Independent spotting export is missing'
    return exports.export_spotting_bundle(p, folder, **kwargs)


@pytest.mark.parametrize('map_state', ['none', 'blocked', 'selected'])
def test_spotting_omits_musical_claims_for_every_map_state(tmp_path, map_state):
    m=Marker(frame=241, id='hit', label='Door', locked=True, notes='Leave silence')
    p=Project(rate=Rate(24000,1001), frame_count=1000, cue_start=240,
              source_start=86400, markers=[m])
    if map_state=='blocked':
        p.constraints.tolerance_frames=0
        assert not evaluate(Candidate('Blocked',(4,4),[Segment(F(0),F(0),F(120))]),p).valid
        p.manual_overrides=[ManualOverride(name='A',bpm=F(90)),ManualOverride(name='B',bpm=F(120))]
    elif map_state=='selected':
        m.locked=False
        set_selected_map(p, evaluate(Candidate('Valid',(4,4),[Segment(F(0),F(0),F(120))]),p))
    before=copy.deepcopy(p)
    folder=tmp_path/map_state
    report=spotting(p,folder)
    assert p==before
    assert report['export_kind']=='spotting_only'
    assert report['musical_placement_included'] is False and report['midi_included'] is False
    assert not list(folder.glob('*.mid'))
    row=data(folder)['markers'][0]
    assert row['frame']==241 and row['timecode']=='01:00:10:01'
    assert row['cue_seconds_exact']=='1001/24000'
    assert row['source_frame_exact']=='86641'
    assert all(row[k]==v for k,v in asdict(m).items())
    assert not {'bar','aligned_quarter_note','error_frames','midi_grid_error_frames'} & row.keys()
    assert data(folder,'project_snapshot.json')['selected_map']==p.selected_map
    page=(folder/'spotting_report.html').read_text('utf-8')
    assert 'Musical placement not included' in page and 'No MIDI' in page
    assert 'Leave silence' in page
    with (folder/'markers.csv').open(encoding='utf-8-sig',newline='') as f:
        csvrow=next(csv.DictReader(f))
    assert 'aligned_quarter_note' not in csvrow and csvrow['cue_seconds_exact']=='1001/24000'


@pytest.mark.parametrize('field,value', [('frame',-1),('locked','yes'),('notes',None)])
def test_spotting_rejects_invalid_data_without_creating_output(tmp_path,field,value):
    p=Project(markers=[Marker()]);setattr(p.markers[0],field,value)
    with pytest.raises(ValueError):spotting(p,tmp_path/'bad')
    assert list(tmp_path.iterdir())==[]


def test_spotting_escapes_html_and_formula_cells_preserves_json(tmp_path):
    p=Project(title='<title>',markers=[Marker(label='  =DANGER()',notes='<script>bad()</script>',
           mood='+mood',subtext='@subtext',intention='-intent',tension='\tenergy')])
    folder=tmp_path/'safe';spotting(p,folder)
    page=(folder/'spotting_report.html').read_text('utf-8')
    assert '<script>' not in page and '&lt;script&gt;' in page and '&lt;title&gt;' in page
    with (folder/'markers.csv').open(encoding='utf-8-sig',newline='') as f:row=next(csv.DictReader(f))
    assert all(row[k].startswith("'") for k in ('label','mood','subtext','intention','tension'))
    assert data(folder)['markers'][0]['label']=='  =DANGER()'


@pytest.mark.parametrize('kind',['spotting','midi'])
@pytest.mark.parametrize('mode',['existing','cancel_before','cancel_staged','race'])
def test_exports_preserve_destinations_and_clean_owned_staging(tmp_path,kind,mode):
    p=Project();c=evaluate(Candidate('Valid',(4,4),[Segment(F(0),F(0),F(120))]),p)
    folder=tmp_path/'result'
    if mode=='existing':folder.mkdir();(folder/'keep').write_text('untouched')
    def cancel():
        if mode=='cancel_before':return True
        if list(tmp_path.glob('.filmcue-export-*')):
            if mode=='race':
                folder.mkdir(exist_ok=True);(folder/'keep').write_text('untouched')
            return mode=='cancel_staged'
        return False
    error=Cancelled if mode.startswith('cancel') else FileExistsError
    with pytest.raises(error):
        if kind=='spotting':spotting(p,folder,cancel=cancel)
        else:exports.export_bundle(p,c,folder,cancel=cancel)
    assert not list(tmp_path.glob('.filmcue-export-*'))
    if mode in ('existing','race'):assert (folder/'keep').read_text()=='untouched'
    else:assert not folder.exists()


def test_valid_report_uses_actual_fractional_denominator_beats_and_rich_notes(tmp_path):
    p=Project(frame_count=480,markers=[Marker(frame=57,id='reveal',target='subdivision',
        category='Reveal',locked=True,tension='Rising',mood='Warm',subtext='Doubt',intention='Undercut',notes='Hold')],
        constraints=Constraints(allow_mixed_meter=True,tolerance_frames=0),
        manual_overrides=[ManualOverride(name='A <section>',start=MusicPosition(kind='frame',frame=48),
           end=MusicPosition(kind='bar',bar=3,beat=F(3,2)),tempo_mode='lock',bpm=F(120))])
    c=Candidate('Mixed',(4,4),[Segment(F(0),F(0),F(120))],
        meters=[MeterChange(F(0),(4,4)),MeterChange(F(4),(7,8))])
    folder=tmp_path/'rich';exports.export_bundle(p,c,folder)
    row=data(folder)['markers'][0]
    assert row['actual_quarter_note']=='19/4'
    assert row['bar']==2 and row['denominator_beat']=='5/2' and row['meter']==[7,8]
    with (folder/'markers.csv').open(encoding='utf-8-sig',newline='') as f:csvrow=next(csv.DictReader(f))
    assert csvrow['bar']=='2' and csvrow['denominator_beat']=='5/2'
    page=(folder/'spotting_report.html').read_text('utf-8')
    for text in ('Tension / energy','Required lock','Category','Reveal','Rising','Bar 2, beat 5/2','A &lt;section&gt;','00:00:02:00','00:00:03:21','Bar 3, beat 3/2'):
        assert text in page
    manual=data(folder)['manual_overrides'][0]
    assert manual['start_position']['source_frame_exact']=='48'
    assert manual['end_position']['source_frame_exact']=='93'
    assert manual['end_position']['source_timecode_exact'] is True


def test_manual_fractional_frame_boundary_is_explicit_not_exact_timecode(tmp_path):
    p=Project(rate=Rate(24000,1001),frame_count=1000,cue_start=240,source_start=86400,
        manual_overrides=[ManualOverride(name='Fractional boundary',
            end=MusicPosition(kind='bar',bar=2,beat=F(3,2)),bpm=F(120))])
    c=Candidate('Exact rational',(4,4),[Segment(F(0),F(0),F(120))])
    folder=tmp_path/'fractional';exports.export_bundle(p,c,folder)
    end=data(folder)['manual_overrides'][0]['end_position']
    assert end['cue_seconds_exact']=='9/4'
    assert end['file_frame_exact']=='294240/1001'
    assert end['source_frame_exact']=='86780640/1001'
    assert end['source_timecode']=='01:00:12:06' and end['source_timecode_exact'] is False
    page=(folder/'spotting_report.html').read_text('utf-8')
    assert 'nearest frame; approximate' in page


def test_ramp_report_collapses_samples_but_json_retains_exact_event_data(tmp_path):
    a=Marker(frame=48,id='start',target='free');b=Marker(frame=96,id='end',target='free')
    p=Project(frame_count=240,markers=[a,b],tempo_effects=[TempoEffect(start_id=a.id,end_id=b.id,
        start_bpm=F(120),end_bpm=F(60),resume_bpm=F(120))],
        constraints=Constraints(min_bpm=120,max_bpm=120,initial_bpm=120,meters=[(4,4)]))
    c=solve(p)[0];folder=tmp_path/'ramp';exports.export_bundle(p,c,folder)
    raw=data(folder)
    assert len(raw['tempo_events'])>100
    assert all(isinstance(e[k],str) for e in raw['tempo_events'] for k in ('beat','seconds','bpm'))
    page=(folder/'spotting_report.html').read_text('utf-8')
    assert page.count('<tr>')<35
    assert 'exact events in MIDI/JSON' in page and 'ritardando' in page


def test_manual_section_csv_contains_resolved_source_and_music_endpoints(tmp_path):
    p=Project(frame_count=480,manual_overrides=[ManualOverride(name='=Section()',
        end=MusicPosition(kind='bar',bar=2,beat=F(3,2)),bpm=F(120))])
    c=Candidate('Exact',(4,4),[Segment(F(0),F(0),F(120))])
    folder=tmp_path/'manual';exports.export_bundle(p,c,folder)
    assert (folder/'manual_sections.csv').exists(), 'Manual section endpoints missing from CSV handoff'
    with (folder/'manual_sections.csv').open(encoding='utf-8-sig',newline='') as f:row=next(csv.DictReader(f))
    assert row['name']=="'=Section()"
    assert row['start_source_timecode']=='00:00:00:00'
    assert row['end_source_timecode']=='00:00:02:06'
    assert row['end_bar']=='2' and row['end_denominator_beat']=='3/2'
    assert row['end_source_timecode_exact']=='True'


def test_region_data_is_shared_exact_and_excludes_ramp_samples():
    from filmcue import reporting
    assert hasattr(reporting,'tempo_regions'), 'Shared meaningful region data is missing'
    a=Marker(frame=48,id='start',target='free');b=Marker(frame=96,id='end',target='free')
    p=Project(frame_count=240,markers=[a,b],tempo_effects=[TempoEffect(start_id=a.id,end_id=b.id,
        start_bpm=F(120),end_bpm=F(60),resume_bpm=F(120))],
        constraints=Constraints(min_bpm=120,max_bpm=120,initial_bpm=120,meters=[(4,4)]))
    c=solve(p)[0]
    regions=reporting.tempo_regions(p,c)
    assert [(r['kind'],r['start_seconds'],r['end_seconds']) for r in regions]==[
        ('constant','0','2'),('ritardando','2','4'),('constant','4','10')]
    assert regions[1]['start_bpm']=='120' and regions[1]['end_bpm']=='60'
    assert regions[1]['resume_bpm']=='120' and regions[1]['sample_count']==192


@pytest.mark.parametrize('kind',['spotting','midi'])
def test_write_failure_cleans_staging_without_touching_source(tmp_path,monkeypatch,kind):
    from pathlib import Path
    p=Project();before=copy.deepcopy(p);c=Candidate('Valid',(4,4),[Segment(F(0),F(0),F(120))])
    real=Path.write_text
    def fail_snapshot(path,*args,**kwargs):
        if path.name=='project_snapshot.json':raise OSError('Synthetic disk failure')
        return real(path,*args,**kwargs)
    monkeypatch.setattr(Path,'write_text',fail_snapshot)
    with pytest.raises(OSError,match='Synthetic disk failure'):
        if kind=='spotting':spotting(p,tmp_path/'failed')
        else:exports.export_bundle(p,c,tmp_path/'failed')
    assert p==before and list(tmp_path.iterdir())==[]


def test_spotting_does_not_relax_a_blocked_midi_export(tmp_path):
    p=Project(markers=[Marker(frame=1,locked=True)],constraints=Constraints(tolerance_frames=0))
    c=Candidate('Blocked',(4,4),[Segment(F(0),F(0),F(120))])
    spotting(p,tmp_path/'spotting')
    with pytest.raises(ValueError,match='Export blocked'):exports.export_bundle(p,c,tmp_path/'midi')
    assert not (tmp_path/'midi').exists()


def test_actual_picture_position_is_distinct_from_nearest_grid(tmp_path):
    p=Project(markers=[Marker(frame=5,target='beat')])
    c=Candidate('Picture versus grid',(4,4),[Segment(F(0),F(0),F(120))])
    folder=tmp_path/'distinct';exports.export_bundle(p,c,folder)
    row=data(folder)['markers'][0]
    assert row['actual_quarter_note']=='5/12'
    assert row['denominator_beat']=='17/12' and row['aligned_quarter_note']=='0'
    assert row['error_frames_exact']=='-5'


def test_spotting_drop_frame_source_origin_and_pre_cue_marker_are_exact(tmp_path):
    p=Project(rate=Rate(30000,1001,True),frame_count=1000,cue_start=300,source_start=107892,
        markers=[Marker(frame=299,id='before'),Marker(frame=301,id='after')])
    folder=tmp_path/'drop';spotting(p,folder)
    raw=data(folder)
    assert raw['cue_source_timecode']=='01:00:10;00'
    assert raw['drop_frame'] is True and raw['frame_rate']=='30000/1001'
    before,after=raw['markers']
    assert before['cue_seconds_exact']=='-1001/30000'
    assert after['cue_seconds_exact']=='1001/30000' and after['timecode']=='01:00:10;01'
    assert before['source_frame_exact']=='108191' and after['source_frame_exact']=='108193'
    assert not any('bar' in row for row in raw['markers'])
