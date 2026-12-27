from fractions import Fraction as F
import json
import pytest
from filmcue.model import Project, Marker, Constraints
from filmcue.solver import Candidate, Segment, solve
from filmcue.storage import project_data, from_data


def test_no_desired_tempo_removes_preference_and_survives_save():
    p=Project(constraints=Constraints(initial_bpm=None))
    p.validate()
    assert from_data(project_data(p)).constraints.initial_bpm is None
    assert len(solve(p))==3


def test_desired_meter_and_mixed_setting_persist():
    p=Project()
    assert hasattr(p.constraints,'desired_meter')
    p.constraints.desired_meter=(6,8)
    p.constraints.allow_mixed_meter=True
    q=from_data(project_data(p))
    assert q.constraints.desired_meter==(6,8)
    assert q.constraints.allow_mixed_meter
    assert all(c.meter==(6,8) for c in solve(p))


def test_meter_methods_count_bars_and_grid_from_each_transition():
    import filmcue.solver as s
    assert hasattr(s,'MeterChange')
    c=Candidate('Mixed',(4,4),[Segment(F(0),F(0),F(120))],
        meters=[s.MeterChange(F(0),(4,4)),s.MeterChange(F(4),(7,8)),s.MeterChange(F(11),(3,4))])
    assert c.meter_at(F(4))==(7,8)
    assert c.bar_beat(F(19,2))==(3,5,F(2))
    assert c.bar_start(F(19,2))==F(15,2)
    assert c.bar_beat(F(11))==(4,1,F(0))
    assert c.nearest_grid('downbeat',F(21,4))==F(11)
    assert c.nearest_grid('beat',F(23,8))==F(11,2)


def test_real_mixed_meter_satisfies_locks_only_when_allowed():
    p=Project(frame_count=200,markers=[Marker(frame=48,target='downbeat',locked=True),Marker(frame=84,target='downbeat',locked=True)],
        constraints=Constraints(min_bpm=F(120),max_bpm=F(120),initial_bpm=F(120),tolerance_frames=F(0),meters=[(4,4),(3,4)]))
    assert not any(c.valid for c in solve(p))
    p.constraints.allow_mixed_meter=True
    c=solve(p)[0]
    assert c.valid
    assert [(e.beat,e.meter) for e in c.meters]==[(F(0),(4,4)),(F(4),(3,4))]
    assert all(e.seconds==0 for e in c.errors)


def test_pulse_fields_roundtrip_and_validation():
    p=Project(markers=[Marker()])
    assert hasattr(p.markers[0],'punch_pattern')
    p.markers[0].punch_mode='custom'
    p.markers[0].punch_pattern='1, 5/2'
    p.markers[0].punch_subdivisions=3
    assert from_data(project_data(p))==p
    p.markers[0].punch_bars=0
    with pytest.raises(ValueError):p.validate()


def effect_project(kind='ritardando',**kwargs):
    import filmcue.model as model
    assert hasattr(model,'TempoEffect')
    a=Marker(frame=48,label='Start',target='free');b=Marker(frame=96,label='Return',target='free')
    p=Project(frame_count=240,markers=[a,b],constraints=Constraints(initial_bpm=F(120),min_bpm=F(120),max_bpm=F(120),meters=[(4,4)]))
    p.tempo_effects=[model.TempoEffect(kind=kind,start_id=a.id,end_id=b.id,**kwargs)]
    return p


@pytest.mark.parametrize('kind,start,end',[('ritardando',120,60),('accelerando',60,120)])
def test_ramps_are_exact_monotone_step_events_and_resume(kind,start,end):
    p=effect_project(kind,start_bpm=F(start),end_bpm=F(end),resume_bpm=F(110))
    c=solve(p)[0]
    region=[s for s in c.segments if F(2)<=s.seconds<F(4)]
    assert len(region)>10
    assert region[0].bpm==start and region[-1].bpm==end
    assert all((b.bpm-a.bpm)*(end-start)>0 for a,b in zip(region,region[1:]))
    assert c.time_at(c.beat_at(F(4)))==4
    assert c.beat_at(F(4))-c.beat_at(F(2))==F(start+end,60)
    assert next(s for s in c.segments if s.seconds==4).bpm==110
    assert c.valid


