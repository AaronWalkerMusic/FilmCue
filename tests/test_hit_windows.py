"""Per-hit exact signed allowances share one clock and never move picture hits."""
from fractions import Fraction as F
import json

import pytest

from filmcue import model
from filmcue.model import Project, Marker, Constraints, ManualOverride, MusicPosition
from filmcue.timing import Rate
from filmcue.solver import Candidate, Segment, MeterChange, evaluate, solve
from filmcue.storage import (project_data, from_data, musical_signature,
                             set_selected_map, selected_candidate)
from filmcue.exports import export_bundle, export_spotting_bundle
from filmcue.presentation import conflict_targets


def fixed_map(bpm=120, **kwargs):
    return Candidate('Test', (4, 4), [Segment(F(0), F(0), F(bpm))], **kwargs)


def hit(frame=5, early=0, late=0, **kwargs):
    return Marker(frame=frame, locked=True, timing_early_frames=early,
                  timing_late_frames=late, **kwargs)


def test_default_allowance_and_legacy_signature_remain_unchanged():
    p=Project(markers=[Marker(id='legacy', frame=24)])
    assert model.marker_timing_window(p, p.markers[0]) == (F(1, 2), F(1, 2))
    assert musical_signature(p) == '9265937008f943660e79d31777cc257581ea9538921932b795780a907eb43dde'
    p.constraints.tolerance_frames=F(3, 4)
    assert model.marker_timing_window(p, p.markers[0]) == (F(3, 4), F(3, 4))


@pytest.mark.parametrize('error,expected,excess', [
    (F(-1, 12), True, 0), (F(1, 24), True, 0),
    (F(-1, 8), False, 1), (F(1, 12), False, 1),
])
def test_signed_window_inclusive_edges_and_exact_excess(error, expected, excess):
    m=hit(early=F(2), late=F(1)); p=Project(markers=[m])
    assert model.hit_within_window(p, m, error) is expected
    assert model.hit_window_excess(p, m, error) == F(excess)


@pytest.mark.parametrize('early,late,frame,valid,error', [
    (0, 0, 12, True, F(0)), (0, 0, 11, False, F(1, 24)),
    (5, 0, 5, True, F(-5, 24)), (0, 7, 5, True, F(7, 24)),
    (7, 0, 7, True, F(-7, 24)),
    (0, 6, 5, False, F(-5, 24)),
    (0, F(7, 2), 9, True, F(1, 8)),
])
def test_evaluation_selects_nearest_permitted_grid(early, late, frame, valid, error):
    m=hit(frame=frame, early=early, late=late); p=Project(markers=[m])
    p.validate(); c=evaluate(fixed_map(), p)
    assert c.valid is valid
    assert c.errors[0].seconds == error
    assert m.frame == frame


def test_neighbor_selection_respects_meter_changes_and_tempo_steps():
    m=hit(frame=43, early=0, late=5, target='downbeat')
    p=Project(markers=[m])
    c=Candidate('Change', (4, 4), [Segment(F(0), F(0), F(120)),
                Segment(F(4), F(2), F(60))],
                meters=[MeterChange(F(0), (4, 4)), MeterChange(F(4), (3, 4))])
    evaluate(c, p)
    assert c.valid and c.errors[0].beat == 4
    assert c.errors[0].seconds*p.rate.fps == 5


@pytest.mark.parametrize('early,late', [
    (None, 0), (0, None), (-1, 0), (0, 121),
    (True, 0), (0, False), ('nan', 0), ('inf', 0),
    (float('nan'), 0), (0, float('inf')), ('1/0', 0), ([], 0),
])
def test_malformed_windows_rejected(early, late):
    with pytest.raises(ValueError, match='(?i)(allowance|window|timing)'):
        Project(markers=[hit(early=early, late=late)]).validate()


def test_schema_seven_preserves_exact_fractions_and_selected_map_invalidation():
    m=hit(frame=12, early=F(2, 7), late=F(5, 11)); p=Project(markers=[m])
    set_selected_map(p, fixed_map())
    data=project_data(p)
    assert data['schema'] == 7
    assert data['markers'][0]['timing_early_frames'] == '2/7'
    assert data['markers'][0]['timing_late_frames'] == '5/11'
    reopened=from_data(json.loads(json.dumps(data)))
    assert reopened == p and selected_candidate(reopened) is not None
    signature=musical_signature(p)
    m.timing_late_frames=F(6, 11)
    assert musical_signature(p) != signature and selected_candidate(p) is None


