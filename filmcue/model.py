from dataclasses import dataclass, field
from fractions import Fraction as F
import uuid,re
from .timing import Rate

PRIORITIES={'critical':16,'high':8,'medium':3,'low':1}
TARGETS=('downbeat','beat','subdivision','free')
CATEGORIES=('Action','Cut','Dialogue','Reveal','Transition','Cue start','Cue stop','Silence')
METER_DENOMINATORS=(1,2,4,8,16,32,64,128)

def parse_meters(text):
    result=[]
    for token in re.split(r'[\s,;]+',text.strip()):
        if not re.fullmatch(r'[0-9]+/[0-9]+',token):raise ValueError('Enter meters such as 5/4, 7/8, 13/16, separated by commas.')
        n,d=map(int,token.split('/'))
        if not 1<=n<=255 or d not in METER_DENOMINATORS:raise ValueError('Meter numerator: 1–255; denominator: 1, 2, 4, 8, 16, 32, 64 or 128.')
        if (n,d) not in result:result.append((n,d))
    if len(result)>32:raise ValueError('Choose up to 32 meters per search.')
    return result

def parse_groups(text):
    if not text.strip():return []
    if not re.fullmatch(r'\s*[0-9]+(?:\s*\+\s*[0-9]+)*\s*',text):raise ValueError('Click groups use whole beats, for example 2+2+3. Leave blank for ordinary beats.')
    groups=[int(v) for v in text.split('+')]
    if any(v<1 for v in groups) or sum(groups)>255:raise ValueError('Click groups must be positive and total at most 255 beats.')
    return groups

@dataclass
class ClickSettings:
    subdivisions: int = 1
    accent_downbeat: bool = True
    groups: str = ''
    volume: int = 30

    def validate(self):
        if type(self.subdivisions) is not int or self.subdivisions not in (1,2,3,4):raise ValueError('Choose 1, 2, 3 or 4 clicks per beat.')
        if type(self.accent_downbeat) is not bool:raise ValueError('Invalid downbeat accent setting.')
        if type(self.volume) is not int or not 0<=self.volume<=100:raise ValueError('Click volume must be 0–100%.')
        if not isinstance(self.groups,str) or len(self.groups)>1000:raise ValueError('Invalid click grouping.')
        parse_groups(self.groups)

@dataclass
class Marker:
    frame: int = 0
    label: str = 'New hit'
    priority: str = 'medium'
    target: str = 'beat'
    locked: bool = False
    category: str = 'Action'
    notes: str = ''
    mood: str = ''
    subtext: str = ''
    intention: str = 'Support'
    tension: str = 'Restrained'
    streamer: bool = False
    punch: bool = False
    streamer_lead: str = '2'
    streamer_width: int = 1
    punch_frames: int = 1
    punch_size: int = 14
    cue_color: str = '#75e6ce'
    cue_opacity: int = 100
    id: str = field(default_factory=lambda:uuid.uuid4().hex)
    punch_mode: str = 'hit'
    punch_bars: int = 1
    punch_pattern: str = '1'
    punch_subdivisions: int = 2
    position_locked: bool = False
    timing_early_frames: F | None = None
    timing_late_frames: F | None = None


def marker_timing_window(project, marker):
    """Effective early/late allowances in exact picture frames.

    Both absent inherits the scene default; explicit zero/zero is exact.
    Project validation normalizes persisted rational strings before use.
    """
    if marker.timing_early_frames is None and marker.timing_late_frames is None:
        tolerance=F(project.constraints.tolerance_frames)
        return tolerance,tolerance
    if marker.timing_early_frames is None or marker.timing_late_frames is None:
        raise ValueError('Hit timing allowances must both inherit or both be explicit.')
    return F(marker.timing_early_frames),F(marker.timing_late_frames)


def hit_window_excess(project, marker, error_seconds):
    """Nonnegative frames outside [-early, +late]; positive means grid late."""
    early,late=marker_timing_window(project,marker)
    error_frames=F(error_seconds)*project.rate.fps
    return max(F(0),-early-error_frames,error_frames-late)


def hit_within_window(project, marker, error_seconds):
    return hit_window_excess(project,marker,error_seconds)==0

