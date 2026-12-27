"""Sample-positioned guide click; video callbacks never schedule individual beats."""
from array import array
from bisect import bisect_right
from fractions import Fraction as F
from functools import lru_cache
from pathlib import Path
import copy,wave
from PySide6.QtCore import QObject,QIODevice,Signal,Slot
from PySide6.QtMultimedia import QAudioFormat,QAudioSink
from .clicks import click_at

RATE=48000

def pulse_events(candidate,settings,start,end):
    """Exact events in [start,end), including the first downbeat at cue zero."""
    if end<=0:return
    first=candidate.beat_at(max(F(0),start));last=candidate.beat_at(end)
    index=max(0,bisect_right(candidate.meters,first,key=lambda m:m.beat)-1)
    for i in range(index,len(candidate.meters)):
        meter=candidate.meters[i]
        if meter.beat>=last:return
        boundary=candidate.meters[i+1].beat if i+1<len(candidate.meters) else last
        unit=F(4,meter.meter[1]*settings.subdivisions)
        n=max(0,((first-meter.beat)/unit).__ceil__())
        beat=meter.beat+n*unit
        while beat<min(boundary,last):
            seconds=candidate.time_at(beat)
            if start<=seconds<end:yield seconds,click_at(candidate,settings,seconds)[1]
            beat+=unit

@lru_cache(maxsize=4)
def load_tones(directory):
    result={}
    for kind,level in [('downbeat',1.),('group',.8),('beat',.6),('subdivision',.32)]:
        with wave.open(str(Path(directory)/f'click_{kind}.wav'),'rb') as stream:
            if (stream.getnchannels(),stream.getsampwidth(),stream.getframerate())!=(1,2,RATE):raise ValueError('Guide tones must be 48 kHz mono PCM.')
            samples=array('h');samples.frombytes(stream.readframes(stream.getnframes()))
            result[kind]=tuple(round(v*level) for v in samples)
    return result

class ClickPcm:
    def __init__(self,candidate,settings,start,directory):
        self.candidate=candidate;self.settings=settings;self.origin=F(start);self.cursor=0
        self.tones=load_tones(str(directory));self.tail=max(map(len,self.tones.values()))

    def render(self,count):
        result=[0]*count;first=self.cursor;last=first+count
        # Include tone tails crossing a pull boundary and half-sample rounding.
        start=self.origin+F(first-self.tail-1,RATE);end=self.origin+F(last+1,RATE)
        for seconds,kind in pulse_events(self.candidate,self.settings,start,end):
            position=round((seconds-self.origin)*RATE)
            # Starting in the middle of a beat does not replay the preceding click.
            if position<0:continue
            tone=self.tones[kind];left=max(0,first-position);right=min(len(tone),last-position)
            for i in range(left,right):result[position+i-first]+=tone[i]
        self.cursor=last
        return array('h',(max(-32768,min(32767,v)) for v in result)).tobytes()

class ClickDevice(QIODevice):
    def __init__(self,renderer,samples,parent=None):
        super().__init__(parent);self.renderer=renderer;self.remaining=max(0,samples)*2;self.pending=b''
        self.open(QIODevice.OpenModeFlag.ReadOnly)
    def isSequential(self):return True
    def bytesAvailable(self):return self.remaining+super().bytesAvailable()
    def readData(self,size):
        size=min(size,self.remaining,65536)
        if size<=0:return b''
        if len(self.pending)<size:self.pending+=self.renderer.render((size-len(self.pending)+1)//2)
        result=self.pending[:size];self.pending=self.pending[size:];self.remaining-=len(result);return result

class GuideClickAudio(QObject):
    failed=Signal(str)
    def __init__(self,directory,parent=None):
        super().__init__(parent);self.directory=directory;self.device=None
        fmt=QAudioFormat();fmt.setSampleRate(RATE);fmt.setChannelCount(1);fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self.sink=QAudioSink(fmt,self);self.sink.setBufferSize(RATE*2*2)
        # Read the native state directly: Qt 6.12's compatibility QAudio enum
        # can differ from the QtAudio enum returned by the sink in PySide.
        self.sink.stateChanged.connect(self.state_changed)
    def start(self,candidate,settings,start,duration):
        self.stop()
        if not candidate.valid or not settings.volume or duration<=0:return
        renderer=ClickPcm(copy.deepcopy(candidate),copy.deepcopy(settings),start,self.directory)
        self.device=ClickDevice(renderer,round(duration*RATE),self)
        self.sink.setVolume(settings.volume/100);self.sink.start(self.device)
    def stop(self):
        self.sink.reset()
        if self.device:self.device.close();self.device.deleteLater();self.device=None
    @Slot()
    def state_changed(self):
        state=self.sink.state()
        if state.name=='StoppedState' and self.sink.error().name!='NoError':
            self.failed.emit('Guide click audio output failed: '+self.sink.error().name)
