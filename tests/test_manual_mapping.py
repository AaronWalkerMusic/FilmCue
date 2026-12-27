"""Independent expectations for manual rules, final clocks and persisted MIDI."""
from fractions import Fraction as F
import copy
import json
import pytest

from filmcue import model, storage
from filmcue.model import Project, Marker, Constraints, TempoEffect
from filmcue.solver import solve, Candidate, Segment, Cancelled


def rule(**kwargs):
    assert hasattr(model, 'ManualOverride'), 'Persistent manual sections are missing'
    return model.ManualOverride(**kwargs)


def pos(kind='cue_start', **kwargs):
    assert hasattr(model, 'MusicPosition'), 'Musical/picture endpoints are missing'
    return model.MusicPosition(kind=kind, **kwargs)


def project(*rules, **kwargs):
    p = Project(frame_count=240, **kwargs)
    p.manual_overrides = list(rules)
    return p


def test_whole_cue_hard_values_override_general_search_proposals_exactly():
    p = project(rule(bpm=F(96), meter_mode='lock', meter=(7, 8)),
                constraints=Constraints(min_bpm=120, max_bpm=120, initial_bpm=120, meters=[(4, 4)]))
    for c in solve(p):
        assert c.valid, c.warnings
        assert {s.bpm for s in c.segments} == {F(96)}
        assert c.meter == (7, 8)
        assert c.time_at(F(7, 2)) == F(35, 16)


def test_locked_middle_actively_refits_both_unlocked_sides():
    a = Marker(frame=48, label='Middle starts', locked=True, target='downbeat')
    b = Marker(frame=96, label='Middle ends', target='free')
    hit = Marker(frame=144, label='Next downbeat', locked=True, target='downbeat')
    p = project(rule(start=pos('hit', marker_id=a.id), end=pos('hit', marker_id=b.id), bpm=F(90)),
                markers=[a, b, hit], constraints=Constraints(initial_bpm=120, max_jump=60, meters=[(4, 4)], tolerance_frames=0))
    for c in solve(p):
        assert c.valid, c.warnings
        assert c.tempo_at(F(1)) == 120
        assert c.tempo_at(F(3)) == 90
        assert c.tempo_at(F(5)) == 150
        assert c.beat_at(F(6)) == 12


def test_bar_beat_endpoints_resolve_against_final_meter_and_tempo():
    from filmcue.manual import position_time
    p = project(rule(bpm=F(120)), rule(name='Opening bar', tempo_mode='auto', meter_mode='lock', meter=(4,4), end=pos('bar',bar=2)), rule(name='Odd bars', tempo_mode='auto', meter_mode='lock', meter=(3, 4),
                start=pos('bar', bar=2), end=pos('bar', bar=4)),
                constraints=Constraints(initial_bpm=120, meters=[(4, 4)], allow_mixed_meter=True))
    c = solve(p)[0]
    assert c.valid, c.warnings
    assert c.meter_at(F(4)) == (3, 4)
    assert position_time(pos('bar', bar=4), p, c) == 5
    assert position_time(pos('bar', bar=3, beat=F(5, 2)), p, c) == F(17, 4)


def test_fractional_musical_tempo_lock_is_not_frozen_to_preliminary_time():
    from filmcue.manual import position_time
    p = project(rule(start=pos('bar', bar=2, beat=F(5, 2)), end=pos('bar', bar=4), bpm=90),
                constraints=Constraints(initial_bpm=120, meters=[(4, 4)]))
    c = solve(p)[0]
    assert c.valid, c.warnings
    start = position_time(p.manual_overrides[0].start, p, c)
    end = position_time(p.manual_overrides[0].end, p, c)
    assert c.beat_at(start) == F(11, 2)
    assert end-start == F(13, 3)
    assert c.tempo_at(start) == 90


