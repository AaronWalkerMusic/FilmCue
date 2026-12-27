"""Effect defaults must describe the same clock at every handoff stage."""
from fractions import Fraction as F

import mido
import pytest

from filmcue.model import Constraints, ManualOverride, Marker, MusicPosition, Project, TempoEffect
from filmcue.solver import Candidate, Segment, _apply_effects, evaluate_effects, solve
from filmcue.storage import load_project, musical_signature, save_project, selected_candidate, set_selected_map
from filmcue.exports import export_bundle


def project_with_effects(manual=False, frames=(48, 96, 144)):
    markers = [Marker(frame=f, target='free', label=f'Boundary {i}') for i, f in enumerate(frames)]
    p = Project(frame_count=240, markers=markers, constraints=Constraints(
        min_bpm=F(120), max_bpm=F(120), initial_bpm=F(120), meters=[(4, 4)]))
    if manual:
        p.manual_overrides = [ManualOverride(tempo_mode='auto', meter_mode='lock', meter=(4, 4))]
    return p


def handoff(p, c, tmp_path, name):
    """Real persistence plus independently parsed MIDI, without a DAW."""
    set_selected_map(p, c)
    path = tmp_path / f'{name}.filmcue'
    save_project(p, path)
    reopened = load_project(path)
    restored = selected_candidate(reopened)
    assert restored is not None and restored.segments == c.segments
    report = export_bundle(reopened, restored, tmp_path / name)
    midi = mido.MidiFile(tmp_path / name / 'tempo_map.mid')
    seconds = F(0)
    tempo = 500000
    events = []
    for event in mido.merge_tracks(midi.tracks):
        seconds += F(event.time * tempo, midi.ticks_per_beat * 1_000_000)
        if event.type == 'set_tempo':
            tempo = event.tempo
            events.append((seconds, tempo))
    assert len(events) == len(c.segments)
    assert report['max_marker_drift_ms'] <= report['marker_precision_bound_ms']
    assert report['max_effect_boundary_drift_ms'] < 1
    return events


@pytest.mark.parametrize('manual', [False, True], ids=['ordinary', 'manual'])
@pytest.mark.parametrize('explicit_start,explicit_return', [(False, False), (True, False), (False, True), (True, True)])
def test_adjacent_effect_defaults_survive_all_handoffs(tmp_path, manual, explicit_start, explicit_return):
    # A <= lookup incorrectly inherits the previous effect's scheduled 120 return.
    p = project_with_effects(manual)
    a, b, end = p.markers
    p.tempo_effects = [
        TempoEffect(kind='ritardando', start_id=a.id, end_id=b.id, start_bpm=F(120), end_bpm=F(60)),
        TempoEffect(kind='accelerando', start_id=b.id, end_id=end.id,
                    start_bpm=F(60) if explicit_start else None, end_bpm=F(180),
                    resume_bpm=F(90) if explicit_return else None)]
    for i, c in enumerate(solve(p)):
        assert c.valid, c.warnings
        assert evaluate_effects(c, p) == []
        assert c.tempo_at(F(4)) == 60
        assert c.tempo_at(F(6)) == (90 if explicit_return else 60)
        # A redundant same-tempo start may be elided by the constrained path.
        assert sum(s.seconds == 4 for s in c.segments) <= 1
        events = handoff(p, c, tmp_path, f'adjacent-{i}')
        # Sample safely inside the first/last ramp steps after MIDI rounding.
        assert max((t, bpm) for t, bpm in events if t <= F(4001, 1000))[1] == 1000000
        assert max((t, bpm) for t, bpm in events if t <= F(5999, 1000))[1] == 333333
        assert events[-1][1] == (666667 if explicit_return else 1000000)