def test_fermata_uses_finite_hold_span_then_returns_to_prior_tempo():
    p=effect_project('fermata',hold_beats=F(1))
    c=solve(p)[0]
    assert c.beat_at(F(4))-c.beat_at(F(2))==1
    assert next(s for s in c.segments if s.seconds==2).bpm==30
    assert next(s for s in c.segments if s.seconds==4).bpm==120
    assert all(s.bpm>0 for s in c.segments)


def test_effect_anchor_edit_updates_timing_and_final_locks_are_rechecked():
    p=effect_project('fermata',hold_beats=F(1))
    p.markers[1].target='downbeat';p.markers[1].locked=True
    c=solve(p)[0]
    assert not c.valid
    p.markers[1].frame=120
    c=solve(p)[0]
    assert c.beat_at(F(5))-c.beat_at(F(2))==1
    p.markers.pop()
    with pytest.raises(ValueError,match='endpoint'):p.validate()


def test_reversed_overlapping_and_impossible_fermata_rejected():
    p=effect_project('fermata')
    p.tempo_effects[0].start_id,p.tempo_effects[0].end_id=p.tempo_effects[0].end_id,p.tempo_effects[0].start_id
    with pytest.raises(ValueError,match='after'):p.validate()
    p=effect_project('fermata',hold_beats=F(1,1000))
    with pytest.raises(ValueError,match='MIDI'):solve(p)
    p=effect_project('accelerando',start_bpm=F(120),end_bpm=F(60))
    with pytest.raises(ValueError,match='higher'):p.validate()


def test_effects_and_selected_map_persist_and_musical_edits_invalidate():
    import filmcue.storage as storage
    p=effect_project('ritardando',end_bpm=F(60))
    assert hasattr(storage,'set_selected_map')
    c=solve(p)[0];storage.set_selected_map(p,c)
    payload=json.loads(json.dumps(project_data(p)))
    q=from_data(payload)
    restored=storage.selected_candidate(q)
    assert restored and restored.segments==c.segments
    assert q.tempo_effects==p.tempo_effects
    q.markers[0].notes='A different note';q.markers[0].punch=True
    assert storage.selected_candidate(q) is not None
    q.markers[0].frame+=1
    assert storage.selected_candidate(q) is None


def test_malformed_selected_map_and_partial_bar_change_are_refused():
    import filmcue.storage as storage
    import filmcue.solver as s
    assert hasattr(storage,'set_selected_map')
    c=Candidate('Bad',(4,4),[Segment(F(0),F(0),F(120))],meters=[s.MeterChange(F(0),(4,4)),s.MeterChange(F(3),(3,4))])
    with pytest.raises(ValueError,match='bar'):storage.set_selected_map(Project(),c)


def test_selected_map_can_be_cleared_and_cached_labels_stay_current():
    from filmcue import storage
    p=Project(markers=[Marker(label='Old')]);c=solve(p)[0]
    storage.set_selected_map(p,c)
    assert storage.selected_candidate(p).errors[0].label=='Old'
    p.markers[0].label='New'
    assert storage.selected_candidate(p).errors[0].label=='New'
    storage.set_selected_map(p,None)
    assert storage.selected_candidate(p) is None


def test_actual_midi_mixed_signature_ticks_and_independent_clock(tmp_path):
    from filmcue.exports import export_bundle
    import mido
    p=Project(frame_count=120,markers=[Marker(frame=48,target='downbeat',locked=True),Marker(frame=84,target='downbeat',locked=True)],
        constraints=Constraints(min_bpm=120,max_bpm=120,initial_bpm=120,tolerance_frames=0,meters=[(4,4),(3,4)],allow_mixed_meter=True))
    c=solve(p)[0];export_bundle(p,c,tmp_path/'mixed')
    raw=mido.MidiFile(tmp_path/'mixed'/'tempo_map.mid');tick=0;time=F(0);tempo=500000;meters=[];hits=[]
    for event in mido.merge_tracks(raw.tracks):
        tick+=event.time;time+=F(event.time*tempo,raw.ticks_per_beat*1_000_000)
        if event.type=='set_tempo':tempo=event.tempo
        if event.type=='time_signature':meters.append((tick,time,event.numerator,event.denominator))
        if event.type=='marker':hits.append(time)
    assert meters==[(0,F(0),4,4),(38400,F(2),3,4)]
    assert hits==[F(2),F(7,2)]


