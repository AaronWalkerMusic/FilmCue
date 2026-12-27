"""Bounded, transparent tempo search. Exact final times; float ranking only.

No feasibility proof is inferred from an exhausted bounded search.
Quarter notes are the musical time unit even in compound meter.
"""
from dataclasses import dataclass,field
from fractions import Fraction as F
from bisect import bisect_right
from .model import (PRIORITIES, METER_DENOMINATORS, marker_timing_window,
                    hit_within_window, hit_window_excess)

class Cancelled(Exception): pass

@dataclass(frozen=True)
class Segment:
    beat: F
    seconds: F
    bpm: F

@dataclass(frozen=True)
class MeterChange:
    beat: F
    meter: tuple

@dataclass(frozen=True)
class HitError:
    marker_id: str
    label: str
    beat: F
    seconds: F
    locked: bool
    priority: str
    target: str

@dataclass
class Candidate:
    name: str
    meter: tuple
    segments: list[Segment]
    errors: list[HitError]=field(default_factory=list)
    warnings: list[str]=field(default_factory=list)
    valid: bool=True
    explanation: str=''
    meters: list[MeterChange]=field(default_factory=list)
    effects: list[dict]=field(default_factory=list)
    issues: list[str]=field(default_factory=list)
    signature: str=''

    def __post_init__(self):
        self.meter=tuple(self.meter)
        if not self.meters:self.meters=[MeterChange(F(0),self.meter)]

    def meter_at(self,beat):
        event=self.meters[0]
        for other in self.meters[1:]:
            if other.beat>beat:break
            event=other
        return event.meter

    def bar_beat(self,beat):
        """One-based bar and denominator beat, plus quarter-note offset in bar."""
        bar=1;event=self.meters[0]
        for other in self.meters[1:]:
            if other.beat>beat:break
            bar+=int((other.beat-event.beat)/F(event.meter[0]*4,event.meter[1]))
            event=other
        length=F(event.meter[0]*4,event.meter[1]);unit=F(4,event.meter[1])
        bars=(F(beat)-event.beat)//length;offset=F(beat)-event.beat-bars*length
        return bar+bars,1+offset//unit,offset

    def bar_start(self,beat):return F(beat)-self.bar_beat(beat)[2]

    def nearest_grid(self,target,seconds,*,window=None):
        """Closest permitted grid, then absolute closest if none is permitted.

        Window is an optional exact (early_seconds, late_seconds) pair.
        Checking both temporal neighbors handles one-sided allowances even
        when the absolute closest grid lies on the forbidden side. Meter
        boundaries are also grids; tempo steps use the same integrated clock.
        """
        b=self.beat_at(seconds)
        if target=='free':return b
        options=set()
        for i,event in enumerate(self.meters):
            end=self.meters[i+1].beat if i+1<len(self.meters) else None
            g=self.grid(target,event.beat)
            k=max(0,(b-event.beat)//g)
            for n in (k,k+1):
                q=event.beat+n*g
                if end is None or q<=end:options.add(q)
            options.add(event.beat)
            if end is not None:options.add(end)
        def key(q):
            error=self.time_at(q)-seconds
            outside=window is not None and not -window[0]<=error<=window[1]
            return outside,abs(error),q
        return min(options,key=key)

    def time_at(self,beat):
        s=self.segments[max(0,bisect_right(self.segments,beat,key=lambda s:s.beat)-1)]
        return s.seconds+(beat-s.beat)*60/s.bpm

    def beat_at(self,seconds):
        s=self.segments[max(0,bisect_right(self.segments,seconds,key=lambda s:s.seconds)-1)]
        return s.beat+(seconds-s.seconds)*s.bpm/60

    def tempo_at(self,seconds):
        return self.segments[max(0,bisect_right(self.segments,seconds,key=lambda s:s.seconds)-1)].bpm

    def grid(self,target,beat=0):
        n,d=self.meter_at(beat)
        return {'downbeat':F(n*4,d),'beat':F(4,d),'subdivision':F(2,d),'free':F(0)}[target]

def nearest_hit_grid(candidate,project,marker,*,target=None):
    early,late=marker_timing_window(project,marker)
    return candidate.nearest_grid(target or marker.target,project.time(marker.frame),
                                  window=(early/project.rate.fps,late/project.rate.fps))


def evaluate(candidate,project,check_manual=True,check_effects=False):
    candidate.errors=[];candidate.warnings=list(candidate.issues);candidate.valid=not candidate.issues
    for m in sorted(project.markers,key=lambda x:x.frame):
        if m.frame<project.cue_start:
            if m.locked:
                candidate.valid=False;candidate.warnings.append(f'{m.label}: locked marker is before cue start.')
            continue
        t=project.time(m.frame);b=nearest_hit_grid(candidate,project,m)
        e=candidate.time_at(b)-t
        candidate.errors.append(HitError(m.id,m.label,b,e,m.locked,m.priority,m.target))
        if m.locked and not hit_within_window(project,m,e):
            early,late=marker_timing_window(project,m)
            candidate.valid=False;candidate.warnings.append(f'{m.label}: lock misses by {e*project.rate.fps} signed frames (positive = grid later than picture; tolerance early {float(early):g} ({early} exact), late {float(late):g} ({late} exact) frames). No valid solution found in this search.')
    if check_manual and project.manual_overrides:
        from .manual import evaluate_overrides
        violations=evaluate_overrides(candidate,project)
        candidate.warnings.extend(violations)
        if violations:candidate.valid=False
    if check_effects and project.tempo_effects:
        violations=evaluate_effects(candidate,project)
        candidate.warnings.extend(violations)
        if violations:candidate.valid=False
    return candidate


def _effect_incoming(events,start,project):
    """Incoming is strictly before start; cue zero uses the project base.

    No clock interval exists before cue zero. Its reproducible base is the
    desired BPM, or the range midpoint when no desired BPM is set. Neither a
    same-time normal event nor an adjacent effect's return owns a new start.
    """
    if start==0:return _preferred(project.constraints)
    return max(((t,bpm) for t,bpm in events if t<start),key=lambda event:event[0])[1]


def evaluate_effects(candidate,project):
    """Verify the actual clock, not merely saved effect IDs or descriptions."""
    markers={m.id:m for m in project.markers};issues=[]
    starts={project.time(markers[e.start_id].frame) for e in project.tempo_effects}
    for effect in project.tempo_effects:
        start=project.time(markers[effect.start_id].frame);end=project.time(markers[effect.end_id].frame)
        incoming=_effect_incoming(((s.seconds,s.bpm) for s in candidate.segments),start,project)
        initial=effect.start_bpm if effect.start_bpm is not None else incoming
        steps=1 if effect.kind=='fermata' else min(4096,max(2,((end-start)*96).__ceil__()))
        if effect.kind!='fermata' and (effect.end_bpm-initial)*(1 if effect.kind=='accelerando' else -1)<=0:
            issues.append(f'{effect.kind.title()} effect has the wrong tempo direction.')
        if effect.kind=='fermata' and 60*effect.hold_beats/(end-start)>=incoming:
            issues.append('Fermata effect must be slower than its incoming tempo.')
        if effect.kind=='fermata':expected=[(start,60*effect.hold_beats/(end-start))]
        else:expected=[(start+(end-start)*F(i,steps),initial+(effect.end_bpm-initial)*F(i,steps-1)) for i in range(steps)]
        # Compare every constant interval, including injected/tampered events.
        times=sorted({t for t,bpm in expected}|{s.seconds for s in candidate.segments if start<=s.seconds<end})
        index=0
        for t in times:
            while index+1<len(expected) and expected[index+1][0]<=t:index+=1
            if candidate.tempo_at(t)!=expected[index][1]:
                issues.append(f'{effect.kind.title()} effect does not match the actual tempo map.');break
        if end not in starts and end<project.time(project.frame_count):
            resume=effect.resume_bpm if effect.resume_bpm is not None else incoming
            if candidate.tempo_at(end)!=resume:
                issues.append(f'{effect.kind.title()} effect return tempo does not match the actual map.')
    return issues

def validate_map(c):
    """Reject malformed clocks before persistence or export. All arithmetic is exact."""
    if not c.segments or len(c.segments)>270000:raise ValueError('Invalid tempo-event count.')
    for i,s in enumerate(c.segments):
        if any(not isinstance(v,(int,F)) or isinstance(v,bool) for v in (s.beat,s.seconds,s.bpm)):raise ValueError('Tempo events must use exact finite rational values.')
        if s.bpm<=0 or not 1<=round(F(60_000_000)/s.bpm)<=16_777_215:raise ValueError('Tempo is outside the positive finite MIDI range.')
        if i==0:
            if s.beat!=0 or s.seconds!=0:raise ValueError('Tempo map must begin at cue beat/time zero.')
        else:
            prev=c.segments[i-1]
            if s.beat<=prev.beat or s.seconds!=prev.seconds+(s.beat-prev.beat)*60/prev.bpm:raise ValueError('Tempo map must be strictly ordered and continuous.')
    if not c.meters or c.meters[0].beat!=0 or tuple(c.meters[0].meter)!=tuple(c.meter):raise ValueError('Meter map must begin with the initial meter at beat zero.')
    for i,event in enumerate(c.meters):
        n,d=event.meter
        if type(n) is not int or type(d) is not int or not 1<=n<=255 or d not in METER_DENOMINATORS:raise ValueError('Invalid meter event.')
        if not isinstance(event.beat,(int,F)) or event.beat<0:raise ValueError('Invalid meter-event beat.')
        if i:
            prev=c.meters[i-1];bars=(event.beat-prev.beat)/F(prev.meter[0]*4,prev.meter[1])
            if bars<=0 or bars.denominator!=1:raise ValueError('Meter changes must occur at complete bar boundaries.')
    return c

def _apply_effects(c,p,cancel):
    """Overlay picture-time regions, then integrate their real step tempos.

    Meter events retain their musical bar positions. Explicit effects may shift
    their picture times and invalidate locks; the final map is always evaluated.
    """
    if not p.tempo_effects:return c
    markers={m.id:m for m in p.markers};events={s.seconds:s.bpm for s in c.segments};metadata=[];issues=[]
    for effect in sorted(p.tempo_effects,key=lambda e:markers[e.start_id].frame):
        if cancel():raise Cancelled()
        start=p.time(markers[effect.start_id].frame);end=p.time(markers[effect.end_id].frame);duration=end-start
        incoming=_effect_incoming(events.items(),start,p)
        initial=effect.start_bpm if effect.start_bpm is not None else incoming
        resume=effect.resume_bpm if effect.resume_bpm is not None else incoming
        events={t:bpm for t,bpm in events.items() if not start<=t<=end}
        if effect.kind=='fermata':
            held=60*effect.hold_beats/duration
            if held>=incoming:issues.append('Fermata beat span must produce a tempo slower than the incoming tempo.')
            events[start]=held;steps=1
        else:
            direction=1 if effect.kind=='accelerando' else -1
            if (effect.end_bpm-initial)*direction<=0:issues.append(f'{effect.kind.title()}: end tempo has the wrong direction for the incoming start tempo; choose an explicit start tempo.')
            steps=min(4096,max(2,(duration*96).__ceil__()))
            for i in range(steps):
                if i%128==0 and cancel():raise Cancelled()
                events[start+duration*F(i,steps)]=initial+(effect.end_bpm-initial)*F(i,steps-1)
        events[end]=resume
        metadata.append({'id':effect.id,'kind':effect.kind,'start_id':effect.start_id,'end_id':effect.end_id,'start_seconds':str(start),'end_seconds':str(end),'start_bpm':str(initial),'end_bpm':str(effect.end_bpm if effect.kind!='fermata' else held),'resume_bpm':str(resume),'hold_beats':str(effect.hold_beats),'steps':steps})
    segments=[];beat=F(0);previous=F(0);last=None
    for time,bpm in sorted(events.items()):
        if last is not None:beat+=(time-previous)*last/60
        # Keep explicit region endpoint events even when their tempo matches.
        segments.append(Segment(beat,time,bpm));previous=time;last=bpm
    result=Candidate(c.name,c.meter,segments,meters=list(c.meters),effects=metadata,issues=issues)
    validate_map(result)
    return evaluate(result,p,check_effects=True)

def _rank(c,p,mode):
    weighted=sum(PRIORITIES[e.priority]*float(e.seconds)**2 for e in c.errors)
    jumps=sum(float(b.bpm-a.bpm)**2 for a,b in zip(c.segments,c.segments[1:]))
    deviation=(sum(float(s.bpm-p.constraints.initial_bpm)**2 for s in c.segments)/len(c.segments)) if p.constraints.initial_bpm is not None else 0
    if mode=='Sync-first': score=weighted*10000+jumps*.0001+deviation*.00001
    elif mode=='Balanced': score=weighted*100+jumps*.001+len(c.segments)*.08+deviation*.05
    else: score=weighted*10+deviation*.01
    # Locks dominate all aesthetic scores, without concealing an unsatisfied lock.
    markers={m.id:m for m in p.markers}
    lock_error=0.
    for e in c.errors:
        if not e.locked:continue
        marker=markers[e.marker_id]
        excess=hit_window_excess(p,marker,e.seconds)
        if excess:
            # Retain legacy invalid-map ordering when no override is present.
            lock_error+=float(abs(e.seconds) if marker.timing_early_frames is None else excess/p.rate.fps)
    preference=0 if p.constraints.desired_meter is None or c.meter==tuple(p.constraints.desired_meter) else .25
    if p.manual_overrides:
        from .manual import preference_penalty
        preference+=preference_penalty(c,p)
    policy=p.constraints.meter_policy
    meter_cost=(len(c.meters)-1)*({'adaptive':.8,'flexible':.002}.get(policy,.01))
    if policy=='flexible':
        # Unlocked hits still express a downbeat preference; explicit locks stay dominant.
        score+=sum(PRIORITIES[m.priority]*float(c.time_at(nearest_hit_grid(c,p,m,target='downbeat'))-p.time(m.frame))**2*2000 for m in p.markers if m.target!='free' and m.frame>=p.cue_start)
    if policy in ('adaptive','flexible'):
        score+=deviation*(.005 if policy=='adaptive' else .02)+jumps*.005
    if p.constraints.prefer_odd_meters:
        preference+=sum(.03 for event in c.meters if event.meter[0]%2==0 or event.meter[0]<5)/len(c.meters)
    return (not c.valid,lock_error,score+preference+meter_cost)

def _preferred(c):return c.initial_bpm if c.initial_bpm is not None else (c.min_bpm+c.max_bpm)/2


def tempo_jump_warnings(candidate,project):
    """Describe every over-limit step without changing validity or authored rules."""
    from .manual import position_time
    result=[];markers={m.id:m for m in project.markers}
    for previous,current in zip(candidate.segments,candidate.segments[1:]):
        jump=abs(current.bpm-previous.bpm)
        if jump<=project.constraints.max_jump:continue
        origin=None
        for rule in project.manual_overrides:
            if rule.tempo_mode!='lock' or rule.bpm!=current.bpm:continue
            try:start=position_time(rule.start,project,candidate);end=position_time(rule.end,project,candidate)
            except ValueError:continue
            if start<=current.seconds<end:origin='manual lock “'+rule.name+'”';break
        if origin is None:
            for effect in project.tempo_effects:
                if effect.start_id not in markers or effect.end_id not in markers:continue
                start=project.time(markers[effect.start_id].frame);end=project.time(markers[effect.end_id].frame)
                if start<=current.seconds<=end:origin=effect.kind+' effect';break
        frame=round(project.cue_start+current.seconds*project.rate.fps)
        tag='Authored '+origin if origin else 'Automatic change exceeding the search limit'
        result.append(f'{project.timecode(frame)}: {float(previous.bpm):g} → {float(current.bpm):g} BPM; jump {float(jump):g} BPM exceeds {float(project.constraints.max_jump):g} BPM. {tag}.')
    return result


def _verify_generated_jumps(candidate,project):
    """Final safeguard after an effect overlay or multi-interval construction."""
    violations=[note for note in tempo_jump_warnings(candidate,project) if note.endswith('Automatic change exceeding the search limit.')]
    if violations:
        candidate.issues=list(dict.fromkeys(candidate.issues+violations))
        evaluate(candidate,project,check_effects=True)
    return candidate

def _anchor_times(p,m):
    """Bounded explicit-window proposals; scene-default searches stay unchanged."""
    time=p.time(m.frame)
    if m.timing_early_frames is None:return (time,)
    early,late=marker_timing_window(p,m)
    return tuple(sorted({time,time-early/p.rate.fps,time+late/p.rate.fps}))


def _stable(p,meter,cancel):
    c=p.constraints
    tempos={_preferred(c),c.min_bpm,c.max_bpm}
    tempos.update(F(i,2) for i in range((c.min_bpm*2).__ceil__(),(c.max_bpm*2).__floor__()+1))
    proto=Candidate('',meter,[])
    for m in p.markers:
        if m.frame<=p.cue_start or m.target=='free': continue
        g=proto.grid(m.target)
        for time in _anchor_times(p,m):
            if time<=0:continue
            center=round(time*_preferred(c)/60/g)
            for k in range(max(1,center-3),center+4):
                bpm=60*g*k/time
                if c.min_bpm<=bpm<=c.max_bpm:tempos.add(bpm)
    best=None
    for i,bpm in enumerate(sorted(tempos)):
        if i%16==0 and cancel(): raise Cancelled()
        candidate=evaluate(Candidate('Musical-first',meter,[Segment(F(0),F(0),bpm)]),p)
        if best is None or _rank(candidate,p,'Musical-first')<_rank(best,p,'Musical-first'): best=candidate
    return best

def _anchored(p,meter,mode,cancel):
    c=p.constraints
    anchors=[m for m in sorted(p.markers,key=lambda m:m.frame) if m.frame>p.cue_start and m.target!='free' and (mode=='Sync-first' or m.locked or m.priority in ('critical','high'))]
    # Coincident markers share a timestamp; strongest grid wins for anchors.
    grouped={}
    proto=Candidate('',meter,[])
    for m in anchors:
        prev=grouped.get(m.frame)
        if prev is None or proto.grid(m.target)>proto.grid(prev.target): grouped[m.frame]=m
    anchors=list(grouped.values())
    states=[(0.,F(0),F(0),_preferred(c),[])]
    for m in anchors:
        if cancel(): raise Cancelled()
        g=proto.grid(m.target);next_states=[]
        for score,beat,previous,last_bpm,segments in states:
            for t in _anchor_times(p,m):
                dt=t-previous
                if dt<=0:continue
                low=((beat+dt*c.min_bpm/60)/g).__ceil__()
                high=((beat+dt*c.max_bpm/60)/g).__floor__()
                ideal=round((beat+dt*last_bpm/60)/g)
                options={low,high}
                options.update(range(max(low,ideal-5),min(high,ideal+5)+1))
                for k in sorted(options):
                    if not low<=k<=high: continue
                    b=k*g;delta=b-beat
                    if delta<=0: continue
                    bpm=60*delta/dt
                    if segments and abs(bpm-last_bpm)>c.max_jump: continue
                    penalty=float(bpm-last_bpm)**2*(.001 if mode=='Balanced' else .0001)+(float(bpm-c.initial_bpm)**2*.00005 if c.initial_bpm is not None else 0)
                    next_states.append((score+penalty,b,t,bpm,segments+[Segment(beat,previous,bpm)]))
        if not next_states: return None
        states=sorted(next_states,key=lambda x:x[0])[:24]
    if not anchors: return None
    candidates=[]
    for _,b,t,bpm,segments in states:
        # Last segment tempo naturally continues beyond its anchor.
        simplified=[]
        for s in segments:
            if not simplified or simplified[-1].bpm!=s.bpm: simplified.append(s)
        candidates.append(evaluate(Candidate(mode,meter,simplified),p))
    return min(candidates,key=lambda x:_rank(x,p,mode))

def _mixed(p,mode,cancel):
    """Bounded beam: each anchor ends whole bars; signatures change at their starts."""
    c=p.constraints
    anchors=sorted({m.frame for m in p.markers if m.frame>p.cue_start and m.target!='free' and (mode=='Sync-first' or m.locked or m.priority in ('critical','high'))})
    if c.meter_policy=='adaptive':anchors=sorted({m.frame for m in p.markers if m.frame>p.cue_start and m.target=='downbeat' and m.locked})
    elif c.meter_policy=='flexible':anchors=sorted({m.frame for m in p.markers if m.frame>p.cue_start and m.target!='free'})
    states=[(0.,F(0),F(0),_preferred(c),[],[])]
    for frame in anchors:
        if cancel():raise Cancelled()
        times=sorted({time for m in p.markers if m.frame==frame for time in _anchor_times(p,m)})
        next_states=[]
        for score,b,previous,last,segments,meters in states:
            for t in times:
                if t<=previous:continue
                dt=t-previous
                for raw in c.meters:
                    meter=tuple(raw);length=F(meter[0]*4,meter[1])
                    low=max(1,(dt*c.min_bpm/60/length).__ceil__());high=(dt*c.max_bpm/60/length).__floor__()
                    ideal=round(dt*last/60/length)
                    options={low,high}|set(range(max(low,ideal-2),min(high,ideal+2)+1))
                    for bars in sorted(options):
                        if not low<=bars<=high:continue
                        bpm=60*bars*length/dt
                        if segments and abs(bpm-last)>c.max_jump:continue
                        changed=bool(meters and meters[-1].meter!=meter)
                        events=meters+[MeterChange(b,meter)] if not meters or changed else meters
                        penalty=float(bpm-last)**2*.001+((.8 if c.meter_policy=='adaptive' else .01 if c.meter_policy=='flexible' else .1) if changed else 0)
                        if c.prefer_odd_meters and (meter[0]%2==0 or meter[0]<5):penalty+=.03
                        if c.initial_bpm is not None:penalty+=float(bpm-c.initial_bpm)**2*.00005
                        if not meters and c.desired_meter is not None and meter!=tuple(c.desired_meter):penalty+=.25
                        ss=segments+[Segment(b,previous,bpm)] if not segments or segments[-1].bpm!=bpm else segments
                        next_states.append((score+penalty,b+bars*length,t,bpm,ss,events))
        if not next_states:return None
        states=sorted(next_states,key=lambda x:x[0])[:32]
    if not anchors:return None
    options=[evaluate(Candidate(mode,ms[0].meter,ss,meters=ms),p) for _,b,t,bpm,ss,ms in states]
    return min(options,key=lambda x:_rank(x,p,mode))

def solve(project,cancel=lambda:False):
    project.validate()
    if cancel(): raise Cancelled()
    if any(r.tempo_mode!='auto' or r.meter_mode!='auto' for r in project.manual_overrides):
        from .constrained import solve_manual
        return solve_manual(project,cancel)
    per_mode={n:[] for n in ('Sync-first','Musical-first','Balanced')}
    for meter in project.constraints.meters:
        stable=_stable(project,tuple(meter),cancel)
        per_mode['Musical-first'].append(stable)
        for mode in ('Sync-first','Balanced'):
            anchored=_anchored(project,tuple(meter),mode,cancel)
            fallback=evaluate(Candidate(mode,tuple(meter),list(stable.segments)),project)
            # Keep the steady alternative until effects and final jump checks
            # have run. An authored return can invalidate an anchored map's
            # later automatic step without invalidating this steady fallback.
            per_mode[mode].extend([fallback]+([anchored] if anchored else []))
    if project.constraints.allow_mixed_meter:
        for mode in per_mode:
            mixed=_mixed(project,mode,cancel)
            if mixed is not None:per_mode[mode].append(mixed)
    # Supplemental whole-bar combinations can preserve a steady pulse where
    # one meter per hit interval cannot. Gradual bridges honor every automatic
    # jump even when the useful solution needs several intermediate changes.
    if project.constraints.allow_mixed_meter or project.constraints.max_jump<=5:
        from .alignment import search_bridges
        for mode in per_mode:
            bridged=search_bridges(project,mode,cancel)
            if bridged is not None:per_mode[mode].append(bridged)
    if project.tempo_effects:
        per_mode={mode:[_apply_effects(c,project,cancel) for c in options] for mode,options in per_mode.items()}
    per_mode={mode:[_verify_generated_jumps(c,project) for c in options] for mode,options in per_mode.items()}
    result=[min(options,key=lambda x:_rank(x,project,mode)) for mode,options in per_mode.items()]
    explanations=['Prioritizes hit synchronization; desired tempo remains a preference.','Favors musical continuity and staying near your desired tempo.','Balances important hits, desired tempo and fewer changes.']
    from .storage import musical_signature
    signature=musical_signature(project)
    for c,explanation in zip(result,explanations):
        c.signature=signature
        c.explanation=explanation+(' Meter changes occur at complete bars.' if len(c.meters)>1 else ' This proposal keeps one meter.')+' Automatic tempo steps respect Maximum jump. The search considers combined bars and gradual changes; it may not find every possible solution.'
        if project.constraints.meter_policy!='legacy':c.explanation+=' Meter flexibility: '+project.constraints.meter_policy+'.'
        if c.effects:c.explanation+=' Your explicit tempo effects keep their requested values, including authored steps beyond the automatic jump limit. Required hits are checked against the final map.'
    if cancel(): raise Cancelled()
    return result
