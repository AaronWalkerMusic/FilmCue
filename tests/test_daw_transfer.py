from fractions import Fraction as F
import json
import pytest
from filmcue.model import Project,Marker
from filmcue.solver import Candidate,Segment,evaluate
from filmcue.storage import set_selected_map
from filmcue.exports import export_bundle
from filmcue.daw_transfer import transfer_plan,write_transfer_files


def fixture():
    p=Project(cue_start=24,source_start=86400,markers=[Marker(frame=0,label='Before'),Marker(frame=72,label='<Reveal>')])
    c=Candidate('Selected',(4,4),[Segment(F(0),F(0),F(120))]);evaluate(c,p);set_selected_map(p,c)
    return p,c


@pytest.mark.parametrize('target',['protools','cubase','logic','standard'])
def test_every_target_keeps_markers_in_one_midi_and_supplies_a_honest_plan(tmp_path,target):
    p,c=fixture();report=export_bundle(p,c,tmp_path/target,target=target)
    plan=json.loads((tmp_path/target/'DAW_TRANSFER.json').read_text('utf-8'))
    assert plan['midi_file']=='tempo_map.mid'
    assert plan['cue_source_timecode']==p.timecode(24)
    assert len(plan['markers'])==1 and plan['excluded_before_cue']==1
    assert plan['native_time_lock_applied'] is False and plan['host_import_verified'] is False
    assert plan['midi_sha256'] and report['transfer_guide']=='DAW_TRANSFER.html'
    text=(tmp_path/target/'DAW_TRANSFER.html').read_text('utf-8')
    assert '&lt;Reveal&gt;' in text and '<Reveal>' not in text
    assert 'tempo_map.mid' in text and p.timecode(72) in text
    assert not list((tmp_path/target).glob('*markers*.mid'))


def test_invalid_or_stale_map_cannot_produce_transfer_plan():
    p,c=fixture();p.markers[1].frame=73;p.markers[1].locked=True;p.markers[1].target='downbeat'
    with pytest.raises(ValueError):transfer_plan(p,c,'protools')


def test_target_guides_explain_different_native_time_locks(tmp_path):
    p,c=fixture()
    for target,needle in [('protools','Absolute'),('cubase','Linear'),('logic','Lock SMPTE Position')]:
        export_bundle(p,c,tmp_path/target,target=target)
        assert needle in (tmp_path/target/'DAW_TRANSFER.html').read_text('utf-8')
