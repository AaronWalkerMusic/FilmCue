"""Frame-exact visual cues shared by preview and local MOV rendering."""
from dataclasses import dataclass
from bisect import bisect_right
from fractions import Fraction as F
from pathlib import Path
import hashlib,json,shutil,tempfile,time
import av
from PySide6.QtCore import QRectF,Qt
from PySide6.QtGui import QPainter,QColor,QImage
from .media import inspect_media,frame_image
from .solver import Cancelled
from .visual_timing import punch_schedule, punch_timing, validate_visual_timing

@dataclass(frozen=True)
class CueEvent:
    marker_id: str
    kind: str
    progress: F
    color: str
    opacity: int
    size: int

def lead_frames(marker,rate):
    return max(1,(F(marker.streamer_lead)*rate.fps+F(1,2)).__floor__())

def cue_events(project,frame,candidate=None,strict=True):
    if not 0<=frame<project.frame_count:return []
    result=[]
    for m in sorted(project.markers,key=lambda m:(m.frame,m.id)):
        lead=lead_frames(m,project.rate)
        if m.streamer and m.frame-lead<=frame<=m.frame:
            result.append(CueEvent(m.id,'streamer',F(frame-m.frame+lead,lead),m.cue_color,m.cue_opacity,m.streamer_width))
        if m.punch:
            try:starts=punch_schedule(project,m,candidate)
            except ValueError:
                if strict:raise
                starts=(m.frame,)
            index=bisect_right(starts,frame)-1
            if index>=0 and frame<starts[index]+m.punch_frames:
                result.append(CueEvent(m.id,'punch',F(1),m.cue_color,m.cue_opacity,m.punch_size))
    return result

def paint_cues(painter,rect,events):
    painter.save();painter.setClipRect(rect);painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    for event in events:
        color=QColor(event.color);color.setAlphaF(event.opacity/100);painter.setBrush(color)
        if event.kind=='streamer':
            width=max(1,rect.width()*event.size/100)
            x=rect.left()+float(event.progress)*(rect.width()-width)
            painter.drawRect(QRectF(x,rect.top(),width,rect.height()))
        else:
            diameter=min(rect.width(),rect.height())*event.size/100
            painter.drawEllipse(QRectF(rect.center().x()-diameter/2,rect.center().y()-diameter/2,diameter,diameter))
    painter.restore()

def render_image(image,project,frame,candidate=None):
    result=image.convertToFormat(QImage.Format.Format_RGB888).copy()
    events=cue_events(project,frame,candidate)
    painter=QPainter(result);paint_cues(painter,QRectF(result.rect()),events);painter.end();return result

def cue_manifest(project,candidate=None):
    rows=[];warnings=[]
    for m in sorted(project.markers,key=lambda m:(m.frame,m.id)):
        if not m.streamer and not m.punch:continue
        lead=lead_frames(m,project.rate)
        timing=None;timing_error=None
        try:timing=punch_timing(project,m,candidate)
        except ValueError as exc:timing_error=str(exc);warnings.append(f'{m.label}: {exc}')
        if timing:warnings.extend(f'{m.label}: {warning}' for warning in timing.warnings)
        rows.append({'marker_id':m.id,'label':m.label,'hit_frame':m.frame,'source_timecode':project.timecode(m.frame),'streamer':m.streamer,'punch':m.punch,'requested_lead_seconds':str(F(m.streamer_lead)),'lead_frames':lead,'effective_lead_seconds':str(project.rate.seconds(lead)),'lead_rounding_ms':float((project.rate.seconds(lead)-F(m.streamer_lead))*1000),'visible_streamer_start':max(0,m.frame-lead) if m.streamer else None,'punch_frames':m.punch_frames,'visible_punch_end_exclusive':min(project.frame_count,m.frame+m.punch_frames) if m.punch else None,'color':m.cue_color,'opacity_percent':m.cue_opacity,'streamer_width_percent':m.streamer_width,'punch_diameter_percent':m.punch_size,
            'punch_mode':m.punch_mode,'punch_bars':m.punch_bars,'punch_pattern':m.punch_pattern,
            'punch_subdivisions':m.punch_subdivisions,'punch_start_frames':list(timing.frames) if timing else [],
            'pulse_timing_error':timing_error,'merged_frame_pulses':timing.merged_pulses if timing else 0,
            'score_pulses':[{'quarter_beat':str(beat),'cue_seconds':str(seconds),'frame':frame,
                'rounding_ms':float((project.time(frame)-seconds)*1000)} for beat,seconds,frame in timing.pulses] if timing else []})
        if m.streamer and m.frame-lead<0:warnings.append(f'{m.label}: streamer truncated by {lead-m.frame} frames at media start; hit is unchanged.')
        if m.punch and m.frame+m.punch_frames>project.frame_count:warnings.append(f'{m.label}: punch truncated at media end by {m.frame+m.punch_frames-project.frame_count} frames.')
    return {'markers':rows,'warnings':warnings,'frame_rate':f'{project.rate.numerator}/{project.rate.denominator}','drop_frame':project.rate.drop,'source_start_timecode':project.timecode(0),'cue_start_frame':project.cue_start,'lead_rounding':'Nearest frame, half upward, minimum one frame. Active from hit minus lead through hit inclusive. Endpoint is inside right edge on hit.','punch_interval':'Every pulse start inclusive, pulse start + duration exclusive; overlapping pulses merge visually and are clipped to media. The hit punch remains.','pulse_timing':'Selected valid tempo/meter map; nearest-frame rounding, half upward, performed once. Duplicate start frames collapse. Count-ins use score bars; an inside-bar hit includes its partial current bar. Beat pulses are clipped at cue start.','overlap':'Ascending (hit frame, persistent marker ID), later layers on top. Each marker paints streamer then punch.','geometry':'Streamer width is percent of picture width; punch diameter is percent of shorter picture dimension. Original picture size is retained.'}