def test_independent_dimensions_adjacent_and_compatible_overlap():
    p = project(rule(name='Tempo', bpm=120), rule(name='Same', start=pos('frame', frame=48), bpm=120),
                rule(name='Meter', tempo_mode='auto', meter_mode='lock', meter=(5, 8)))
    assert all(c.valid and c.meter == (5, 8) for c in solve(p))
    p = project(rule(name='First', end=pos('frame', frame=48), bpm=120),
                rule(name='Second', start=pos('frame', frame=48), bpm=90))
    c = solve(p)[0]
    assert c.valid and c.tempo_at(F(2)-F(1,1000)) == 120 and c.tempo_at(F(2)) == 90


def test_prefer_changes_unlocked_choice_and_auto_does_not_lock():
    p = project(rule(tempo_mode='prefer', bpm=100, meter_mode='prefer', meter=(3, 4)),
                constraints=Constraints(initial_bpm=None, meters=[(4, 4), (3, 4)]))
    assert all(c.tempo_at(0) == 100 and c.meter == (3, 4) for c in solve(p))
    p.manual_overrides[0].tempo_mode = 'auto'
    p.manual_overrides[0].meter_mode = 'auto'
    baseline=copy.deepcopy(p);baseline.manual_overrides=[]
    assert [c.segments for c in solve(p)] == [c.segments for c in solve(baseline)]


def test_named_hard_conflicts_save_but_never_claim_bounded_infeasibility():
    p = project(rule(name='Slow', bpm=90), rule(name='Fast', bpm=120))
    p.validate()
    assert len(storage.from_data(storage.project_data(p)).manual_overrides) == 2
    for c in solve(p):
        assert not c.valid
        text = ' '.join(c.warnings)
        assert 'No solution with these locks' in text and 'Slow' in text and 'Fast' in text


def test_mixed_off_and_partial_bar_meter_changes_are_hard_constraints():
    rules = [rule(name='Four', tempo_mode='auto', meter_mode='lock', meter=(4,4), end=pos('frame', frame=12)),
             rule(name='Three', tempo_mode='auto', meter_mode='lock', meter=(3,4), start=pos('frame', frame=12))]
    p = project(*rules)
    assert all(not c.valid and 'single meter' in ' '.join(c.warnings) for c in solve(p))
    p.constraints.allow_mixed_meter = True
    p.manual_overrides.append(rule(bpm=120))
    assert all(not c.valid for c in solve(p))


def test_effect_and_manual_constant_conflict_is_not_silently_overlaid():
    a,b = Marker(frame=48, target='free'), Marker(frame=96, target='free')
    p = project(rule(name='Hold 120', bpm=120), markers=[a,b])
    p.tempo_effects = [TempoEffect(start_id=a.id, end_id=b.id, start_bpm=120, end_bpm=60)]
    for c in solve(p):
        assert not c.valid
        assert 'Hold 120' in ' '.join(c.warnings) and 'effect' in ' '.join(c.warnings).lower()


def test_moved_deleted_anchor_and_cache_tampering_cannot_bypass_rules(tmp_path):
    a = Marker(frame=48, target='free')
    p = project(rule(start=pos('hit', marker_id=a.id), bpm=90), markers=[a])
    c = solve(p)[0]
    storage.set_selected_map(p,c)
    assert storage.selected_candidate(p).valid
    p.selected_map['candidate']['segments'] = [['0','0','120']]
    assert storage.selected_candidate(p) is None
    from filmcue.exports import export_bundle
    tampered = Candidate('Forged', (4,4), [Segment(F(0),F(0),F(120))], signature=storage.musical_signature(p))
    with pytest.raises(ValueError, match='manual|Manual|section|lock'):
        export_bundle(p,tampered,tmp_path/'bad')
    storage.set_selected_map(p,c)
    a.frame += 24
    assert storage.selected_candidate(p) is None
    p.markers.clear()
    with pytest.raises(ValueError, match='endpoint|hit'):
        p.validate()


