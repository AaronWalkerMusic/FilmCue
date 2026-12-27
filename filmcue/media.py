"""Local-only media inspection and exact PTS-verified frame decoding."""
from dataclasses import dataclass
from fractions import Fraction as F
from pathlib import Path
import hashlib
import av
from .timing import Rate
from .solver import Cancelled

@dataclass
class MediaInfo:
    path: str
    rate: Rate
    pts: list[int]
    time_base: F
    width: int
    height: int
    audio: str
    timecode: str
    fingerprint: str
    start_seconds: F

def inspect_media(path,cancel=lambda:False,progress=lambda n:None):
    path=Path(path).resolve()
    if cancel(): raise Cancelled()
    if path.suffix.lower() not in ('.mov','.mp4','.m4v'): raise ValueError('Choose a local MOV or MP4 file.')
    if not path.is_file(): raise ValueError('Video file was not found. Relink it with Open video.')
    try:
        with av.open(str(path),options={'protocol_whitelist':'file'}) as container:
            if not container.streams.video: raise ValueError('No video stream was found.')
            stream=container.streams.video[0];stream.thread_count=2
            rate=stream.average_rate or stream.base_rate
            if rate is None: raise ValueError('Cannot determine frame rate.')
            try:rate=Rate(rate.numerator,rate.denominator)
            except ValueError as e:raise ValueError('Unsupported or variable frame rate. Use a standard constant-frame-rate proxy. '+str(e)) from e
            if stream.width*stream.height>4096*2160: raise ValueError('Preview supports video up to 4096×2160. Use a smaller local proxy.')
            pts=[];tb=F(stream.time_base)
            for frame in container.decode(stream):
                if cancel(): raise Cancelled()
                if frame.pts is None: raise ValueError('Video has frames without presentation timestamps.')
                if pts:
                    expected=F(len(pts))/rate.fps
                    if abs(F(frame.pts-pts[0])*tb-expected)>max(tb,F(1,1000000)):
                        raise ValueError('Variable frame rate or discontinuous timestamps detected. Use a constant-frame-rate MOV/MP4 proxy for reliable spotting.')
                    if frame.pts<=pts[-1]: raise ValueError('Non-increasing video timestamps.')
                pts.append(frame.pts)
                if len(pts)%120==0:progress(len(pts))
                if len(pts)>2_000_000:raise ValueError('Preview indexing limit reached (2 million frames).')
            if not pts: raise ValueError('No decodable video frames.')
            audio=', '.join(f'{s.codec_context.name} · {s.codec_context.sample_rate} Hz · {s.codec_context.layout.name}' for s in container.streams.audio) or 'No audio stream'
            tc=stream.metadata.get('timecode',container.metadata.get('timecode',''))
            for s in container.streams:
                if not tc:tc=s.metadata.get('timecode','')
            # Sample aspect ratio/rotation would differ between the exact and player views.
            if stream.sample_aspect_ratio not in (None,F(0),F(1)):
                raise ValueError('Non-square-pixel video needs a square-pixel proxy in this preview.')
            if any(getattr(side.type,'name','')=='DISPLAYMATRIX' for side in frame.side_data) or stream.metadata.get('rotate','0') not in ('0',''):
                raise ValueError('Rotated video needs an upright local proxy in this preview.')
            info=MediaInfo(str(path),rate,pts,tb,stream.width,stream.height,audio,tc,'',F(pts[0])*tb)
        digest=hashlib.sha256()
        with path.open('rb') as f:
            while chunk:=f.read(1024*1024):
                if cancel():raise Cancelled()
                digest.update(chunk)
        info.fingerprint=digest.hexdigest();return info
    except (av.FFmpegError,OSError) as e:raise ValueError(f'Cannot decode this local video: {e}') from e

class FrameReader:
    def __init__(self,info):
        self.info=info
        self.container=av.open(info.path,options={'protocol_whitelist':'file'})
        self.stream=self.container.streams.video[0];self.stream.thread_count=2

    def read(self,index):
        if not 0<=index<len(self.info.pts):raise ValueError('Frame is outside the scene.')
        target=self.info.pts[index]
        self.container.seek(target,stream=self.stream,backward=True,any_frame=False)
        for frame in self.container.decode(self.stream):
            if frame.pts==target:return frame
            if frame.pts is not None and frame.pts>target:break
        raise ValueError(f'Exact frame {index} could not be decoded; no approximate frame substituted.')

    def close(self):self.container.close()

def frame_image(frame):
    from PySide6.QtGui import QImage
    rgb=frame.reformat(format='rgb24')
    return QImage(bytes(rgb.planes[0]),rgb.width,rgb.height,rgb.planes[0].line_size,QImage.Format.Format_RGB888).copy()
