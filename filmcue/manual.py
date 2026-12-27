"""Persistent section rules and exact, candidate-dependent musical positions.

Validation rejects malformed input. Contradictory but well-formed musical
requests remain saveable and editable; evaluation never silently relaxes them.
"""
from fractions import Fraction as F
from .model import MusicPosition, ManualOverride, METER_DENOMINATORS

MODES = ('auto', 'prefer', 'lock')
KINDS = ('cue_start', 'cue_end', 'hit', 'frame', 'bar')


def validate_overrides(project):
    rules = project.manual_overrides
    if not isinstance(rules, list) or len(rules) > 64:
        raise ValueError('Use at most 64 manual sections.')
    ids = set()
    markers = {m.id:m for m in project.markers}
    for rule in rules:
        if not isinstance(rule, ManualOverride):raise ValueError('Invalid manual section.')
        if not isinstance(rule.id,str) or not rule.id or len(rule.id)>200 or rule.id in ids:
            raise ValueError('Manual section IDs must be unique.')
        ids.add(rule.id)
        if not isinstance(rule.name,str) or not rule.name.strip() or len(rule.name)>200:
            raise ValueError('Manual section name must contain 1–200 characters.')
        if rule.tempo_mode not in MODES or rule.meter_mode not in MODES:
            raise ValueError(f'{rule.name}: choose Auto, Prefer or Lock independently for tempo and meter.')
        try:
            if isinstance(rule.bpm,bool):raise ValueError()
            rule.bpm=F(rule.bpm)
        except (ValueError,TypeError,ZeroDivisionError,OverflowError):
            raise ValueError(f'{rule.name}: tempo must be an exact finite number.') from None
        if not F(60_000_000,16_777_215)<=rule.bpm<=300:
            raise ValueError(f'{rule.name}: use a MIDI-representable tempo, about 3.576–300 BPM.')
        meter=rule.meter
        if not isinstance(meter,(tuple,list)) or len(meter)!=2 or type(meter[0]) is not int or type(meter[1]) is not int or not 1<=meter[0]<=255 or meter[1] not in METER_DENOMINATORS:
            raise ValueError(f'{rule.name}: invalid manual meter.')
        rule.meter=tuple(meter)
        for position in (rule.start,rule.end):
            if not isinstance(position,MusicPosition) or position.kind not in KINDS:
                raise ValueError(f'{rule.name}: invalid section endpoint.')
            if not isinstance(position.marker_id,str) or len(position.marker_id)>10000:
                raise ValueError(f'{rule.name}: invalid hit endpoint.')
            if type(position.frame) is not int or not 0<=position.frame<=project.frame_count:
                raise ValueError(f'{rule.name}: endpoint frame is outside the scene.')
            if type(position.bar) is not int or not 1<=position.bar<=20_000_000:
                raise ValueError(f'{rule.name}: bar must be a positive whole number.')
            try:
                if isinstance(position.beat,bool):raise ValueError()
                position.beat=F(position.beat)
            except (ValueError,TypeError,ZeroDivisionError,OverflowError):
                raise ValueError(f'{rule.name}: beat must be an exact finite number.') from None
            if not 1<=position.beat<256:raise ValueError(f'{rule.name}: denominator beat must be at least 1 and less than 256.')
            if position.kind=='hit' and position.marker_id not in markers:
                raise ValueError(f'{rule.name}: missing hit endpoint; remove or reassign the section.')
            if position.kind=='frame' and position.frame<project.cue_start or position.kind=='hit' and markers[position.marker_id].frame<project.cue_start:
                raise ValueError(f'{rule.name}: section endpoint is before cue start.')


def position_beat(position, candidate):
    """Resolve one-based bar/denominator beat in the final meter map."""
    bar=1
    for i,event in enumerate(candidate.meters):
        length=F(event.meter[0]*4,event.meter[1])
        next_event=candidate.meters[i+1] if i+1<len(candidate.meters) else None
        next_bar=bar+int((next_event.beat-event.beat)/length) if next_event else None
        if next_bar is None or position.bar<next_bar:
            if position.bar<bar:raise ValueError('Musical endpoint precedes the meter map.')
            if not 1<=position.beat<event.meter[0]+1:
                raise ValueError(f'Bar {position.bar}, beat {position.beat} is outside its {event.meter[0]}/{event.meter[1]} meter.')
            return event.beat+(position.bar-bar)*length+(position.beat-1)*F(4,event.meter[1])
        bar=next_bar
    raise ValueError('Cannot resolve musical endpoint.')


def position_time(position, project, candidate):
    if position.kind=='cue_start':return F(0)
    if position.kind=='cue_end':return project.time(project.frame_count)
    if position.kind=='frame':return project.time(position.frame)
    if position.kind=='hit':
        marker=next((m for m in project.markers if m.id==position.marker_id),None)
        if marker is None:raise ValueError('Manual section has a missing hit endpoint.')
        return project.time(marker.frame)
    if position.kind=='bar':
        if candidate is None:raise ValueError('A musical endpoint needs a final candidate map.')
        return candidate.time_at(position_beat(position,candidate))
    raise ValueError('Invalid manual endpoint kind.')


