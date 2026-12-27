"""Read-only views of evaluated timing proposals, without changing constraints.

Legacy diagnostics name rules/effect kinds rather than IDs. Those diagnostics
can justify related editor choices, never a uniquely inferred culprit or proof.
"""
from fractions import Fraction as F
import re

from .manual import describe_position, position_time
from .reporting import tempo_regions
from .model import marker_timing_window, hit_within_window


def proposal_summary(p, c):
    """Exact clock statistics; a required hit is a project-locked non-free hit.

    No evaluated required hit yields None, rather than a misleading zero.
    Meter changes exclude the initial meter and redundant same-meter events.
    Jumps are actual left/right tempos at meaningful boundaries, excluding the
    finite approximation steps inside a requested effect. No validation or
    evaluation is performed; callers retain responsibility for map validity.
    """
    required={m.id for m in p.markers if m.locked and m.target!='free'}
    errors=[abs(F(e.seconds))*p.rate.fps for e in c.errors if e.marker_id in required]
    regions=tempo_regions(p,c)
    duration=p.time(p.frame_count)
    bpms=[F(s.bpm) for s in c.segments if 0<=s.seconds<duration]
    boundaries={F(r[key]) for r in regions for key in ('start_seconds','end_seconds')}
    jumps=[]
    for index,segment in enumerate(c.segments[1:],1):
        t=segment.seconds
        if not 0<t<duration or t not in boundaries:continue
        if any(F(e['start_seconds'])<t<F(e['end_seconds']) for e in c.effects):continue
        jumps.append(abs(F(segment.bpm)-F(c.segments[index-1].bpm)))
    changes=0
    previous=None
    for event in c.meters:
        if not 0<=c.time_at(event.beat)<duration:continue
        meter=tuple(event.meter)
        if previous is not None and meter!=previous:changes+=1
        previous=meter
    return {'worst_required_frames':max(errors,default=None),
            'min_bpm':min(bpms,default=None),'max_bpm':max(bpms,default=None),
            'largest_boundary_jump_bpm':max(jumps,default=F(0)),
            'tempo_region_count':len(regions),'effect_region_count':len(c.effects),
            'meter_change_count':changes}


def _meter(meter):
    return 'any' if meter is None else f'{meter[0]}/{meter[1]}'


def _global_context(p):
    constraints=p.constraints
    desired='any' if constraints.initial_bpm is None else str(constraints.initial_bpm)
    return (f'Global tempo range {constraints.min_bpm}–{constraints.max_bpm} BPM; desired {desired} BPM; '
            f'maximum automatic jump {constraints.max_jump} BPM. Explicit tempo locks and effects can override this search limit. Meter desired {_meter(constraints.desired_meter)}; '
            f'allowed {", ".join(_meter(m) for m in constraints.meters)}; '
            f'mixed meter {"on" if constraints.allow_mixed_meter else "off"}. '
            f'Scene default required-hit tolerance ±{float(constraints.tolerance_frames):g} frames ({constraints.tolerance_frames} exact); individual hit windows override it.')


def _time_label(p, seconds):
    frame=F(p.cue_start)+seconds*p.rate.fps
    suffix='' if frame.denominator==1 else ' (nearest frame; approximate)'
    return p.timecode(round(frame))+suffix


def _rule_range(p,c,rule):
    try:
        start=position_time(rule.start,p,c)
        end=position_time(rule.end,p,c)
        return start,end,f'{_time_label(p,start)} → {_time_label(p,end)}'
    except (ValueError,IndexError):
        return None,None,f'{describe_position(rule.start,p)} → {describe_position(rule.end,p)} (unresolved)'


def _effect_range(p,effect):
    markers={m.id:m for m in p.markers}
    start_marker=markers.get(effect.start_id)
    end_marker=markers.get(effect.end_id)
    if start_marker is None or end_marker is None:return None,None,'Missing hit endpoint'
    start=p.time(start_marker.frame)
    end=p.time(end_marker.frame)
    return start,end,f'{start_marker.label}: {p.timecode(start_marker.frame)} → {end_marker.label}: {p.timecode(end_marker.frame)}'


def _rule_description(p,c,rule):
    return (f'Manual {rule.name} [{rule.id}], {_rule_range(p,c,rule)[2]}: '
            f'tempo {rule.tempo_mode} {rule.bpm} BPM; meter {rule.meter_mode} {_meter(rule.meter)}.')


def _effect_description(p,effect):
    start='incoming' if effect.start_bpm is None else str(effect.start_bpm)
    resume='incoming' if effect.resume_bpm is None else str(effect.resume_bpm)
    target=f'hold {effect.hold_beats} quarter-note beats' if effect.kind=='fermata' else f'end {effect.end_bpm} BPM'
    return (f'Effect {effect.kind} [{effect.id}], {_effect_range(p,effect)[2]}: '
            f'start {start} BPM; {target}; return {resume} BPM. '
            'Explicit effects override the search tempo range/jump limit; required-hit tolerance remains active.')