@pytest.mark.parametrize('kind',['ritardando','accelerando','fermata'])
def test_actual_midi_effect_values_and_end_resume(tmp_path,kind):
    from filmcue.exports import export_bundle,quantized_map
    import mido
    args={'start_bpm':F(120),'end_bpm':F(60)} if kind=='ritardando' else {'start_bpm':F(60),'end_bpm':F(120)}
    p=effect_project(kind,**args);c=solve(p)[0];q=quantized_map(c)
    report=export_bundle(p,c,tmp_path/kind)
    raw=mido.MidiFile(tmp_path/kind/'tempo_map.mid');tick=0;time=F(0);tempo=500000;actual=[]
    for event in mido.merge_tracks(raw.tracks):
        tick+=event.time;time+=F(event.time*tempo,raw.ticks_per_beat*1_000_000)
        if event.type=='set_tempo':
            tempo=event.tempo;actual.append((tick,time,tempo))
    assert actual==[(round(s.beat*9600),s.seconds,round(F(60_000_000)/s.bpm)) for s in q.segments]
    assert all(1<=tempo<=16_777_215 for _,_,tempo in actual)
    assert abs(actual[-1][1]-4)<F(1,1000)
    assert actual[-1][2]==500000
    assert report['effects'][0]['kind']==kind


def test_slow_fermata_marker_precision_is_reported_and_verified(tmp_path):
    from filmcue.exports import export_bundle
    p=effect_project('fermata',hold_beats=F(1,8))
    p.markers.append(Marker(frame=71,target='free',label='Inside hold'))
    report=export_bundle(p,solve(p)[0],tmp_path/'slow')
    assert report['max_marker_drift_ms']<=report['marker_precision_bound_ms']


def test_midi_tick_collision_and_noncontinuous_map_fail_clearly():
    from filmcue.exports import quantized_map
    c=Candidate('Collision',(4,4),[Segment(F(0),F(0),F(120)),Segment(F(1,100000),F(1,200000),F(100))])
    with pytest.raises(ValueError,match='tick'):quantized_map(c)
    c=Candidate('Broken',(4,4),[Segment(F(0),F(0),F(120)),Segment(F(4),F(3),F(100))])
    with pytest.raises(ValueError,match='continuous'):quantized_map(c)


def test_stale_generated_candidate_export_is_rejected(tmp_path):
    from filmcue.exports import export_bundle
    p=effect_project();c=solve(p)[0]
    p.markers[1].frame+=24
    with pytest.raises(ValueError,match='changed|stale'):export_bundle(p,c,tmp_path/'stale')
    assert not (tmp_path/'stale').exists()


def test_cannot_export_map_that_ignores_requested_effects(tmp_path):
    from filmcue.exports import export_bundle
    p=effect_project();c=Candidate('Unapplied',(4,4),[Segment(F(0),F(0),F(120))])
    with pytest.raises(ValueError,match='effect|generated'):export_bundle(p,c,tmp_path/'ignored')


def test_selected_map_tampering_is_not_hidden_by_cache():
    from filmcue import storage
    p=Project();storage.set_selected_map(p,solve(p)[0])
    assert storage.selected_candidate(p)
    p.selected_map['candidate']['segments'][0][2]='0'
    assert storage.selected_candidate(p) is None