def describe_position(position, project):
    if position.kind=='cue_start':return 'Cue start'
    if position.kind=='cue_end':return 'Cue end (exclusive)'
    if position.kind=='bar':return f'Bar {position.bar}, beat {position.beat}'
    if position.kind=='frame':return f'Frame {position.frame} · {project.timecode(position.frame)}'
    marker=next((m for m in project.markers if m.id==position.marker_id),None)
    return f'Hit: {marker.label}' if marker else 'Missing hit'


def resolved_rules(project,candidate):
    return [(rule,position_time(rule.start,project,candidate),position_time(rule.end,project,candidate))
            for rule in project.manual_overrides if rule.tempo_mode!='auto' or rule.meter_mode!='auto']


def contradictions(project):
    """Only proofs independent of the bounded search belong here."""
    rules=[r for r in project.manual_overrides if r.tempo_mode!='auto' or r.meter_mode!='auto']
    issues=[]
    if not project.constraints.allow_mixed_meter:
        meters=[r for r in rules if r.meter_mode=='lock']
        if len({r.meter for r in meters})>1:
            issues.append('No solution with these locks: mixed meter is off (a hard single meter rule); '+', '.join(r.name for r in meters)+' require different meters.')
    def comparable(pos):
        if pos.kind=='bar':return 'bar',(pos.bar,pos.beat)
        return 'time',position_time(pos,project,None)
    for i,a in enumerate(rules):
        ak,astart=comparable(a.start);aek,aend=comparable(a.end)
        if ak==aek and aend<=astart:
            issues.append(f'No solution with these locks: {a.name} must end after it starts.')
        for b in rules[i+1:]:
            bk,bstart=comparable(b.start);bek,bend=comparable(b.end)
            same_endpoints=a.start==b.start and a.end==b.end
            overlap=same_endpoints or (ak==aek==bk==bek and max(astart,bstart)<min(aend,bend))
            if not overlap:continue
            for dimension,attr in (('tempo','bpm'),('meter','meter')):
                if getattr(a,dimension+'_mode')==getattr(b,dimension+'_mode')=='lock' and getattr(a,attr)!=getattr(b,attr):
                    issues.append(f'No solution with these locks: {a.name} and {b.name} require incompatible {dimension} values in overlapping sections.')
        if a.tempo_mode=='lock' and ak==aek=='time':
            markers={m.id:m for m in project.markers}
            for e in project.tempo_effects:
                start=project.time(markers[e.start_id].frame);end=project.time(markers[e.end_id].frame)
                if max(astart,start)>=min(aend,end):continue
                if e.kind!='fermata' and astart<=start and aend>=end or e.kind=='fermata' and 60*e.hold_beats/(end-start)!=a.bpm:
                    issues.append(f'No solution with these locks: {a.name} constant tempo conflicts with the {e.kind} effect.')
    return issues


def evaluate_overrides(candidate,project):
    issues=[]
    end_cue=project.time(project.frame_count)
    if not project.constraints.allow_mixed_meter and len({m.meter for m in candidate.meters})>1:
        issues.append('Manual map violates the hard single meter setting.')
    for rule in project.manual_overrides:
        if rule.tempo_mode==rule.meter_mode=='auto':continue
        try:
            start=position_time(rule.start,project,candidate);end=position_time(rule.end,project,candidate)
        except ValueError as exc:
            issues.append(f'{rule.name}: {exc}');continue
        if not 0<=start<end<=end_cue:
            issues.append(f'{rule.name}: manual section must run forward within the cue.');continue
        if rule.tempo_mode=='lock':
            tempos=[candidate.tempo_at(start)]+[s.bpm for s in candidate.segments if start<s.seconds<end]
            if any(bpm!=rule.bpm for bpm in tempos):issues.append(f'{rule.name}: manual tempo lock requires exactly {rule.bpm} BPM throughout the section.')
        if rule.meter_mode=='lock':
            start_beat=candidate.beat_at(start);end_beat=candidate.beat_at(end)
            meters=[candidate.meter_at(start_beat)]+[e.meter for e in candidate.meters if start_beat<e.beat<end_beat]
            if any(meter!=rule.meter for meter in meters):issues.append(f'{rule.name}: manual meter lock requires {rule.meter[0]}/{rule.meter[1]} throughout the section.')
    return issues


def preference_penalty(candidate,project):
    total=0.
    duration=project.time(project.frame_count)
    for rule in project.manual_overrides:
        if 'prefer' not in (rule.tempo_mode,rule.meter_mode):continue
        try:start=position_time(rule.start,project,candidate);end=position_time(rule.end,project,candidate)
        except ValueError:continue
        if not 0<=start<end<=duration:continue
        if rule.tempo_mode=='prefer':
            times=sorted({start,end}|{s.seconds for s in candidate.segments if start<s.seconds<end})
            total+=sum(float((b-a)/duration)*float(candidate.tempo_at(a)-rule.bpm)**2*.02 for a,b in zip(times,times[1:]))
        if rule.meter_mode=='prefer':
            times=sorted({start,end}|{candidate.time_at(e.beat) for e in candidate.meters if start<candidate.time_at(e.beat)<end})
            total+=sum(float((b-a)/duration)*2 for a,b in zip(times,times[1:]) if candidate.meter_at(candidate.beat_at(a))!=rule.meter)
    return total