@pytest.mark.parametrize('manual', [False, True], ids=['ordinary', 'manual'])
@pytest.mark.parametrize('kind', ['ritardando', 'accelerando', 'fermata'])
@pytest.mark.parametrize('desired', [F(120), None], ids=['desired-base', 'midpoint-base'])
def test_cue_zero_base_is_verifiable_and_return_is_not_free(tmp_path, manual, kind, desired):
    p = project_with_effects(manual, frames=(0, 12))
    p.frame_count = 36
    p.constraints.initial_bpm = desired
    if desired is None:
        p.constraints.min_bpm = F(90)
        p.constraints.max_bpm = F(150)
    a, end = p.markers
    p.tempo_effects = [TempoEffect(kind=kind, start_id=a.id, end_id=end.id,
        end_bpm=F(60) if kind == 'ritardando' else F(180), hold_beats=F(1, 4))]
    for i, c in enumerate(solve(p)):
        assert c.valid, c.warnings
        assert evaluate_effects(c, p) == []
        assert c.tempo_at(0) == (30 if kind == 'fermata' else 120)
        assert c.tempo_at(F(1, 2)) == 120
        events = handoff(p, c, tmp_path, f'zero-{i}')
        assert events[0][1] == (2000000 if kind == 'fermata' else 500000)
        assert events[-1][1] == 500000
        # Changing the actual return must fail even if effect metadata is intact.
        c.segments[-1] = Segment(c.segments[-1].beat, c.segments[-1].seconds, F(90))
        assert any('return tempo' in issue for issue in evaluate_effects(c, p))
        with pytest.raises(ValueError, match='return tempo'):
            set_selected_map(p, c)
        with pytest.raises(ValueError, match='return tempo'):
            export_bundle(p, c, tmp_path / f'tampered-{i}')
        assert not (tmp_path / f'tampered-{i}').exists()


def test_normal_tempo_event_at_start_does_not_replace_incoming(tmp_path):
    p = project_with_effects(frames=(48, 60))
    a, end = p.markers
    p.tempo_effects = [TempoEffect(start_id=a.id, end_id=end.id, end_bpm=F(60))]
    base = Candidate('Normal boundary', (4, 4), [Segment(F(0), F(0), F(120)), Segment(F(4), F(2), F(150))])
    c = _apply_effects(base, p, lambda: False)
    # Bind the directly exercised overlay exactly as solve does after generation.
    c.signature = musical_signature(p)
    assert c.valid, c.warnings
    assert c.tempo_at(F(2)) == 120 and c.tempo_at(F(5, 2)) == 120
    handoff(p, c, tmp_path, 'normal-boundary')


def test_manual_section_starting_with_effect_uses_pre_boundary_tempo(tmp_path):
    p = project_with_effects(frames=(48, 60))
    p.constraints.max_bpm = F(150)
    a, end = p.markers
    p.manual_overrides = [
        ManualOverride(name='Incoming lock', end=MusicPosition(kind='frame', frame=48), bpm=F(120)),
        ManualOverride(name='New preference', start=MusicPosition(kind='frame', frame=48), tempo_mode='prefer', bpm=F(150))]
    p.tempo_effects = [TempoEffect(start_id=a.id, end_id=end.id, end_bpm=F(60))]
    for i, c in enumerate(solve(p)):
        assert c.valid, c.warnings
        assert c.tempo_at(F(2)) == 120 and c.tempo_at(F(5, 2)) == 120
        handoff(p, c, tmp_path, f'manual-boundary-{i}')


@pytest.mark.parametrize('manual', [False, True], ids=['ordinary', 'manual'])
@pytest.mark.parametrize('resume', [None, F(90)], ids=['default-return', 'explicit-return'])
def test_cue_zero_explicit_start_does_not_redefine_base_return(tmp_path, manual, resume):
    p = project_with_effects(manual, frames=(0, 12))
    p.frame_count = 36
    a, end = p.markers
    p.tempo_effects = [TempoEffect(start_id=a.id, end_id=end.id, start_bpm=F(150), end_bpm=F(60), resume_bpm=resume)]
    for i, c in enumerate(solve(p)):
        assert c.valid, c.warnings
        assert c.tempo_at(0) == 150 and c.tempo_at(F(1, 2)) == (120 if resume is None else 90)
        handoff(p, c, tmp_path, f'explicit-zero-{i}')


def test_cue_zero_fermata_cannot_ignore_slower_than_base_guard():
    p = project_with_effects(frames=(0, 12))
    a, end = p.markers
    p.tempo_effects = [TempoEffect(kind='fermata', start_id=a.id, end_id=end.id, hold_beats=F(2))]
    c = Candidate('Too fast', (4, 4), [Segment(F(0), F(0), F(240)), Segment(F(2), F(1, 2), F(120))])
    assert any('slower' in issue for issue in evaluate_effects(c, p))


def test_generated_effect_result_is_fully_validated_before_announcement():
    p = project_with_effects(frames=(0, 12))
    a, end = p.markers
    p.tempo_effects = [TempoEffect(start_id=a.id, end_id=end.id, end_bpm=F(60))]
    # The old overlay's hidden 150 base must not be treated as the 120 project base.
    base = Candidate('Different underlying proposal', (4, 4), [Segment(F(0), F(0), F(150))])
    c = _apply_effects(base, p, lambda: False)
    assert c.valid and evaluate_effects(c, p) == []
    assert c.tempo_at(0) == 120 and c.tempo_at(F(1, 2)) == 120
