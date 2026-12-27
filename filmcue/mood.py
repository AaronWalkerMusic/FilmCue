"""Deterministic narrative colors and a picture-external preview surround."""
from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction as F
import colorsys
import hashlib
from .model import PRIORITIES


DEFAULT_MOODS={'warmth':'#eda658','fear':'#9765d4','grief':'#628cca',
    'joy':'#f0cc55','wonder':'#5dd4c0','unease':'#db6c91'}
TRANSPARENT=(F(0),F(0),F(0),F(0))


def palette_key(text):return text.strip().casefold()


def color_for(project,layer,text):
    """Resolve a named palette color, or a stable color for a custom term."""
    key=palette_key(text)
    if not key:return None
    palette=project.mood_colors if layer=='mood' else project.subtext_colors
    if key in palette:return palette[key].lower()
    # Saved files may contain noncanonical keys; first normalize their spelling.
    for term,color in palette.items():
        if palette_key(term)==key:return color.lower()
    if layer=='mood' and key in DEFAULT_MOODS:return DEFAULT_MOODS[key]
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


def _blend(a,b,amount):
    return GlowState(*(tuple(x+(y-x)*amount for x,y in zip(start,end))
        for start,end in ((a.mood,b.mood),(a.subtext,b.subtext))))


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
            target=GlowState(_rgba(color_for(project,'mood',marker.mood)),_rgba(color_for(project,'subtext',marker.subtext)))
            self.frames.append(frame);self.transitions.append((initial,target))

    def at(self,frame):
        index=bisect_right(self.frames,frame)-1
        if index<0:return GlowState()
        amount=F(1) if not self.duration else min(F(1),max(F(0),F(frame-self.frames[index])/self.duration))
        return _blend(*self.transitions[index],amount)


def glow_at(project,frame):return MoodTrack(project).at(frame)


def paint_glow(painter,outer,picture,state,spread=24):
    """Soft separate left/right color washes, explicitly clipped off the image."""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor,QPainterPath,QLinearGradient,QPen
    if not state.mood[3] and not state.subtext[3]:return
    def color(rgba,strength):
        if not rgba[3]:return QColor(0,0,0,0)
        return QColor.fromRgbF(*(float(v/rgba[3]) for v in rgba[:3]),float(rgba[3])*strength)
    clip=QPainterPath();clip.addRect(outer)
    interior=QPainterPath();interior.addRect(picture)
    painter.save();painter.setClipPath(clip.subtracted(interior));painter.setBrush(Qt.BrushStyle.NoBrush)
    for distance in range(spread,0,-1):
        strength=.70*(1-distance/(spread+1))**2
        gradient=QLinearGradient(picture.left(),0,picture.right(),0)
        # The secondary wash reveals the primary as it fades, rather than
        # leaving a dark hole on the right when a hit has no subtext.
        secondary=tuple(top+base*(1-state.subtext[3]) for top,base in zip(state.subtext,state.mood))
        left=color(state.mood,strength);right=color(secondary,strength)
        gradient.setColorAt(0,left);gradient.setColorAt(.30,left)
        gradient.setColorAt(.70,right);gradient.setColorAt(1,right)
        painter.setPen(QPen(gradient,2.2))
        painter.drawRoundedRect(picture.adjusted(-distance,-distance,distance,distance),distance+2,distance+2)
    painter.restore()