@dataclass
class Constraints:
    min_bpm: F = F(60)
    max_bpm: F = F(180)
    initial_bpm: F | None = F(110)
    max_jump: F = F(45)
    tolerance_frames: F = F(1,2)
    meters: list = field(default_factory=lambda:[(4,4),(3,4),(6,8)])
    desired_meter: tuple | None = None
    allow_mixed_meter: bool = False
    meter_policy: str = 'legacy'
    prefer_odd_meters: bool = False

@dataclass
class TempoEffect:
    kind: str = 'ritardando'
    start_id: str = ''
    end_id: str = ''
    start_bpm: F | None = None
    end_bpm: F = F(60)
    resume_bpm: F | None = None
    hold_beats: F = F(1)
    id: str = field(default_factory=lambda:uuid.uuid4().hex)

@dataclass
class MusicPosition:
    kind: str = 'cue_start'
    marker_id: str = ''
    frame: int = 0
    bar: int = 1
    beat: F = F(1)

@dataclass
class ManualOverride:
    name: str = 'Manual section'
    start: MusicPosition = field(default_factory=MusicPosition)
    end: MusicPosition = field(default_factory=lambda:MusicPosition(kind='cue_end'))
    tempo_mode: str = 'lock'
    bpm: F = F(120)
    meter_mode: str = 'auto'
    meter: tuple = (4,4)
    id: str = field(default_factory=lambda:uuid.uuid4().hex)