def test_adjacent_effect_regions_share_endpoint_and_resume():
    from filmcue.model import TempoEffect
    p=effect_project('ritardando',start_bpm=F(120),end_bpm=F(60))
    p.markers.append(Marker(frame=144,target='free'))
    p.tempo_effects.append(TempoEffect(kind='accelerando',start_id=p.markers[1].id,end_id=p.markers[2].id,start_bpm=F(60),end_bpm=F(120),resume_bpm=F(90)))
    c=solve(p)[0]
    assert c.valid
    assert len([s for s in c.segments if s.seconds==4])==1
    assert c.tempo_at(F(4))==60 and c.tempo_at(F(6))==90
    p.tempo_effects[1].start_id=p.markers[0].id
    with pytest.raises(ValueError,match='overlap'):p.validate()


def test_zero_lock_tolerance_rechecked_after_fractional_midi_rounding(tmp_path):
    from filmcue.exports import export_bundle
    p=Project(frame_count=100,markers=[Marker(frame=47,target='beat',locked=True)],constraints=Constraints(min_bpm=120,max_bpm=F(5760,47),initial_bpm=F(5760,47),meters=[(4,4)],tolerance_frames=0))
    c=solve(p)[0]
    assert c.valid
    with pytest.raises(ValueError,match='rounding'):export_bundle(p,c,tmp_path/'rounded')


def test_oversized_save_cannot_replace_reopenable_project(tmp_path):
    from filmcue.storage import save_project,load_project
    path=tmp_path/'saved.filmcue';save_project(Project(),path);before=path.read_bytes()
    p=Project(markers=[Marker(notes='x'*10000,mood='x'*10000,subtext='x'*10000,intention='x'*10000,tension='x'*10000) for _ in range(110)])
    with pytest.raises(ValueError,match='5 MB'):save_project(p,path)
    assert path.read_bytes()==before
    assert load_project(path).title=='Untitled cue'


def test_cancel_during_long_effect_search_raises_without_partial_output():
    from filmcue.solver import Cancelled
    p=effect_project();calls=0
    def cancel():
        nonlocal calls
        calls+=1
        return calls>=9
    with pytest.raises(Cancelled):solve(p,cancel=cancel)


def test_total_effect_event_budget_is_bounded_before_search():
    from filmcue.model import TempoEffect
    p=Project(frame_count=50000)
    for i in range(9):
        a=Marker(frame=i*4800,target='free');b=Marker(frame=i*4800+2400,target='free')
        p.markers.extend([a,b]);p.tempo_effects.append(TempoEffect(start_id=a.id,end_id=b.id))
    with pytest.raises(ValueError,match='32768'):p.validate()


def test_ramp_return_and_mixed_meter_boundary_share_tick_with_valid_locks(tmp_path):
    from filmcue.model import TempoEffect
    from filmcue.exports import export_bundle,read_midi,quantized_map
    p=Project(frame_count=120,markers=[Marker(frame=0,target='downbeat',locked=True),Marker(frame=48,target='downbeat',locked=True),Marker(frame=84,target='downbeat',locked=True)],
        constraints=Constraints(min_bpm=120,max_bpm=120,initial_bpm=120,tolerance_frames=F(1,10),meters=[(4,4),(3,4)],allow_mixed_meter=True))
    p.tempo_effects=[TempoEffect(kind='ritardando',start_id=p.markers[0].id,end_id=p.markers[1].id,start_bpm=F(180),end_bpm=F(60),resume_bpm=F(120))]
    c=solve(p)[0]
    assert c.valid and len(c.meters)==2
    assert c.meters[1].beat==4 and c.time_at(F(4))==2
    assert all(e.seconds==0 for e in c.errors)
    report=export_bundle(p,c,tmp_path/'joint');actual=read_midi(tmp_path/'joint'/'tempo_map.mid');q=quantized_map(c)
    assert actual['meters'][1]==[q.time_at(F(4)),3,4]
    assert any(e['tick']==38400 and e['tempo']==500000 for e in actual['tempos'])
    assert report['max_effect_boundary_drift_ms']<1


def test_effect_metadata_is_escaped_in_report(tmp_path):
    from filmcue.exports import export_bundle
    p=effect_project();c=solve(p)[0]
    c.effects[0]['steps']='<script>bad()</script>'
    export_bundle(p,c,tmp_path/'escaped')
    assert '<script>' not in (tmp_path/'escaped'/'spotting_report.html').read_text('utf-8')
