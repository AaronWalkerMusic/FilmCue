"""Pure rational pulse classification and legacy frame-crossing tracker.

Production playback uses the independent audio clock in click_audio.py.
"""
from fractions import Fraction as F
from .model import parse_groups

def click_at(candidate,settings,seconds):
    if seconds<0:return (-1,None)
    quarter=candidate.beat_at(seconds);event=candidate.meters[0];prior=F(0)
    for other in candidate.meters[1:]:
        if other.beat>quarter:break
        prior+=(other.beat-event.beat)*event.meter[1]/4*settings.subdivisions
        event=other
    numerator,denominator=candidate.meter_at(quarter)
    local=((quarter-event.beat)*denominator/4*settings.subdivisions).__floor__()
    index=int(prior)+local
    beat,part=divmod(local,settings.subdivisions);within=beat%numerator
    if part:return index,'subdivision'
    if within==0:return index,'downbeat' if settings.accent_downbeat else 'beat'
    groups=parse_groups(settings.groups)
    if sum(groups)==numerator:
        at=0
        for count in groups[:-1]:
            at+=count
            if within==at:return index,'group'
    return index,'beat'

class ClickTracker:
    def __init__(self):self.last=None
    def reset(self):self.last=None
    def advance(self,candidate,settings,seconds,enabled,playing):
        if not enabled or not playing or not settings.volume or seconds<0 or candidate is None or not candidate.valid:
            self.reset();return None
        index,kind=click_at(candidate,settings,seconds)
        # A delayed video callback auditions only the current pulse, never a burst
        # of stale clicks. Backward seeks produce a new identity at the destination.
        if index==self.last:return None
        self.last=index;return kind
