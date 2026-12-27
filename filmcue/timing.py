"""Exact elapsed time and SMPTE-style display numbering (unbounded hours)."""
from dataclasses import dataclass
from fractions import Fraction as F
import re

@dataclass(frozen=True)
class Rate:
    numerator: int = 24
    denominator: int = 1
    drop: bool = False

    def __post_init__(self):
        if type(self.numerator) is not int or type(self.denominator) is not int or self.numerator <= 0 or self.denominator <= 0:
            raise ValueError('Frame rate must be a positive rational number.')
        if self.fps not in {F(24),F(25),F(30),F(48),F(50),F(60),F(24000,1001),F(30000,1001),F(60000,1001)}:
            raise ValueError('Preview supports 23.976, 24, 25, 29.97, 30, 48, 50, 59.94 and 60 fps.')
        if self.drop and self.fps not in {F(30000,1001),F(60000,1001)}:
            raise ValueError('Drop-frame numbering requires 30000/1001 or 60000/1001 fps.')

    @property
    def fps(self): return F(self.numerator,self.denominator)
    @property
    def nominal(self): return round(self.fps)
    def seconds(self,frames): return F(frames)/self.fps
    def frame(self,seconds): return round(F(seconds)*self.fps)

    def timecode(self,frames):
        if type(frames) is not int or frames < 0: raise ValueError('Frame count must be a nonnegative integer.')
        n=self.nominal
        if self.drop:
            d=n//15; minute=n*60-d; ten=n*600-d*9
            q,r=divmod(frames,ten)
            frames += d*9*q + d*max(0,(r-d)//minute)
        seconds,f=divmod(frames,n); minutes,s=divmod(seconds,60); h,m=divmod(minutes,60)
        return f'{h:02}:{m:02}:{s:02}{";" if self.drop else ":"}{f:02}'

    def parse(self,text):
        match=re.fullmatch(r'(\d{2,}):(\d{2}):(\d{2})([:;])(\d{2})',text.strip())
        if not match: raise ValueError('Use HH:MM:SS:FF (or HH:MM:SS;FF for drop frame).')
        h,m,s,sep,f=match.groups();h,m,s,f=map(int,(h,m,s,f));n=self.nominal
        if m>=60 or s>=60 or f>=n or (sep==';')!=self.drop: raise ValueError('Invalid timecode or separator for the selected frame rate.')
        minutes=h*60+m;frames=((minutes*60+s)*n)+f
        if self.drop:
            d=n//15
            if m%10 and s==0 and f<d: raise ValueError('This timecode label is skipped by drop-frame numbering.')
            frames-=d*(minutes-minutes//10)
        return frames
