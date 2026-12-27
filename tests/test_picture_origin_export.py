from fractions import Fraction as F
import copy
import json
import mido
import pytest
from filmcue.exports import export_bundle, quantized_map
from filmcue.model import Project, Marker
from filmcue.solver import Candidate, Segment, MeterChange, evaluate
from filmcue.storage import project_data, set_selected_map
from filmcue.timing import Rate
from filmcue.midi_import import preview_midi_map


def clock(path):
    mid=mido.MidiFile(path,charset='utf-8');seconds=F(0);tempo=500000;tick=0;events=[]
    assert mid.type==0 and len(mid.tracks)==1
    for msg in mid.tracks[0]:
        seconds+=F(msg.time*tempo,mid.ticks_per_beat*1_000_000);tick+=msg.time
        if msg.type=='set_tempo':tempo=msg.tempo
        events.append((seconds,F(tick,mid.ticks_per_beat),msg))
    return events


def fixture(rate=Rate(24000,1001),cue=89,source=0):
    p=Project(rate=rate,frame_count=4000,cue_start=cue,source_start=source,
        markers=[Marker(frame=cue,label='Cue',target='downbeat',locked=True),
                 Marker(frame=cue+240,label='Hit',target='free'),
                 Marker(frame=3999,label='End',target='free')])
    c=Candidate('Study',(5,8),[Segment(F(0),F(0),F(100)),
        Segment(F(5),F(3),F(101)),Segment(F(17,2),F(3)+F(210,101),F(99))],
        meters=[MeterChange(F(0),(5,8)),MeterChange(F(5),(7,8)),MeterChange(F(17,2),(3,4))])
    evaluate(c,p);set_selected_map(p,c)
    return p,c


@pytest.mark.parametrize('rate',[Rate(24),Rate(25),Rate(30),Rate(48),Rate(50),Rate(60),
    Rate(24000,1001),Rate(30000,1001,True),Rate(60000,1001,True)])
def test_protools_retains_picture_delay_for_entire_conductor_and_markers(tmp_path,rate):
    p,c=fixture(rate);before=copy.deepcopy(project_data(p));q=quantized_map(c)
    report=export_bundle(p,c,tmp_path/'pt',target='protools');events=clock(tmp_path/'pt/tempo_map.mid')
    lead=p.rate.seconds(p.cue_start)
    markers=[(t,b,m) for t,b,m in events if m.type=='marker']
    assert markers[0][0]==lead
    cue_beat=markers[0][1]
    assert cue_beat>0 and cue_beat/F(5,2)==int(cue_beat/F(5,2))
    assert markers[0][2].text=='Cue'
    for (seconds,beat,msg),marker in zip(markers,p.markers):
        assert msg.text==marker.label
        assert abs(seconds-p.rate.seconds(marker.frame))<=F(30,9600*99)
    assert [(t,b,m.tempo) for t,b,m in events if m.type=='set_tempo' and b>=cue_beat]==[
        (lead+s.seconds,cue_beat+s.beat,round(F(60_000_000)/s.bpm)) for s in q.segments]
    assert [(t,b,m.numerator,m.denominator) for t,b,m in events if m.type=='time_signature' and b>=cue_beat]==[
        (lead+q.time_at(m.beat),cue_beat+m.beat,*m.meter) for m in q.meters]
    assert [m.type for t,b,m in events if b==cue_beat]==['time_signature','set_tempo','marker']
    assert report['midi_placement']['origin']=='picture_start'
    assert report['midi_placement']['lead_in_seconds_exact']==str(lead)
    assert report['max_marker_drift_ms']<0.1
    assert project_data(p)==before


def test_protools_plan_and_guides_tell_user_to_import_at_picture_start(tmp_path):
    p,c=fixture(source=86400)
    report=export_bundle(p,c,tmp_path/'pt',target='protools')
    plan=json.loads((tmp_path/'pt/DAW_TRANSFER.json').read_text('utf-8'))
    assert plan['midi_start_timecode']==p.timecode(0)
    assert plan['cue_source_timecode']==p.timecode(89)
    assert plan['midi_placement']==report['midi_placement']
    guide=(tmp_path/'pt/DAW_TRANSFER.html').read_text('utf-8')
    assert 'picture start' in guide and 'Session Start' in guide
    assert 'Align the MIDI start to the cue source timecode' not in guide
    assert plan['native_time_lock_applied'] is False


def test_own_picture_origin_return_removes_lead_in_once_and_recovers_exact_map(tmp_path):
    p,c=fixture();before=copy.deepcopy(project_data(p))
    export_bundle(p,c,tmp_path/'pt',target='protools')
    preview=preview_midi_map(tmp_path/'pt/tempo_map.mid',p)
    assert preview.matched_current_map and preview.candidate.valid
    assert preview.candidate.segments==c.segments and preview.candidate.meters==c.meters
    assert preview.markers[0]['file_frame']==p.cue_start
    assert project_data(p)==before


def test_zero_cue_needs_no_padding_and_other_targets_keep_cue_origin(tmp_path):
    p,c=fixture(cue=0)
    report=export_bundle(p,c,tmp_path/'zero',target='protools')
    assert report['midi_placement']['lead_in_bars']==0
    assert len([m for t,b,m in clock(tmp_path/'zero/tempo_map.mid') if m.type=='set_tempo'])==len(c.segments)
    p,c=fixture()
    for target in ('standard','cubase','logic'):
        report=export_bundle(p,c,tmp_path/target,target=target)
        assert report['midi_placement']['origin']=='cue_start'
        assert next(t for t,b,m in clock(tmp_path/target/'tempo_map.mid') if m.type=='marker')==0