def test_rules_roundtrip_old_schema_and_malformed_save_preserves_previous(tmp_path):
    p = project(rule(start=pos('bar', bar=2, beat=F(3,2)), bpm=F(301,3)))
    payload = json.loads(json.dumps(storage.project_data(p)))
    q = storage.from_data(payload)
    assert q.manual_overrides == p.manual_overrides
    old = storage.project_data(Project());old.pop('manual_overrides');old['schema']=4
    assert storage.from_data(old).manual_overrides == []
    path = tmp_path/'saved.filmcue';storage.save_project(q,path);before=path.read_bytes()
    q.manual_overrides[0].tempo_mode = 'force'
    with pytest.raises(ValueError):storage.save_project(q,path)
    assert path.read_bytes() == before
    p.manual_overrides = [rule() for _ in range(65)]
    with pytest.raises(ValueError, match='64'):p.validate()


def test_exclusive_cue_end_and_cancelled_search():
    from filmcue.manual import position_time
    p = project(rule())
    c = solve(p)[0]
    assert position_time(pos('cue_end'),p,c) == 10
    calls=0
    def cancel():
        nonlocal calls
        calls+=1
        return calls>=3
    with pytest.raises(Cancelled):solve(p,cancel=cancel)


def test_integer_midi_and_manual_fractional_quantization_are_reported(tmp_path):
    import mido
    from filmcue.exports import export_bundle
    p = project(rule(bpm=120,meter_mode='lock',meter=(7,8)), markers=[Marker(frame=42,target='downbeat',locked=True)],
                constraints=Constraints(tolerance_frames=0))
    report=export_bundle(p,solve(p)[0],tmp_path/'exact')
    mid=mido.MidiFile(tmp_path/'exact'/'tempo_map.mid');tempo=500000;time=F(0);meters=[];hits=[]
    for event in mido.merge_tracks(mid.tracks):
        time+=F(event.time*tempo,mid.ticks_per_beat*1_000_000)
        if event.type=='set_tempo':tempo=event.tempo
        if event.type=='time_signature':meters.append((event.numerator,event.denominator))
        if event.type=='marker':hits.append(time)
    assert meters == [(7,8)] and hits == [F(7,4)]
    p=project(rule(bpm=121))
    report=export_bundle(p,solve(p)[0],tmp_path/'rounded')
    assert report['manual_overrides'][0]['bpm']=='121'
    assert 0 < report['max_manual_tempo_rounding_bpm'] < .001


def test_compatible_fermata_refits_unlocked_intervals_and_export_rechecks_actual_effect(tmp_path):
    from filmcue.exports import export_bundle
    a,b=Marker(frame=48,target='downbeat',locked=True),Marker(frame=96,target='free')
    hit=Marker(frame=144,target='downbeat',locked=True)
    p=project(rule(name='Held section',start=pos('hit',marker_id=a.id),end=pos('hit',marker_id=b.id),bpm=30),
              markers=[a,b,hit],constraints=Constraints(initial_bpm=120,meters=[(4,4)],tolerance_frames=F(1,10)))
    p.tempo_effects=[TempoEffect(kind='fermata',start_id=a.id,end_id=b.id,hold_beats=1,resume_bpm=90)]
    c=solve(p)[0]
    assert c.valid,c.warnings
    assert c.beat_at(F(2))==4 and c.beat_at(F(4))==5 and c.beat_at(F(6))==8
    export_bundle(p,c,tmp_path/'held')
    # Keep a valid continuous map and matching effect IDs/signature, but erase
    # the requested hold. Neither export nor restoration may trust metadata.
    p.manual_overrides=[]
    c.signature=storage.musical_signature(p)
    c.segments=[Segment(F(0),F(0),F(120))]
    with pytest.raises(ValueError,match='effect'):
        export_bundle(p,c,tmp_path/'forged_effect')


def test_musical_endpoints_follow_denominator_changes():
    from filmcue.manual import position_time
    p=project(rule(bpm=120),
              rule(name='Opening',tempo_mode='auto',meter_mode='lock',meter=(4,4),end=pos('bar',bar=2)),
              rule(name='Eighth bars',tempo_mode='auto',meter_mode='lock',meter=(7,8),start=pos('bar',bar=2),end=pos('bar',bar=4)),
              constraints=Constraints(initial_bpm=120,allow_mixed_meter=True))
    c=solve(p)[0]
    assert c.valid,c.warnings
    assert position_time(pos('bar',bar=3,beat=F(5,2)),p,c)==F(33,8)
    assert position_time(pos('bar',bar=4),p,c)==F(11,2)


