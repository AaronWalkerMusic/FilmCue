"""Bounded audio slices for frame audition, independent of picture playback."""
from array import array
from fractions import Fraction as F
import threading
import av
from PySide6.QtCore import QThread,Signal

SAMPLE_RATE=48000
WINDOW_SAMPLES=5760  # 120 ms; enough to identify a transient or syllable.

class AudioScrubReader:
    def __init__(self,info):
        self.info=info
        self.container=av.open(info.path,options={'protocol_whitelist':'file'})
        self.stream=next(iter(self.container.streams.audio),None)

    def read(self,index):
        if self.stream is None:return b''
        start=self.info.start_seconds+self.info.rate.seconds(index)
        stop=start+F(WINDOW_SAMPLES,SAMPLE_RATE)
        stream=self.stream
        self.container.seek(int(start/stream.time_base),stream=stream,backward=True)
        resampler=av.AudioResampler(format='s16',layout='stereo',rate=SAMPLE_RATE)
        result=bytearray(WINDOW_SAMPLES*4)
        for decoded in self.container.decode(stream):
            if decoded.pts is None:continue
            for frame in resampler.resample(decoded):
                if frame.pts is None:continue
                frame_start=F(frame.pts)*frame.time_base
                offset=round((frame_start-start)*SAMPLE_RATE)
                left=max(0,-offset);right=min(frame.samples,WINDOW_SAMPLES-offset)
                if right>left:
                    data=bytes(frame.planes[0])
                    result[(offset+left)*4:(offset+right)*4]=data[left*4:right*4]
            if F(decoded.pts)*decoded.time_base>=stop:break
        # Fade each boundary to avoid a click introduced by the audition window.
        samples=array('h');samples.frombytes(result);fade=240
        for i in range(fade):
            gain=i/fade
            for channel in range(2):
                samples[2*i+channel]=int(samples[2*i+channel]*gain)
                end=2*(WINDOW_SAMPLES-1-i)+channel;samples[end]=int(samples[end]*gain)
        return samples.tobytes()

    def close(self):self.container.close()

class ScrubDecoder(QThread):
    ready=Signal(int,object);failed=Signal(str)
    def __init__(self,info):
        super().__init__();self.info=info;self.condition=threading.Condition();self.pending=None;self.stopping=False
    def request(self,token,frame):
        with self.condition:self.pending=(token,frame);self.condition.notify()
    def stop(self):
        with self.condition:self.stopping=True;self.condition.notify()
    def run(self):
        reader=None
        try:
            reader=AudioScrubReader(self.info)
            while True:
                with self.condition:
                    while self.pending is None and not self.stopping:self.condition.wait()
                    if self.stopping:return
                    token,frame=self.pending;self.pending=None
                data=reader.read(frame)
                with self.condition:
                    if self.stopping:return
                    if self.pending is not None:continue
                self.ready.emit(token,data)
        except Exception as exc:self.failed.emit(str(exc))
        finally:
            if reader:reader.close()