def test_legacy_selected_map_reopens_without_invalidating_its_signature():
    p=Project(markers=[Marker(id='legacy', frame=12, locked=True)])
    set_selected_map(p, fixed_map())
    data=project_data(p); data['schema']=6
    data['markers'][0].pop('timing_early_frames')
    data['markers'][0].pop('timing_late_frames')
    reopened=from_data(data)
    assert selected_candidate(reopened) is not None
    reopened.markers[0].timing_early_frames=F(1, 2)
    reopened.markers[0].timing_late_frames=F(1, 2)
    assert selected_candidate(reopened) is None


def test_fractional_rate_neighbor_selection_matches_an_independent_grid_scan():
    p=Project(rate=Rate(24000, 1001), frame_count=500)
    c=Candidate('Variable', (3, 4), [Segment(F(0), F(0), F(120)),
                Segment(F(3), F(3, 2), F(73))],
                meters=[MeterChange(F(0), (3, 4)), MeterChange(F(3), (5, 8))])
    for target in ('downbeat', 'beat', 'subdivision'):
        grids=set()
        for index,event in enumerate(c.meters):
            for step in range(100):
                beat=event.beat+step*c.grid(target,event.beat)
                if index+1<len(c.meters) and beat>c.meters[index+1].beat:break
                grids.add(beat)
        for frame in (1, 7, 35, 43, 48, 75, 113, 200):
            for early,late in ((0, 12), (12, 0), (F(11, 3), F(1, 7)), (0, 0)):
                m=hit(frame=frame, early=early, late=late, target=target)
                p.markers=[m]; p.validate(); evaluate(c,p)
                time=p.time(frame)
                allowed=[b for b in grids if -early<=(c.time_at(b)-time)*p.rate.fps<=late]
                expected=min(allowed or grids,key=lambda b:(abs(c.time_at(b)-time),b))
                assert c.errors[0].beat == expected


@pytest.mark.parametrize('schema', range(1, 8))
def test_legacy_schemas_inherit_scene_tolerance(schema):
    data=project_data(Project(markers=[Marker(id='old', frame=12)]))
    data['schema']=schema
    data['markers'][0].pop('timing_early_frames', None)
    data['markers'][0].pop('timing_late_frames', None)
    p=from_data(data)
    assert model.marker_timing_window(p, p.markers[0]) == (F(1, 2), F(1, 2))


def test_all_generators_accept_late_neighbor_with_fixed_tempo_and_manual_lock():
    p=Project(frame_count=48, markers=[hit(early=0, late=7)],
        constraints=Constraints(min_bpm=F(120), max_bpm=F(120), initial_bpm=F(120), meters=[(4, 4)]))
    for manual in (False, True):
        p.manual_overrides=[ManualOverride(bpm=F(120))] if manual else []
        maps=solve(p)
        assert all(c.valid for c in maps)
        assert all(c.errors[0].seconds == F(7, 24) for c in maps)


@pytest.mark.parametrize('mode', ['Sync-first', 'Balanced'])
def test_segment_generator_can_anchor_at_an_allowed_late_grid(mode):
    from filmcue.solver import _anchored
    p=Project(frame_count=48, markers=[hit(early=0, late=7)],
        constraints=Constraints(min_bpm=F(120), max_bpm=F(120), initial_bpm=F(120), meters=[(4, 4)]))
    p.validate()
    c=_anchored(p, (4, 4), mode, lambda:False)
    assert c is not None and c.valid and c.errors[0].seconds == F(7, 24)


def test_mixed_meter_generator_uses_the_same_late_window():
    from filmcue.solver import _mixed
    p=Project(frame_count=240, markers=[hit(frame=43, early=0, late=5, target='downbeat')],
        constraints=Constraints(min_bpm=F(120), max_bpm=F(120), initial_bpm=F(120),
                                meters=[(4, 4)], allow_mixed_meter=True))
    p.validate()
    c=_mixed(p, 'Sync-first', lambda:False)
    assert c is not None and c.valid and c.errors[0].seconds == F(5, 24)


@pytest.mark.parametrize('manual', [False, True])
def test_window_boundary_proposals_find_a_narrow_shared_tempo_interval(manual):
    # Two exact-alignment tempos disagree. The feasible intersection contains
    # only the first hit's late endpoint, deliberately off the half-BPM grid.
    p=Project(frame_count=1000, markers=[
        hit(frame=240, early=0, late=F(1, 7)),
        hit(frame=481, early=F(5, 7), late=0)],
        constraints=Constraints(min_bpm=F(1199, 10), max_bpm=F(1201, 10),
                                initial_bpm=F(120), meters=[(4, 4)]))
    if manual:p.manual_overrides=[ManualOverride(tempo_mode='prefer', bpm=F(120))]
    maps=solve(p)
    assert all(c.valid for c in maps)
    assert maps[1].segments[0].bpm == F(201600, 1681)