def test_adjacent_musical_and_picture_rules_share_exact_endpoint():
    p=project(rule(name='Opening',bpm=120,end=pos('bar',bar=2)),
              rule(name='Next',bpm=90,start=pos('frame',frame=48)),
              constraints=Constraints(meters=[(4,4)]))
    c=solve(p)[0]
    assert c.valid and c.tempo_at(F(2))==90
    assert [(s.beat,s.seconds,s.bpm) for s in c.segments]==[(F(0),F(0),F(120)),(F(4),F(2),F(90))]


def test_bounded_failure_is_honest_and_never_selected(tmp_path):
    from filmcue.exports import export_bundle
    p=project(rule(bpm=120),markers=[Marker(frame=1,target='downbeat',locked=True)],constraints=Constraints(tolerance_frames=0))
    c=solve(p)[0]
    assert not c.valid and 'No solution found within the search limits' in ' '.join(c.warnings)
    with pytest.raises(ValueError):storage.set_selected_map(p,c)
    with pytest.raises(ValueError):export_bundle(p,c,tmp_path/'failure')


def test_returned_cached_object_mutation_is_rechecked():
    p=project(rule(bpm=120))
    storage.set_selected_map(p,solve(p)[0])
    cached=storage.selected_candidate(p)
    cached.segments=[Segment(F(0),F(0),F(90))]
    restored=storage.selected_candidate(p)
    assert restored is None or restored.tempo_at(0)==120


def test_semantically_impossible_but_well_formed_endpoints_remain_saveable():
    p=project(rule(start=pos('bar',bar=2,beat=8),end=pos('cue_end'),bpm=120),
              constraints=Constraints(meters=[(4,4)]))
    p.validate()
    q=storage.from_data(json.loads(json.dumps(storage.project_data(p))))
    assert all(not c.valid for c in solve(q))


def test_implicit_ramp_direction_cannot_be_forged_via_metadata(tmp_path):
    from filmcue.exports import export_bundle
    a,b=Marker(frame=0,target='free'),Marker(frame=48,target='free')
    p=Project(frame_count=240,markers=[a,b])
    p.tempo_effects=[TempoEffect(kind='accelerando',start_id=a.id,end_id=b.id,end_bpm=60)]
    # A descending map is not an accelerando, even when all serialized effect
    # IDs are present and the metadata contains no warnings.
    c=solve(p)[0]
    c.issues=[]
    with pytest.raises(ValueError,match='effect|direction'):
        export_bundle(p,c,tmp_path/'wrong_direction')


def test_unlocked_lead_in_is_refitted_for_fractional_phase_after_locked_section():
    # Two seconds at 121 BPM advances 121/30 quarters. To land on quarter 8
    # at the end, the two-second lead-in must contribute 119/30: 119 BPM.
    hit=Marker(frame=96,target='downbeat',locked=True)
    p=project(rule(start=pos('frame',frame=48),end=pos('hit',marker_id=hit.id),bpm=121),markers=[hit],
              constraints=Constraints(initial_bpm=120,meters=[(4,4)],tolerance_frames=0))
    for c in solve(p):
        assert c.valid,c.warnings
        assert c.tempo_at(0)==119 and c.tempo_at(2)==121
        assert c.beat_at(4)==8


def test_lead_in_refits_for_explicit_ramp_phase_before_locked_hit():
    a,b=Marker(frame=48,target='free'),Marker(frame=96,target='downbeat',locked=True)
    p=project(rule(tempo_mode='prefer',bpm=120),markers=[a,b],
              constraints=Constraints(initial_bpm=120,meters=[(4,4)],tolerance_frames=0))
    # Average ramp BPM 179/2 over two seconds gives 179/60 quarters;
    # the lead-in must be 301/2 BPM to reach quarter 8 at four seconds.
    p.tempo_effects=[TempoEffect(kind='ritardando',start_id=a.id,end_id=b.id,start_bpm=120,end_bpm=59,resume_bpm=120)]
    c=solve(p)[0]
    assert c.valid,c.warnings
    assert c.tempo_at(0)==F(301,2) and c.beat_at(4)==8


