from fractions import Fraction as F
import json
import mido
import pytest

from filmcue.exports import export_bundle, read_midi
from filmcue.model import Project, Marker
from filmcue.solver import Candidate, Segment, MeterChange, Cancelled
from filmcue.timing import Rate


def project_and_map():
    p = Project(rate=Rate(30000, 1001, True), frame_count=1000, source_start=107892,
        cue_start=60, markers=[Marker(frame=30, label='Before'),
            Marker(frame=60, label='Cue'), Marker(frame=183, label='<Reveal & return>'),
            Marker(frame=650, label='End')])
    c = Candidate('Mixed', (4, 4), [Segment(F(0), F(0), F(120)), Segment(F(4), F(2), F(90))],
        meters=[MeterChange(F(0), (4, 4)), MeterChange(F(4), (7, 8))])
    return p, c


def test_cubase_package_uses_verified_midi_without_conversion_and_exact_picture_guide(tmp_path):
    p, c = project_and_map()
    export_bundle(p, c, tmp_path / 'standard')
    report = export_bundle(p, c, tmp_path / 'cubase', target='cubase')
    assert (tmp_path / 'standard/tempo_map.mid').read_bytes() == (tmp_path / 'cubase/tempo_map.mid').read_bytes()
    raw = mido.MidiFile(tmp_path / 'cubase/tempo_map.mid', charset='utf-8')
    assert raw.type == 0 and len(raw.tracks) == 1
    assert len(read_midi(tmp_path / 'cubase/tempo_map.mid')['markers']) == 3
    assert [(e.numerator, e.denominator) for e in raw.tracks[0] if e.type == 'time_signature'] == [(4, 4), (7, 8)]
    assert report['target_daw'] == 'cubase'
    assert report['daw_handoff']['native_time_lock_applied'] is False
    guide = (tmp_path / 'cubase/IMPORT_INTO_CUBASE.html').read_text('utf-8')
    for text in ['Import Markers', 'Import to Left Locator', 'Ignore Master Track Events on Merge',
                 'Linear', '29.97', 'drop-frame', p.timecode(p.cue_start), p.timecode(183),
                 '&lt;Reveal &amp; return&gt;', '3 markers', 'OFF']:
        assert text in guide
    assert '<Reveal & return>' not in guide
    assert p.timecode(30) not in guide  # pre-cue hit is not presented as an imported marker
    rows = json.loads((tmp_path / 'cubase/markers.json').read_text('utf-8'))['markers']
    assert len(rows) == 4  # still preserved as picture notes
    page = (tmp_path / 'cubase/spotting_report.html').read_text('utf-8')
    assert 'IMPORT_INTO_CUBASE.html' in page


def test_cubase_unknown_target_cancellation_and_existing_outputs_are_safe(tmp_path):
    p, c = project_and_map()
    with pytest.raises(ValueError, match='target'):
        export_bundle(p, c, tmp_path / 'invalid', target='typo')
    assert not (tmp_path / 'invalid').exists()
    with pytest.raises(Cancelled):
        export_bundle(p, c, tmp_path / 'cancelled', target='cubase', cancel=lambda: True)
    assert not (tmp_path / 'cancelled').exists()
    folder = tmp_path / 'existing'
    folder.mkdir()
    (folder / 'keep.txt').write_text('keep')
    with pytest.raises(FileExistsError):
        export_bundle(p, c, folder, target='cubase')
    assert (folder / 'keep.txt').read_text() == 'keep'