def _overlaps(a,b,start,end):
    if a is None or b is None or start is None or end is None:return True
    if a==b:return start<=a<=end
    return max(a,start)<min(b,end)


def _active_context(p,c,start,end):
    descriptions=[]
    for rule in p.manual_overrides:
        if rule.tempo_mode==rule.meter_mode=='auto':continue
        a,b,_=_rule_range(p,c,rule)
        if _overlaps(start,end,a,b):descriptions.append(_rule_description(p,c,rule))
    for effect in p.tempo_effects:
        a,b,_=_effect_range(p,effect)
        if _overlaps(start,end,a,b):descriptions.append(_effect_description(p,effect))
    return ' '.join(descriptions) or 'No related active manual sections or effects.'


def _mentions(message,name):
    # Word boundaries alone fail for punctuation-only names and allow A to
    # match BAA. Keep every bounded match, including nested/duplicate names.
    return bool(name and re.search(r'(?<!\w)'+re.escape(name)+r'(?!\w)',message,re.IGNORECASE))


def conflict_targets(p,c):
    """Return {kind, id, label, detail} choices; never infer hit IDs from names.

    Exact hit failures use evaluated error IDs and current project locks.
    Named manual/effect diagnostics expose all related choices explicitly.
    For an unexplained invalid map, offer the active constraints as broader
    choices. Generic invalidity is never described as a contradiction proof.
    """
    result=[]
    errors={e.marker_id:e for e in c.errors}
    global_context=_global_context(p)
    for marker in p.markers:
        if not marker.locked or marker.target=='free':continue
        error=errors.get(marker.id)
        before=marker.frame<p.cue_start
        miss=F(error.seconds)*p.rate.fps if error is not None else None
        if not before and (error is None or hit_within_window(p,marker,error.seconds)):continue
        early,late=marker_timing_window(p,marker)
        actual=('unavailable; hit before cue start' if before else
                f'{"+" if miss>=0 else ""}{miss} frames (positive = grid later than picture)')
        t=p.time(marker.frame)
        result.append({'kind':'hit','id':marker.id,
                       'label':f'{marker.label} · {p.timecode(marker.frame)} [{marker.id}]',
                       'detail':f'Required {marker.target} target; actual signed miss {actual}; '
                                f'timing tolerance: allowance early {early}, late {late} frames. '
                                +global_context+' '+_active_context(p,c,t,t)})
    # A hit label can equal a manual name or an effect kind. Its legacy warning
    # still cannot implicate those editors; only its stable error ID is useful.
    messages=list(dict.fromkeys(str(message) for message in c.issues+c.warnings
                               if ': lock misses by ' not in str(message)
                               and ': locked marker is before cue start.' not in str(message)))
    rules=[r for r in p.manual_overrides if r.tempo_mode!='auto' or r.meter_mode!='auto']
    named_rules=[r for r in rules if any(_mentions(message,r.name) for message in messages)]
    named_effects=[e for e in p.tempo_effects if any(_mentions(message,e.kind) for message in messages)]
    # Unstructured global warnings do not identify an editor reliably. Give
    # explicit broader choices rather than silently pick one by label.
    fallback=not c.valid and not (result or named_rules or named_effects)
    for rule in rules if fallback else named_rules:
        start,end,label=_rule_range(p,c,rule)
        related=[message for message in messages if _mentions(message,rule.name)]
        reason=('Related choice; bounded search did not produce a valid map; no contradiction proof inferred.' if fallback else
                'Related choice from named diagnostic; names may be ambiguous: '+' '.join(related))
        result.append({'kind':'manual','id':rule.id,'label':f'{rule.name} · {label} [{rule.id}]',
                       'detail':reason+' '+_rule_description(p,c,rule)+' '+global_context+' '
                                +_active_context(p,c,start,end)})
    for effect in p.tempo_effects if fallback else named_effects:
        start,end,label=_effect_range(p,effect)
        related=[message for message in messages if _mentions(message,effect.kind)]
        reason=('Related choice; bounded search did not produce a valid map; no contradiction proof inferred.' if fallback else
                'Related choice from effect-kind diagnostic; multiple effects may share this kind: '+' '.join(related))
        result.append({'kind':'effect','id':effect.id,'label':f'{effect.kind.title()} · {label} [{effect.id}]',
                       'detail':reason+' '+_effect_description(p,effect)+' '+global_context+' '
                                +_active_context(p,c,start,end)})
    return result