@dataclass
class Project:
    title: str = 'Untitled cue'
    rate: Rate = field(default_factory=Rate)
    frame_count: int = 1440
    cue_start: int = 0
    source_start: int = 0
    media_path: str = ''
    media_fingerprint: str = ''
    markers: list[Marker] = field(default_factory=list)
    constraints: Constraints = field(default_factory=Constraints)
    click_settings: ClickSettings = field(default_factory=ClickSettings)
    tempo_effects: list[TempoEffect] = field(default_factory=list)
    selected_map: dict | None = None
    manual_overrides: list[ManualOverride] = field(default_factory=list)
    mood_colors: dict[str,str] = field(default_factory=dict)
    subtext_colors: dict[str,str] = field(default_factory=dict)
    mood_glow: bool = True
    mood_transition_seconds: F = F(1)
    intention_colors: dict[str,str] = field(default_factory=dict)
    tension_colors: dict[str,str] = field(default_factory=dict)

    def validate(self):
        for name in ('mood_colors','subtext_colors','intention_colors','tension_colors'):
            palette=getattr(self,name)
            if not isinstance(palette,dict) or len(palette)>500:raise ValueError('Use at most 500 colors per narrative palette.')
            for key,value in palette.items():
                if not isinstance(key,str) or not key.strip() or len(key)>10000 or not isinstance(value,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',value):
                    raise ValueError('Narrative palette entries need a nonblank label and a #RRGGBB color.')
        if type(self.mood_glow) is not bool:raise ValueError('Mood glow must be on or off.')
        try:
            if isinstance(self.mood_transition_seconds,bool):raise ValueError()
            self.mood_transition_seconds=F(self.mood_transition_seconds)
        except (ValueError,TypeError,ZeroDivisionError,OverflowError):raise ValueError('Mood transition must be a finite number of seconds.') from None
        if not 0<=self.mood_transition_seconds<=10:raise ValueError('Mood transition must be between 0 and 10 seconds.')
        if not isinstance(self.click_settings,ClickSettings):raise ValueError('Invalid guide-click settings.')
        self.click_settings.validate()
        if not isinstance(self.rate,Rate): raise ValueError('Missing frame rate.')
        if type(self.frame_count) is not int or not 1<=self.frame_count<=20_000_000: raise ValueError('Invalid scene length.')
        if type(self.cue_start) is not int or not 0<=self.cue_start<self.frame_count: raise ValueError('Cue start must be within the scene.')
        if type(self.source_start) is not int or not 0<=self.source_start<=100_000_000: raise ValueError('Invalid source timecode origin.')
        if not isinstance(self.title,str) or len(self.title)>200: raise ValueError('Invalid title.')
        if len(self.markers)>250: raise ValueError('Preview supports up to 250 markers per project.')
        ids=set()
        for m in self.markers:
            if type(m.frame) is not int or not 0<=m.frame<self.frame_count: raise ValueError(f'Marker {m.label}: position is outside the scene.')
            if m.priority not in PRIORITIES or m.target not in TARGETS or type(m.locked) is not bool: raise ValueError('Invalid marker priority, target or lock.')
            if type(m.position_locked) is not bool:raise ValueError('Invalid hit position lock.')
            if (m.timing_early_frames is None)!=(m.timing_late_frames is None):
                raise ValueError(f'{m.label}: hit timing allowances must both inherit or both be explicit.')
            for name in ('timing_early_frames','timing_late_frames'):
                value=getattr(m,name)
                if value is None:continue
                try:
                    if isinstance(value,bool):raise ValueError()
                    value=F(value)
                except (ValueError,TypeError,ZeroDivisionError,OverflowError):
                    raise ValueError(f'{m.label}: hit timing allowances must be finite rational frames.') from None
                if not 0<=value<=120:raise ValueError(f'{m.label}: hit timing allowances must be between 0 and 120 frames.')
                setattr(m,name,value)
            if m.locked and m.target=='free': raise ValueError(f'{m.label}: a free-timing marker cannot be locked to a grid.')
            if not m.id or m.id in ids: raise ValueError('Marker IDs must be unique.')
            ids.add(m.id)
            if type(m.streamer) is not bool or type(m.punch) is not bool:raise ValueError('Invalid visual cue enable flags.')
            if m.punch_mode not in ('hit','meter','beats','subdivision','custom'):raise ValueError('Invalid punch pulse mode.')
            if type(m.punch_bars) is not int or not 1<=m.punch_bars<=8:raise ValueError('Punch count-in must span 1–8 bars.')
            if type(m.punch_subdivisions) is not int or not 2<=m.punch_subdivisions<=4:raise ValueError('Punch subdivisions must be 2, 3 or 4.')
            try:
                if not isinstance(m.punch_pattern,str) or len(m.punch_pattern)>1000:raise ValueError()
                positions=[F(v) for v in re.split(r'[\s,]+',m.punch_pattern.strip())]
                if not positions or len(positions)>128 or any(not 1<=v<256 for v in positions):raise ValueError()
            except (ValueError,TypeError,ZeroDivisionError):raise ValueError('Custom punch positions must be positive beat positions such as 1, 5/2, 4 (1–255).') from None
            try:lead=F(m.streamer_lead)
            except (ValueError,TypeError,ZeroDivisionError):raise ValueError('Streamer lead must be a rational number of seconds.') from None
            if not F(1,1000)<=lead<=60:raise ValueError('Streamer lead must be between 0.001 and 60 seconds.')
            for name,low,high in [('streamer_width',1,10),('punch_frames',1,120),('punch_size',5,70),('cue_opacity',10,100)]:
                value=getattr(m,name)
                if type(value) is not int or not low<=value<=high:raise ValueError(f'Invalid visual cue {name}.')
            if not isinstance(m.cue_color,str) or not re.fullmatch(r'#[0-9a-fA-F]{6}',m.cue_color):raise ValueError('Cue color must be #RRGGBB.')
            for name in ('id','label','category','notes','mood','subtext','intention','tension'):
                value=getattr(m,name)
                if not isinstance(value,str) or len(value)>10000: raise ValueError(f'Invalid marker {name}.')
        c=self.constraints
        for name in ('min_bpm','max_bpm','initial_bpm','max_jump','tolerance_frames'):
            if name=='initial_bpm' and c.initial_bpm is None:continue
            try: setattr(c,name,F(getattr(c,name)))
            except (ValueError,TypeError,ZeroDivisionError,OverflowError): raise ValueError('Constraints must be finite numbers.') from None
        if not F(30)<=c.min_bpm<=c.max_bpm<=F(300) or (c.initial_bpm is not None and not c.min_bpm<=c.initial_bpm<=c.max_bpm): raise ValueError('Use 30–300 BPM with minimum ≤ desired ≤ maximum, or None for desired tempo.')
        if not 0<=c.max_jump<=270 or not 0<=c.tolerance_frames<=10: raise ValueError('Invalid tempo jump or lock tolerance.')
        if not c.meters or len(c.meters)>32: raise ValueError('Choose between 1 and 32 meters.')
        for meter in c.meters:
            if not isinstance(meter,(tuple,list)) or len(meter)!=2 or type(meter[0]) is not int or type(meter[1]) is not int or not 1<=meter[0]<=255 or meter[1] not in METER_DENOMINATORS: raise ValueError('Unsupported meter: use numerator 1–255 and denominator 1, 2, 4, 8, 16, 32, 64 or 128.')
        if type(c.allow_mixed_meter) is not bool:raise ValueError('Mixed-meter setting must be on or off.')
        if c.meter_policy not in ('legacy','strict','adaptive','flexible'):raise ValueError('Choose Strict, Adaptive or Flexible meter.')
        if type(c.prefer_odd_meters) is not bool:raise ValueError('Odd-meter preference must be on or off.')
        if c.meter_policy!='legacy' and c.allow_mixed_meter!=(c.meter_policy!='strict'):raise ValueError('Meter flexibility and mixed-meter setting disagree.')
        if c.desired_meter is not None:
            if not isinstance(c.desired_meter,(tuple,list)) or tuple(c.desired_meter) not in [tuple(m) for m in c.meters]:raise ValueError('Desired meter must be included in the allowed meters.')
            c.desired_meter=tuple(c.desired_meter)
        if not isinstance(self.tempo_effects,list) or len(self.tempo_effects)>64:raise ValueError('Use at most 64 tempo-effect regions.')
        markers={m.id:m for m in self.markers};regions=[];effect_ids=set();total_steps=0
        for effect in self.tempo_effects:
            if not isinstance(effect,TempoEffect) or effect.kind not in ('accelerando','ritardando','fermata'):raise ValueError('Invalid tempo effect.')
            if not isinstance(effect.id,str) or not effect.id or effect.id in effect_ids:raise ValueError('Tempo-effect IDs must be unique.')
            effect_ids.add(effect.id)
            if effect.start_id not in markers or effect.end_id not in markers:raise ValueError('Tempo effect has a missing hit endpoint; remove or reassign the effect.')
            start=markers[effect.start_id].frame;end=markers[effect.end_id].frame
            if start<self.cue_start:raise ValueError('Tempo-effect start must be at or after cue start.')
            if end<=start:raise ValueError('Tempo-effect end hit must be after its start hit.')
            total_steps+=1 if effect.kind=='fermata' else min(4096,max(2,(self.rate.seconds(end-start)*96).__ceil__()))
            regions.append((start,end))
            for name in ('start_bpm','end_bpm','resume_bpm','hold_beats'):
                value=getattr(effect,name)
                if value is None and name in ('start_bpm','resume_bpm'):continue
                try:value=F(value)
                except (ValueError,TypeError,OverflowError,ZeroDivisionError):raise ValueError('Tempo-effect values must be finite numbers.') from None
                setattr(effect,name,value)
                if name=='hold_beats':
                    if not 0<value<=1024:raise ValueError('Fermata hold must be greater than 0 and at most 1024 quarter-note beats.')
                elif not F(60_000_000,16_777_215)<=value<=300:raise ValueError('Effect tempos must be MIDI-representable positive tempos, up to 300 BPM.')
            if effect.kind=='accelerando' and effect.start_bpm is not None and effect.end_bpm<=effect.start_bpm:raise ValueError('Accelerando end tempo must be higher than its start tempo.')
            if effect.kind=='ritardando' and effect.start_bpm is not None and effect.end_bpm>=effect.start_bpm:raise ValueError('Ritardando end tempo must be lower than its start tempo.')
            if effect.kind=='fermata':
                bpm=60*effect.hold_beats/self.rate.seconds(end-start)
                if not F(60_000_000,16_777_215)<=bpm<=300:raise ValueError('Fermata duration/beat span requires a tempo outside the finite MIDI range (about 3.576–300 BPM).')
        regions.sort()
        if any(b[0]<a[1] for a,b in zip(regions,regions[1:])):raise ValueError('Tempo-effect regions must not overlap; adjacent regions may share a hit.')
        if total_steps>32768:raise ValueError('Tempo effects exceed the 32768-step project limit. Use fewer or shorter ramp regions.')
        from .manual import validate_overrides
        validate_overrides(self)

    def time(self,frame): return self.rate.seconds(frame-self.cue_start)
    def timecode(self,frame): return self.rate.timecode(frame+self.source_start)