def test_late_window_pruning_waits_for_the_final_future_clock():
    # At the hit, extrapolating 120 BPM puts the next beat outside the
    # 4-frame late window. A required later section changes that prediction.
    p=Project(frame_count=48, markers=[hit(early=0, late=4)],
        constraints=Constraints(min_bpm=F(120), max_bpm=F(120), initial_bpm=F(120), meters=[(4, 4)]),
        manual_overrides=[ManualOverride(name='After hit', bpm=F(240),
            start=MusicPosition(kind='hit'), end=MusicPosition(kind='cue_end'))])
    p.manual_overrides[0].start.marker_id=p.markers[0].id
    maps=solve(p)
    assert all(c.valid for c in maps)
    assert all(c.errors[0].seconds == F(7, 48) for c in maps)


@pytest.mark.parametrize('explicit', [False, True])
def test_inherited_late_window_matches_explicit_window_after_manual_change(explicit):
    m=Marker(frame=11, locked=True)
    if explicit:m.timing_early_frames=m.timing_late_frames=F(1, 2)
    p=Project(frame_count=48, markers=[m],
        constraints=Constraints(min_bpm=F(120), max_bpm=F(120), initial_bpm=F(120),
                                tolerance_frames=F(1, 2), meters=[(4, 4)]),
        manual_overrides=[ManualOverride(name='After hit', bpm=F(240),
            start=MusicPosition(kind='hit', marker_id=m.id), end=MusicPosition(kind='cue_end'))])
    # The initial interval advances 11/12 of a beat. Its remaining 1/12
    # takes half a frame under the required faster interval after the hit.
    known=evaluate(Candidate('Known valid', (4, 4), [Segment(F(0), F(0), F(120)),
        Segment(F(11, 12), F(11, 24), F(240))]), p)
    assert known.valid and known.errors[0].seconds*p.rate.fps == F(1, 2)
    maps=solve(p)
    assert all(c.valid for c in maps), [c.warnings for c in maps]
    assert all(c.errors[0].seconds*p.rate.fps == F(1, 2) for c in maps)


def test_manual_forced_span_lookahead_proposes_the_window_boundary():
    from filmcue.constrained import State, _lookahead_tempos, _effect_schedule
    m=hit(frame=96, early=0, late=F(1, 7), target='downbeat')
    p=Project(frame_count=240, markers=[m],
        constraints=Constraints(min_bpm=F(110), max_bpm=F(125), initial_bpm=F(120), meters=[(4, 4)]),
        manual_overrides=[ManualOverride(bpm=F(121), start=MusicPosition(kind='frame', frame=48))])
    p.validate()
    state=State(F(0), F(0), F(120), [], [MeterChange(F(0), (4, 4))])
    regions,_=_effect_schedule(p)
    proposals=_lookahead_tempos(state, p, 'Sync-first', F(2), regions)
    assert F(39863, 336) in proposals


def test_rounded_midi_must_still_satisfy_exact_hit_window(tmp_path):
    m=hit(frame=13, early=0, late=0); p=Project(markers=[m])
    c=evaluate(fixed_map(F(1440, 13)), p)
    assert c.valid
    with pytest.raises(ValueError, match='(?i)MIDI rounding'):
        export_bundle(p, c, tmp_path/'rounding-rejected')
    assert not (tmp_path/'rounding-rejected').exists()


@pytest.mark.parametrize('spotting', [False, True])
def test_sidecars_and_readable_report_include_exact_effective_windows(tmp_path, spotting):
    m=hit(frame=12, early=F(2, 7), late=F(5, 11)); p=Project(markers=[m])
    destination=tmp_path/'export'
    if spotting:export_spotting_bundle(p, destination)
    else:export_bundle(p, fixed_map(), destination)
    row=json.loads((destination/'markers.json').read_text('utf-8'))['markers'][0]
    assert row['timing_early_frames'] == '2/7' and row['timing_late_frames'] == '5/11'
    assert row['effective_timing_early_frames'] == '2/7'
    assert row['effective_timing_late_frames'] == '5/11'
    assert '2/7' in (destination/'markers.csv').read_text('utf-8-sig')
    assert '5/11' in (destination/'spotting_report.html').read_text('utf-8')


def test_conflicts_use_individual_window_and_signed_miss():
    m=hit(early=0, late=4, label='Door'); p=Project(markers=[m])
    c=evaluate(fixed_map(), p)
    targets=conflict_targets(p, c)
    assert len(targets) == 1 and targets[0]['id'] == m.id
    assert 'early 0' in targets[0]['detail'] and 'late 4' in targets[0]['detail']
    assert '-5' in targets[0]['detail']
    m.timing_early_frames=5
    assert conflict_targets(p, evaluate(c, p)) == []
