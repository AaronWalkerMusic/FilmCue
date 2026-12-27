"""Score-linked punch timing, shared by preview, rendering and cue reports.

Count-ins use score bars, including the partial current bar for an off-downbeat
hit. They never move the score grid to disguise an off-grid picture hit.
"""
from dataclasses import dataclass
from fractions import Fraction as F
import re


@dataclass(frozen=True)
class PunchTiming:
    frames: tuple[int, ...]
    pulses: tuple[tuple[F, F, int], ...] = ()
    warnings: tuple[str, ...] = ()
    merged_pulses: int = 0


def beat_linked(marker):
    return marker.punch and marker.punch_mode!='hit'


def _candidate(project, candidate):
    if candidate is None:
        from .storage import selected_candidate
        candidate=selected_candidate(project)
    if candidate is None or not candidate.valid:
        raise ValueError('Beat-linked punches need a current, valid tempo map. Generate maps and select one before previewing or rendering.')
    return candidate


def _positions(marker, numerator, denominator):
    mode=marker.punch_mode
    if mode=='custom':
        tokens=[v for v in re.split(r'[,\s]+',marker.punch_pattern.strip()) if v]
        try:values=sorted(set(F(v)-1 for v in tokens))
        except (ValueError,ZeroDivisionError):
            raise ValueError('Custom pulse positions use one-based denominator beats, such as 1, 5/2, 4.') from None
        if not values or any(v<0 for v in values):
            raise ValueError('Custom pulse positions must start at 1 or later.')
        return [v for v in values if v<numerator],any(v>=numerator for v in values)
    if mode=='meter':
        step=3 if numerator>3 and numerator%3==0 else 1
        return [F(v) for v in range(0,numerator,step)],False
    if mode=='beats':return [F(v) for v in range(numerator)],False
    if mode=='subdivision':
        count=marker.punch_subdivisions
        return [F(v,count) for v in range(numerator*count)],False
    raise ValueError('Choose a supported visual pulse mode.')


def punch_timing(project, marker, candidate=None):
    """Return unique visible pulse frames and their exact score-time origins.

    An explicit candidate is a validated snapshot supplied by the renderer or
    current-map caller. Without one, persisted map validation is mandatory.
    """
    endpoint=(marker.frame,) if marker.punch and 0<=marker.frame<project.frame_count else ()
    if not beat_linked(marker):return PunchTiming(endpoint)
    candidate=_candidate(project,candidate)
    key=(project.rate,project.cue_start,project.frame_count,marker.frame,marker.punch_mode,
         marker.punch_bars,marker.punch_pattern,marker.punch_subdivisions)
    cache=getattr(candidate,'_visual_pulse_cache',None)
    if cache is None:cache={};candidate._visual_pulse_cache=cache
    if key in cache:return cache[key]
    hit=candidate.beat_at(project.time(marker.frame));warnings=[];origins=[]
    if hit<=0:
        warnings.append('Count-in is clipped entirely by cue start; the hit punch remains.')
    else:
        start=candidate.bar_start(hit)
        remaining=marker.punch_bars
        if start<hit:
            remaining-=1
            warnings.append('Hit is inside a score bar: the count-in includes this partial bar; pulse beats stay on the score grid.')
        for _ in range(remaining):
            if start<=0:
                warnings.append('Count-in is shortened at cue start.')
                break
            # Meter changes are bar-aligned. The previous event's meter applies
            # immediately before this boundary, without an arbitrary epsilon.
            previous=next((event for event in reversed(candidate.meters) if event.beat<start),candidate.meters[0])
            n,d=previous.meter
            start=max(F(0),start-F(n*4,d))
        bar=start
        while bar<hit:
            n,d=candidate.meter_at(bar);positions,skipped=_positions(marker,n,d)
            if skipped:warnings.append(f'Custom positions outside {n}/{d} are skipped in that bar.')
            for position in positions:
                beat=bar+position*F(4,d)
                if beat>=hit:continue
                seconds=candidate.time_at(beat)
                # Round exactly once, half upward, into the picture frame grid.
                frame=project.cue_start+(seconds*project.rate.fps+F(1,2)).__floor__()
                if max(0,project.cue_start)<=frame<=marker.frame and frame<project.frame_count:
                    origins.append((beat,seconds,frame))
            bar+=F(n*4,d)
    frames=tuple(sorted(set(endpoint).union(frame for _,_,frame in origins)))
    merged=len(origins)+len(endpoint)-len(frames)
    if merged:warnings.append(f'{merged} coincident frame pulse(s) combined after frame rounding.')
    result=PunchTiming(frames,tuple(origins),tuple(dict.fromkeys(warnings)),merged)
    if len(cache)>=512:cache.clear()
    cache[key]=result
    return result


def punch_schedule(project, marker, candidate=None):
    """Sorted, deduplicated pulse start frames; the endpoint hit is retained."""
    return punch_timing(project,marker,candidate).frames


def earliest_cue_frame(project, marker, candidate=None):
    from .overlays import lead_frames
    frames=[marker.frame]
    if marker.streamer:frames.append(max(0,marker.frame-lead_frames(marker,project.rate)))
    if marker.punch:frames.extend(punch_schedule(project,marker,candidate))
    return max(0,min(frames))


def validate_visual_timing(project, candidate=None):
    """Preflight all active beat punches; return one validated map snapshot."""
    linked=[marker for marker in project.markers if beat_linked(marker)]
    if not linked:return candidate
    candidate=_candidate(project,candidate)
    for marker in linked:punch_timing(project,marker,candidate)
    return candidate
