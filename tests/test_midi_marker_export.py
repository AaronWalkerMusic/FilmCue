"""The normal export must carry its own markers and retain picture hit times."""
from fractions import Fraction as F
import json

import mido
import pytest

from filmcue.exports import export_bundle
from filmcue.model import Marker, Project
from filmcue.solver import Candidate, MeterChange, Segment
from filmcue.timing import Rate


def mixed_map():
    return Candidate('Mixed', (4, 4), [
        Segment(F(0), F(0), F(120)),
        Segment(F(4), F(2), F(90)),
        Segment(F(15, 2), F(13, 3), F(150)),
    ], meters=[
        MeterChange(F(0), (4, 4)),
        MeterChange(F(4), (7, 8)),
        MeterChange(F(15, 2), (3, 4)),
    ])


def picture_project(rate=Rate()):
    return Project(rate=rate, frame_count=400, cue_start=48, source_start=86400,
        markers=[Marker(frame=f, label=name, target='free') for f, name in [
            (47, 'Before cue'), (48, 'Cue'), (96, 'Meter change'),
            (100, 'Révélation'), (100, 'Same frame'), (152, 'Resume'), (300, 'End'),
        ]])


def read_track_clock(mid):
    """Integrate actual output ticks without the application's MIDI reader."""
    seconds = F(0)
    tempo = 500000
    result = []
    for event in mid.tracks[0]:
        seconds += F(event.time * tempo, mid.ticks_per_beat * 1_000_000)
        if event.type == 'set_tempo':
            tempo = event.tempo
        result.append((seconds, event))
    return result


def test_normal_package_has_markers_tempos_and_meters_in_one_type0_file(tmp_path):
    p = picture_project()
    report = export_bundle(p, mixed_map(), tmp_path / 'export')
    assert [f.name for f in (tmp_path / 'export').glob('*.mid')] == ['tempo_map.mid']
    mid = mido.MidiFile(tmp_path / 'export/tempo_map.mid', charset='utf-8')
    assert mid.type == 0
    assert len(mid.tracks) == 1
    clock = read_track_clock(mid)
    assert [e.tempo for _, e in clock if e.type == 'set_tempo'] == [500000, 666667, 400000]
    assert [(e.numerator, e.denominator) for _, e in clock if e.type == 'time_signature'] == [(4, 4), (7, 8), (3, 4)]
    hits = [(t, e.text) for t, e in clock if e.type == 'marker']
    assert [name for _, name in hits] == [m.label for m in p.markers[1:]]
    for (seconds, _), marker in zip(hits, p.markers[1:]):
        assert abs(seconds - p.time(marker.frame)) <= F(30, 9600 * 90)
    # The meter/tempo changes precede the hit at the same tick, with no note events.
    assert [e.type for t, e in clock if t == 2] == ['time_signature', 'set_tempo', 'marker']
    assert all(e.is_meta for _, e in clock)
    assert report['midi_format'] == 0
    assert report['midi_track_count'] == 1
    assert 'does not set' in report['marker_time_reference']
    assert report['marker_time_reference'] in (tmp_path / 'export/spotting_report.html').read_text('utf-8')


@pytest.mark.parametrize('rate', [Rate(24), Rate(24000, 1001), Rate(30000, 1001, True)])
def test_tempo_and_meter_revisions_preserve_picture_frames_and_exported_times(tmp_path, rate):
    p = picture_project(rate)
    frames = [(m.id, m.frame) for m in p.markers]
    tick_positions = []
    maps = [Candidate('Original', (4, 4), [Segment(F(0), F(0), F(120))]),
            mixed_map(), Candidate('Slower', (5, 8), [Segment(F(0), F(0), F(60))])]
    for index, candidate in enumerate(maps):
        folder = tmp_path / str(index)
        export_bundle(p, candidate, folder)
        mid = mido.MidiFile(folder / 'tempo_map.mid', charset='utf-8')
        assert mid.type == 0
        hits = [(t, e.text) for t, e in read_track_clock(mid) if e.type == 'marker']
        for (seconds, name), marker in zip(hits, p.markers[1:]):
            assert name == marker.label
            assert abs(seconds - p.time(marker.frame)) <= F(30, 9600 * 60)
        rows = json.loads((folder / 'markers.json').read_text('utf-8'))['markers']
        assert [(row['id'], row['frame']) for row in rows] == frames
        assert [(m.id, m.frame) for m in p.markers] == frames
        tick = 0
        positions = []
        for event in mid.tracks[0]:
            tick += event.time
            if event.type == 'marker':
                positions.append(tick)
        tick_positions.append(positions)
    # Beats move to serve fixed picture times when the chosen music map changes.
    assert tick_positions[0] != tick_positions[1] != tick_positions[2]