class PcmSignature:
    """Decoded PCM samples and exact continuous runs, independent of packet grouping."""
    def __init__(self,offset):
        self.offset=offset;self.format=None;self.digests=[];self.runs=[]
    def update(self,frame):
        if frame.pts is None or not frame.sample_rate:raise ValueError('PCM audio has no verifiable sample timing.')
        descriptor=(frame.format.name,frame.sample_rate,frame.layout.name,len(frame.layout.channels))
        if self.format is None:
            self.format=descriptor;self.digests=[hashlib.sha256() for _ in frame.planes]
        if descriptor!=self.format:raise ValueError('PCM audio format changes within the source.')
        count=frame.samples*frame.format.bytes*(1 if frame.format.is_planar else len(frame.layout.channels))
        for digest,plane in zip(self.digests,frame.planes):digest.update(bytes(plane)[:count])
        tb=F(frame.time_base);start=(frame.pts-round(self.offset/tb))*tb;end=start+F(frame.samples,frame.sample_rate)
        if self.runs and self.runs[-1][1]==start:
            self.runs[-1][1]=end;self.runs[-1][2]+=frame.samples
        else:self.runs.append([start,end,frame.samples])
    def result(self):
        return {'verification':'Decoded PCM samples and exact contiguous sample timeline','format':self.format,'sample_sha256':[d.hexdigest() for d in self.digests],'runs':[{'start_seconds':str(a),'end_seconds':str(b),'samples':n} for a,b,n in self.runs]}

def audio_signature(path,offset=F(0),cancel=lambda:False):
    """Verify PCM by samples/timeline; compressed audio by payload and packet timing."""
    result=[]
    with av.open(str(path),options={'protocol_whitelist':'file'}) as container:
        streams=list(container.streams.audio);digests={s.index:hashlib.sha256() for s in streams};timing={s.index:hashlib.sha256() for s in streams};counts={s.index:0 for s in streams}
        if not streams:return [] # PyAV demux([]) means ALL streams, not no streams.
        pcm={s.index:PcmSignature(offset) for s in streams if s.codec_context.name.startswith('pcm_')}
        for packet in container.demux(streams):
            if cancel():raise Cancelled()
            if packet.stream.index in pcm:
                for frame in packet.decode():pcm[packet.stream.index].update(frame)
                continue
            if not packet.size:continue
            s=packet.stream;tb=F(packet.time_base);shift=round(offset/tb)
            pts=None if packet.pts is None else (packet.pts-shift)*tb
            dts=None if packet.dts is None else (packet.dts-shift)*tb
            digests[s.index].update(bytes(packet));timing[s.index].update(f'{pts}|{dts}|{packet.duration*tb}\n'.encode());counts[s.index]+=1
        for s in streams:
            checked=pcm[s.index].result() if s.index in pcm else {'verification':'Compressed payload and exact relative packet timing','packets':counts[s.index],'payload_sha256':digests[s.index].hexdigest(),'relative_timing_sha256':timing[s.index].hexdigest()}
            result.append({'codec':s.codec_context.name,'sample_rate':s.codec_context.sample_rate,'layout':s.codec_context.layout.name,**checked})
    return result

def _video_frame(image,index,rate):
    image=image.convertToFormat(QImage.Format.Format_RGB888);frame=av.VideoFrame(image.width(),image.height(),'rgb24')
    source=bytes(image.constBits());stride=frame.planes[0].line_size;row_bytes=image.width()*3;dest=bytearray(stride*image.height())
    for row in range(image.height()):dest[row*stride:row*stride+row_bytes]=source[row*image.bytesPerLine():row*image.bytesPerLine()+row_bytes]
    frame.planes[0].update(dest);frame.pts=index;frame.time_base=1/rate.fps;return frame

