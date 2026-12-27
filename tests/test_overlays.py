from fractions import Fraction as F
from pathlib import Path
import hashlib
import av
import pytest
from filmcue.model import Project,Marker
from filmcue.timing import Rate
from filmcue.storage import save_project,load_project
from filmcue.overlays import cue_events,cue_manifest,render_image,render_cue_video,audio_signature
from filmcue.media import inspect_media,FrameReader,frame_image
from filmcue.solver import Cancelled

ROOT=Path(__file__).resolve().parents[1]

def test_fractional_lead_endpoint_punch_and_offsets():
    p=Project(rate=Rate(30000,1001,True),frame_count=90,source_start=107892,cue_start=10,markers=[Marker(frame=60,label='Hit',streamer=True,punch=True,streamer_lead='2')])
    assert cue_events(p,0)[0].progress==0
    assert cue_events(p,30)[0].progress==F(1,2)
    events=cue_events(p,60)
    assert [e.kind for e in events]==['streamer','punch'] and events[0].progress==1
    assert cue_events(p,61)==[]
    row=cue_manifest(p)['markers'][0]
    assert row['lead_frames']==60 and row['effective_lead_seconds']=='1001/500'
    assert row['hit_frame']==60 and row['source_timecode']=='01:00:02;00'

def test_boundaries_disabled_and_deterministic_overlap():
    a=Marker(frame=1,streamer=True,punch=True,streamer_lead='2',punch_frames=3,id='b')
    b=Marker(frame=2,punch=True,punch_frames=3,id='a')
    disabled=Marker(frame=2,id='c')
    p=Project(frame_count=4,markers=[b,disabled,a])
    assert [(e.marker_id,e.kind) for e in cue_events(p,2)]==[('b','punch'),('a','punch')]
    assert len(cue_events(p,3))==2 and cue_events(p,4)==[]
    warnings=cue_manifest(p)['warnings']
    assert any('47' in x and 'start' in x for x in warnings)
    assert any('end' in x for x in warnings)

def test_save_reopen_and_validation_of_visual_cues(tmp_path):
    p=Project(markers=[Marker(frame=80,streamer=True,punch=True,streamer_lead='3/2',cue_color='#ff2200',cue_opacity=70,punch_size=25,punch_frames=2)])
    save_project(p,tmp_path/'cues.filmcue');q=load_project(tmp_path/'cues.filmcue');assert p==q
    q.markers[0].cue_color='not-a-color'
    with pytest.raises(ValueError):q.validate()

@pytest.mark.parametrize('name,hit,source,cue',[('fractional_2997.mov',60,107892,10),('arrival_24.mp4',48,86400,12)])
def test_rendered_pixels_timing_audio_and_immutable_source(tmp_path,name,hit,source,cue):
    path=ROOT/'demo'/name;meta=inspect_media(path);before=hashlib.sha256(path.read_bytes()).hexdigest()
    p=Project(media_path=str(path),media_fingerprint=meta.fingerprint,rate=Rate(meta.rate.numerator,meta.rate.denominator,name.endswith('.mov')),frame_count=len(meta.pts),source_start=source,cue_start=cue,markers=[Marker(frame=hit,streamer=True,punch=True,streamer_lead='1',cue_color='#ff0000',punch_size=30)])
    report=render_cue_video(p,tmp_path/'render')
    output=tmp_path/'render'/'cue_video.mov';out=inspect_media(output)
    assert out.rate.fps==p.rate.fps and len(out.pts)==p.frame_count
    reader=FrameReader(out)
    # Independent pixel checks at full-opacity cue geometry, away from text/figure.
    on=frame_image(reader.read(hit));after=frame_image(reader.read(hit+1));pre=frame_image(reader.read(hit-1))
    red=lambda im,x,y:im.pixelColor(x,y).red()>220 and im.pixelColor(x,y).green()<45
    assert red(on,320,180) and red(on,637,100)
    assert not red(pre,320,180) and not red(after,320,180) and not red(after,637,100)
    reader.close()
    assert hashlib.sha256(path.read_bytes()).hexdigest()==before
    assert report['video_frames']==p.frame_count
    assert report['audio_verified']
    assert audio_signature(path,meta.start_seconds)==audio_signature(output,F(0))

def test_cancelled_render_and_existing_output_preserved(tmp_path):
    p=Project(media_path=str(ROOT/'demo'/'fractional_2997.mov'),rate=Rate(30000,1001),frame_count=90,markers=[Marker(frame=60,punch=True)])
    dest=tmp_path/'existing';dest.mkdir();(dest/'keep').write_text('unchanged')
    with pytest.raises(FileExistsError):render_cue_video(p,dest)
    assert (dest/'keep').read_text()=='unchanged'
    with pytest.raises(Cancelled):render_cue_video(p,tmp_path/'cancel',cancel=lambda:True)
    assert not (tmp_path/'cancel').exists()

def test_pcm_signature_ignores_packet_groups_but_detects_gap_and_sample_change():
    from filmcue.overlays import PcmSignature
    def signature(groups,gap=0,changed=False):
        state=PcmSignature(F(5));cursor=0
        for n in groups:
            frame=av.AudioFrame(format='s16',layout='stereo',samples=n)
            frame.sample_rate=48000;frame.time_base=F(1,48000);frame.pts=240000+cursor+(gap if cursor else 0)
            frame.planes[0].update(bytes([1 if changed else 0])*frame.planes[0].buffer_size)
            state.update(frame);cursor+=n
        return state.result()
    assert signature([1000,2000])==signature([1500,1500])
    assert signature([1000,2000])!=signature([1000,2000],gap=48)
    assert signature([1000,2000])!=signature([1000,2000],changed=True)

def test_publish_retries_transient_lock_and_honors_cancel(tmp_path,monkeypatch):
    from filmcue.overlays import publish_new_folder
    source=tmp_path/'staging';source.mkdir();(source/'movie').write_bytes(b'verified output')
    target=tmp_path/'result';rename=Path.rename;calls=[]
    def transient(path,dest):
        calls.append(path)
        if len(calls)<3:raise PermissionError('transient Windows lock')
        return rename(path,dest)
    monkeypatch.setattr(Path,'rename',transient)
    publish_new_folder(source,target,lambda:False)
    assert len(calls)==3 and (target/'movie').read_bytes()==b'verified output'
    calls.clear();source.mkdir()
    with pytest.raises(Cancelled):publish_new_folder(source,tmp_path/'cancel',lambda:bool(calls))
    assert source.exists() and not (tmp_path/'cancel').exists()