def test_tempo_only_lock_preserves_mixed_meter_search_at_unlocked_boundaries():
    p=project(rule(bpm=120),markers=[Marker(frame=48,target='downbeat',locked=True),Marker(frame=84,target='downbeat',locked=True)],
              constraints=Constraints(initial_bpm=120,min_bpm=120,max_bpm=120,meters=[(4,4),(3,4)],allow_mixed_meter=True,tolerance_frames=0))
    c=solve(p)[0]
    assert c.valid,c.warnings
    assert [(m.beat,m.meter) for m in c.meters]==[(F(0),(4,4)),(F(4),(3,4))]


def test_mixed_meter_can_construct_an_unmarked_bar_boundary_before_a_locked_hit():
    p=project(rule(bpm=120),markers=[Marker(frame=84,target='downbeat',locked=True)],
              constraints=Constraints(initial_bpm=120,min_bpm=120,max_bpm=120,meters=[(4,4),(3,4)],allow_mixed_meter=True,tolerance_frames=0))
    c=solve(p)[0]
    assert c.valid,c.warnings
    assert c.time_at(c.nearest_grid('downbeat',F(7,2)))==F(7,2)
    assert len(c.meters)>=2


def test_narrative_palette_fields_persist_without_invalidating_musical_map():
    p=project(rule(bpm=120))
    assert hasattr(p,'mood_colors'), 'Persistent mood palettes are missing'
    storage.set_selected_map(p,solve(p)[0])
    p.mood_colors={'Suspense':'#112233'};p.subtext_colors={'Hidden worry':'#abcdef'}
    p.mood_glow=False;p.mood_transition_seconds=F(3,2)
    restored=storage.from_data(json.loads(json.dumps(storage.project_data(p))))
    assert restored.mood_colors=={'Suspense':'#112233'}
    assert restored.subtext_colors=={'Hidden worry':'#abcdef'}
    assert restored.mood_glow is False and restored.mood_transition_seconds==F(3,2)
    assert storage.selected_candidate(restored).valid
    restored.mood_colors={'':'#123456'}
    with pytest.raises(ValueError):restored.validate()
    restored.mood_colors={'Fine':'red'}
    with pytest.raises(ValueError):restored.validate()
    restored.mood_colors={};restored.mood_transition_seconds='NaN'
    with pytest.raises(ValueError):restored.validate()


@pytest.mark.parametrize('failure',['transient','permanent','cancel','destination_race'])
def test_export_publication_retries_only_access_denied_and_preserves_outputs(tmp_path,monkeypatch,failure):
    from pathlib import Path
    from filmcue.exports import export_bundle
    p=project(rule(bpm=120));c=solve(p)[0];target=tmp_path/'published'
    original=Path.rename;attempts=0
    def rename(path,dest):
        nonlocal attempts
        if path.name.startswith('.filmcue-export-'):
            attempts+=1
            if failure=='destination_race' and attempts==1:
                target.mkdir();(target/'existing.txt').write_text('preserve me')
            if failure!='transient' or attempts<3:raise PermissionError('simulated temporary directory sharing denial')
        return original(path,dest)
    monkeypatch.setattr(Path,'rename',rename)
    cancel=lambda:failure=='cancel' and attempts>0
    if failure=='transient':
        report=export_bundle(p,c,target,cancel=cancel)
        assert (target/'tempo_map.mid').is_file() and report['manual_overrides'][0]['bpm']=='120'
        assert attempts==3
    else:
        error={'permanent':PermissionError,'cancel':Cancelled,'destination_race':FileExistsError}[failure]
        with pytest.raises(error):export_bundle(p,c,target,cancel=cancel)
        if failure=='destination_race':assert (target/'existing.txt').read_text()=='preserve me'
        else:assert not target.exists()
        if failure=='permanent':assert attempts==6
        if failure=='cancel':assert attempts==1
    assert not list(tmp_path.glob('.filmcue-export-*'))
