from fractions import Fraction as F
import copy
import struct
import mido
import pytest
from filmcue.model import Project, Marker, ManualOverride, MusicPosition
from filmcue.solver import Candidate, Segment, MeterChange, evaluate
from filmcue.storage import set_selected_map, selected_candidate, project_data
from filmcue.exports import export_bundle
from filmcue.midi_import import preview_midi_map, project_with_imported_map


def write_map(tmp_path, *, kind=1, tempos=None, meters=None):
    path=tmp_path/'return.mid'; mid=mido.MidiFile(type=kind,ticks_per_beat=480)
    track=mido.MidiTrack();mid.tracks.append(track)
    events=[(tick,mido.MetaMessage('set_tempo',tempo=tempo)) for tick,tempo in (tempos or [(0,500000)])]
    events += [(tick,mido.MetaMessage('time_signature',numerator=n,denominator=d)) for tick,n,d in (meters or [(0,4,4)])]
    last=0
    for tick,msg in sorted(events,key=lambda x:x[0]):track.append(msg.copy(time=tick-last));last=tick
    track.append(mido.MetaMessage('marker',text='DAW marker',time=480))
    mid.save(path);return path


def test_type1_return_preserves_picture_hits_and_integrates_tempo_and_meter(tmp_path):
    p=Project(frame_count=500,cue_start=24,markers=[Marker(frame=72,label='Picture')]);before=copy.deepcopy(project_data(p))
    path=write_map(tmp_path,tempos=[(0,500000),(1920,1000000)],meters=[(0,4,4),(1920,7,8)])
    preview=preview_midi_map(path,p)
    assert preview.candidate.time_at(F(5))==3
    assert preview.candidate.meter_at(F(5))==(7,8)
    assert preview.markers[0]['text']=='DAW marker'
    assert project_data(p)==before
    new=project_with_imported_map(p,preview)
    assert new.markers==p.markers and new.cue_start==24
    assert selected_candidate(new).time_at(F(5))==3
    assert project_data(p)==before


def test_required_conflict_blocks_apply_and_stale_preview_rejected(tmp_path):
    p=Project(markers=[Marker(frame=12,locked=True,target='downbeat')])
    preview=preview_midi_map(write_map(tmp_path),p)
    assert not preview.candidate.valid
    with pytest.raises(ValueError,match='requirements'):project_with_imported_map(p,preview)
    p.markers=[];preview=preview_midi_map(write_map(tmp_path),p)
    p.cue_start=1
    with pytest.raises(ValueError,match='changed'):project_with_imported_map(p,preview)


def test_meter_limit_matches_saved_project_cap(tmp_path):
    path=write_map(tmp_path,meters=[(1920*i,4,4) for i in range(1001)])
    with pytest.raises(ValueError,match='1,000 meter'):preview_midi_map(path,Project())


def test_unchanged_export_recovers_exact_manual_tempo_without_relaxing_rules(tmp_path):
    p=Project(manual_overrides=[ManualOverride(start=MusicPosition(),end=MusicPosition(kind='cue_end'),bpm=F(90))])
    c=Candidate('Exact90',(4,4),[Segment(F(0),F(0),F(90))]);evaluate(c,p);set_selected_map(p,c)
    export_bundle(p,c,tmp_path/'package')
    result=preview_midi_map(tmp_path/'package/tempo_map.mid',p)
    assert result.matched_current_map and result.candidate.segments[0].bpm==90
    assert selected_candidate(project_with_imported_map(p,result)).valid
    altered=preview_midi_map(write_map(tmp_path,tempos=[(0,500000)]),p)
    assert not altered.candidate.valid


@pytest.mark.parametrize('kind', [0,1])
def test_supported_types(tmp_path,kind):
    assert preview_midi_map(write_map(tmp_path,kind=kind),Project()).candidate.valid


def test_async_type2_and_off_bar_meter_rejected(tmp_path):
    with pytest.raises(ValueError,match='Type 0 or Type 1'):preview_midi_map(write_map(tmp_path,kind=2),Project())
    with pytest.raises(ValueError,match='bar boundaries'):preview_midi_map(write_map(tmp_path,meters=[(0,4,4),(480,3,4)]),Project())


def test_ambiguous_conductor_events_rejected(tmp_path):
    path=write_map(tmp_path);mid=mido.MidiFile(path);mid.tracks.append(mido.MidiTrack([mido.MetaMessage('set_tempo',tempo=600000)]));mid.save(path)
    with pytest.raises(ValueError,match='Conflicting tempo'):preview_midi_map(path,Project())


def test_smpte_division_and_unbounded_variable_length_quantity_rejected(tmp_path):
    path=write_map(tmp_path);raw=bytearray(path.read_bytes());raw[12:14]=struct.pack('>h',-6360);path.write_bytes(raw)
    with pytest.raises(ValueError,match='SMPTE'):preview_midi_map(path,Project())
    payload=b'\x81'*5+b'\x00\xff\x2f\x00'
    path.write_bytes(b'MThd'+struct.pack('>IHHH',6,0,1,480)+b'MTrk'+struct.pack('>I',len(payload))+payload)
    with pytest.raises(ValueError,match='variable-length'):preview_midi_map(path,Project())


def test_size_limit_and_missing_initial_defaults_are_explicit(tmp_path):
    path=tmp_path/'large.mid'
    with path.open('wb') as f:f.seek(8*1024*1024);f.write(b'!')
    with pytest.raises(ValueError,match='8 MB'):preview_midi_map(path,Project())
    mid=mido.MidiFile();mid.tracks.append(mido.MidiTrack([mido.Message('note_on',note=60)]));mid.save(path)
    result=preview_midi_map(path,Project())
    assert result.candidate.segments[0].bpm==120 and result.candidate.meter==(4,4)
    assert any('120' in x for x in result.warnings) and any('4/4' in x for x in result.warnings)
    assert result.ignored_events==1
