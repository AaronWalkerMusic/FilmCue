"""Deterministic narrative colors and a picture-external preview surround."""
from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction as F
import colorsys
import hashlib
import math
from .model import PRIORITIES


DEFAULT_MOODS={'warmth':'#eda658','fear':'#9765d4','grief':'#628cca',
    'joy':'#f0cc55','wonder':'#5dd4c0','unease':'#db6c91'}
DEFAULT_SUBTEXTS={
    'Hidden danger':'#c94b63','Secret hope':'#d6b858','Unspoken love':'#d783a7',
    'Suppressed grief':'#677da8','Lingering guilt':'#9382a4','Buried shame':'#9e6b83',
    'Growing suspicion':'#a99352','Concealed anger':'#c66b47','Quiet resentment':'#aa7659',
    'Impending betrayal':'#9f5b91','Deception':'#8e68b8','Distrust':'#7a8062',
    'Vulnerability':'#b59ec4','Emotional distance':'#7695af','Loneliness':'#6587ac',
    'Longing':'#b080b6','Nostalgia':'#bd966a','Unresolved tension':'#9a73bf',
    'Fragile trust':'#7eaea3','Private joy':'#d2b45f','Protective instinct':'#76aa8e',
    'Inner conflict':'#96749c','Moral doubt':'#969371','Power struggle':'#b76c68',
    'Loss of control':'#bd6487','Determination beneath doubt':'#bb945c',
    'Acceptance':'#83a798','Hidden tenderness':'#c8969c'}
TRANSPARENT=(F(0),F(0),F(0),F(0))


def palette_key(text):return text.strip().casefold()


def color_for(project,layer,text):
    """Resolve a named palette color, or a stable color for a custom term."""
    key=palette_key(text)
    if not key:return None
    if layer not in ('mood','subtext','intention','tension'):raise ValueError('Unknown narrative color layer.')
    palette=getattr(project,layer+'_colors')
    if key in palette:return palette[key].lower()
    # Saved files may contain noncanonical keys; first normalize their spelling.
    for term,color in palette.items():
        if palette_key(term)==key:return color.lower()
    if layer=='mood' and key in DEFAULT_MOODS:return DEFAULT_MOODS[key]
    if layer=='subtext':
        for term,color in DEFAULT_SUBTEXTS.items():
            if palette_key(term)==key:return color
    digest=hashlib.sha256((layer+'\0'+key).encode('utf-8')).digest()
    hue=int.from_bytes(digest[:2],'big')/65536
    rgb=colorsys.hls_to_rgb(hue,.64,.62)
    return '#'+''.join(f'{round(channel*255):02x}' for channel in rgb)


def _rgba(color):
    return tuple(F(int(color[i:i+2],16),255) for i in (1,3,5))+(F(1),) if color else TRANSPARENT


@dataclass(frozen=True)
class GlowState:
    # Premultiplied RGBA avoids dark fringes when fading a layer to transparent.
    mood: tuple=TRANSPARENT
    subtext: tuple=TRANSPARENT
    intention: tuple=TRANSPARENT
    tension: tuple=TRANSPARENT


def _blend(a,b,amount):
    return GlowState(*(tuple(x+(y-x)*amount for x,y in zip(start,end))
        for start,end in ((a.mood,b.mood),(a.subtext,b.subtext),(a.intention,b.intention),(a.tension,b.tension))))

def marker_glow(project,marker):
    if not project.mood_glow:return GlowState()
    return GlowState(*(_rgba(color_for(project,layer,getattr(marker,layer))) for layer in ('mood','subtext','intention','tension')))


class MoodTrack:
    """Compile hit transitions once; any picture frame can then be sampled."""
    def __init__(self,project):
        self.frames=[];self.transitions=[]
        self.duration=F(project.mood_transition_seconds)*project.rate.fps
        if not project.mood_glow:return
        winners={}
        for index,marker in enumerate(project.markers):
            rank=(PRIORITIES[marker.priority],index)
            if marker.frame not in winners or rank>winners[marker.frame][0]:winners[marker.frame]=(rank,marker)
        for frame,(_,marker) in sorted(winners.items()):
            initial=self.at(frame)
            target=marker_glow(project,marker)
            self.frames.append(frame);self.transitions.append((initial,target))

    def at(self,frame):
        index=bisect_right(self.frames,frame)-1
        if index<0:return GlowState()
        amount=F(1) if not self.duration else min(F(1),max(F(0),F(frame-self.frames[index])/self.duration))
        return _blend(*self.transitions[index],amount)


def glow_at(project,frame):return MoodTrack(project).at(frame)


def paint_glow(painter,outer,picture,state,spread=42,seconds=0):
    """Separate near surface and outer subtext haze, never mixed or on-picture.

    Haze density drifts with source time only. Fixed spatial regions preserve
    separation even when either layer is absent or fading. Legacy intention and
    tension remain in saved palettes/GlowState but do not contribute to painting.
    """
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor,QPainterPath,QPen,QConicalGradient,QBrush,QPainter
    layers=(state.mood,state.subtext)
    if not any(layer[3] for layer in layers):return
    clip=QPainterPath();clip.addRect(outer)
    interior=QPainterPath();interior.addRect(picture)
    painter.save();painter.setClipPath(clip.subtracted(interior));painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    for layer,rgba in enumerate(layers):
        alpha=float(rgba[3])
        if alpha<=0:continue
        rgb=[max(0,min(1,float(v)/alpha)) for v in rgba[:3]]
        for distance in range(spread,0,-1):
            fraction=distance/spread
            if layer==0:
                if fraction>=.39:continue
                strength=.94*math.exp(-.5*(fraction/.16)**2)*(1-(fraction/.39)**4)
                brush=QBrush(QColor.fromRgbF(*rgb,alpha*strength))
            else:
                if fraction<=.44:continue
                strength=.45*math.sin(math.pi*(fraction-.44)/.56)**1.35
                gradient=QConicalGradient(picture.center(),float(seconds)*5)
                for step in range(25):
                    angle=step*math.tau/24
                    density=.73+.17*math.sin(2*angle)+.10*math.cos(3*angle)
                    gradient.setColorAt(step/24,QColor.fromRgbF(*rgb,alpha*strength*density))
                brush=QBrush(gradient)
            painter.setPen(QPen(brush,1.0))
            painter.drawRoundedRect(picture.adjusted(-distance,-distance,distance,distance),distance+2,distance+2)
    painter.restore()