def publish_new_folder(staging,folder,cancel):
    # Windows can briefly deny directory rename just after media handles close.
    # Retry only that error, never replace an existing output, and remain cancellable.
    for attempt in range(6):
        if cancel():raise Cancelled()
        if folder.exists():raise FileExistsError('Cue-video destination already exists; no output replaced.')
        try:staging.rename(folder);return
        except PermissionError:
            if attempt==5:raise
            time.sleep(.05*2**attempt)

def render_cue_video(project,folder,cancel=lambda:False,progress=lambda n:None):
    project.validate();folder=Path(folder).resolve()
    if folder.exists():raise FileExistsError('Choose a new cue-video folder; existing outputs are preserved.')
    if cancel():raise Cancelled()
    candidate=validate_visual_timing(project)
    info=inspect_media(project.media_path,cancel)
    if info.rate.fps!=project.rate.fps or len(info.pts)!=project.frame_count:raise ValueError('Source media timing differs from the project; render cancelled.')
    if project.media_fingerprint and info.fingerprint!=project.media_fingerprint:raise ValueError('Source media bytes differ from the saved project; render cancelled.')
    if info.width%2 or info.height%2:raise ValueError('H.264 cue-video export requires even picture dimensions. Use an even-sized local proxy.')
    original_audio=audio_signature(info.path,info.start_seconds,cancel)
    folder.parent.mkdir(parents=True,exist_ok=True);staging=Path(tempfile.mkdtemp(prefix='.filmcue-render-',dir=folder.parent));output=staging/'cue_video.mov'
    audio_rounding=F(0);count=0
    try:
        with av.open(info.path,options={'protocol_whitelist':'file'}) as source,av.open(str(output),'w',format='mov',options={'avoid_negative_ts':'disabled'}) as destination:
            video_in=source.streams.video[0];video_in.thread_count=2
            video_out=destination.add_stream('libx264',rate=project.rate.fps);video_out.width=info.width;video_out.height=info.height;video_out.pix_fmt='yuv420p';video_out.thread_count=2;video_out.options={'crf':'18','preset':'fast'};video_out.metadata['timecode']=project.timecode(0)
            audio_map={s.index:destination.add_stream_from_template(s) for s in source.streams.audio}
            for packet in source.demux([video_in]+list(source.streams.audio)):
                if cancel():raise Cancelled()
                if packet.stream.index==video_in.index:
                    for frame in packet.decode():
                        if cancel():raise Cancelled()
                        if count>=len(info.pts) or frame.pts!=info.pts[count]:raise ValueError('Source PTS changed during render.')
                        rendered=render_image(frame_image(frame),project,count,candidate)
                        for encoded in video_out.encode(_video_frame(rendered,count,project.rate)):destination.mux(encoded)
                        count+=1
                        if count%12==0:progress(count)
                elif packet.size:
                    tb=F(packet.time_base);shift=round(info.start_seconds/tb);audio_rounding=max(audio_rounding,abs(shift*tb-info.start_seconds))
                    if packet.pts is not None:packet.pts-=shift
                    if packet.dts is not None:packet.dts-=shift
                    packet.stream=audio_map[packet.stream.index];destination.mux(packet)
            for packet in video_out.encode():destination.mux(packet)
        if count!=project.frame_count:raise ValueError('Rendered frame count differs from source.')
        progress(count)
        verified=inspect_media(output,cancel)
        if verified.rate.fps!=project.rate.fps or len(verified.pts)!=count or verified.start_seconds!=0:raise ValueError('Rendered video timing verification failed.')
        rendered_audio=audio_signature(output,F(0),cancel)
        if rendered_audio!=original_audio:raise ValueError('Copied audio payload or relative timing verification failed; no output published.')
        report={'video_frames':count,'frame_rate':str(project.rate.fps),'video_codec':'H.264 / yuv420p / CRF 18','container':'MOV','source_sha256':info.fingerprint,'rendered_sha256':verified.fingerprint,'audio_verified':True,'audio_streams':rendered_audio,'audio_method':'Original audio packets copied without encoding. PCM checked by decoded sample hashes and exact sample timeline, including gaps; compressed audio checked by payload and relative packet timing hashes.','audio_timestamp_rounding_ms':float(audio_rounding*1000),'source_first_video_pts_seconds':str(info.start_seconds),'output_first_video_pts_seconds':'0','cues':cue_manifest(project,candidate)}
        (staging/'cue_video_report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8')
        if cancel():raise Cancelled()
        publish_new_folder(staging,folder,cancel);return report
    except av.FFmpegError as e:raise ValueError(f'Local cue-video render failed: {e}. Source media is unchanged.') from e
    finally:
        if staging.exists():shutil.rmtree(staging)
