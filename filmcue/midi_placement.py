"""Serialization placement only; the composer's map remains cue-relative."""
from fractions import Fraction as F
from .solver import Candidate, Segment, MeterChange, validate_map

PICTURE_ORIGIN_TEXT='Film Cue MIDI origin: picture_start'


def place_midi_map(project,quantized,target,ppq):
    """Return the serialized clock and its disclosed cue/picture relationship.

    A Pro Tools import at picture/session start needs actual leading ticks, not
    just a text/SMPTE hint. Complete initial-meter bars retain cue beat phase.
    At this PPQ every supported rate has an integral microsecond-tick duration.
    Euclidean division gives at most two positive integer MIDI tempos separated
    by one microsecond/quarter, integrating to that duration exactly.
    """
    picture=target=='protools'
    delay=project.rate.seconds(project.cue_start) if picture else F(0)
    info={'origin':'picture_start' if picture else 'cue_start',
        'midi_start_timecode':project.timecode(0 if picture else project.cue_start),
        'lead_in_seconds_exact':str(delay),'lead_in_bars':0,
        'cue_quarter_note':'0','cue_tick':0,'cue_bar':1,'lead_in_tempo_events':0}
    if not delay:return quantized,info
    bar=F(quantized.meter[0]*4,quantized.meter[1])
    bars=max(1,round(delay*quantized.segments[0].bpm/(60*bar)))
    # Keep padding tempos inside the integer SMF range, even at its extremes.
    lower=max(1,(delay*1_000_000/(16_777_215*bar)).__ceil__())
    upper=(delay*1_000_000/bar).__floor__()
    if upper<lower:raise ValueError('Picture lead-in cannot be represented by positive MIDI tempos.')
    bars=max(lower,min(upper,bars));beat=bars*bar;ticks=beat*ppq
    duration=delay*ppq*1_000_000
    if ticks.denominator!=1 or duration.denominator!=1:
        raise ValueError('Picture lead-in cannot be represented exactly at this MIDI resolution.')
    ticks=int(ticks)
    if ticks>0x0fffffff:raise ValueError('Picture lead-in exceeds the MIDI tick limit; use a shorter scene.')
    base,remainder=divmod(int(duration),ticks)
    initial=base+bool(remainder)
    prefix=[Segment(F(0),F(0),F(60_000_000,initial))]
    if remainder:
        prefix.append(Segment(F(remainder,ppq),F(remainder*initial,ppq*1_000_000),F(60_000_000,base)))
    segments=prefix+[Segment(s.beat+beat,s.seconds+delay,s.bpm) for s in quantized.segments]
    meters=[MeterChange(F(0),quantized.meter)]+[
        MeterChange(m.beat+beat,m.meter) for m in quantized.meters]
    output=validate_map(Candidate(quantized.name,quantized.meter,segments,meters=meters))
    assert output.time_at(beat)==delay
    info.update(lead_in_bars=bars,cue_quarter_note=str(beat),cue_tick=ticks,
                cue_bar=bars+1,lead_in_tempo_events=len(prefix))
    return output,info
