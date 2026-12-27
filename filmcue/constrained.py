"""Bounded exact construction across picture and final musical section anchors.

Each state integrates its own tempo and whole-bar meter changes. Future musical
anchors are resolved again after each meter transition. No failed beam search is
reported as an infeasibility proof. The ordinary no-rule solver is unchanged.
"""
from dataclasses import dataclass, replace
from fractions import Fraction as F
from bisect import bisect_right
from .solver import Candidate, Segment, MeterChange, Cancelled, evaluate, validate_map, _rank, _preferred, _effect_incoming
from .manual import position_time, position_beat, contradictions, evaluate_overrides

BEAM_WIDTH=48
MAX_EXPANSIONS=24000


@dataclass
class State:
    t: F
    b: F
    last: F
    segments: list
    meters: list
    done: frozenset=frozenset()
    score: float=0.
    hard: bool=False
    # An explicit effect is integrated as exact steps, with its incoming tempo
    # captured once. Steps are consumed without creating branches.
    effect_initial: tuple=()

    def candidate(self,mode):
        return Candidate(mode,self.meters[0].meter,self.segments or [Segment(F(0),F(0),self.last)],meters=self.meters)


def _boundary(rule,index,side):return (index,side),getattr(rule,side)


def _endpoint_beat(position,candidate):
    try:return position_beat(position,candidate)
    except ValueError:return None


def _consume(state,p):
    c=state.candidate('')
    reached=set(state.done)
    for i,r in enumerate(p.manual_overrides):
        if r.tempo_mode==r.meter_mode=='auto':continue
        for side in ('start','end'):
            key,pos=_boundary(r,i,side)
            if key in reached:continue
            value=_endpoint_beat(pos,c) if pos.kind=='bar' else position_time(pos,p,c)
            if value is not None and value==(state.b if pos.kind=='bar' else state.t):reached.add(key)
    return replace(state,done=frozenset(reached))


def _active(state,p):
    return [r for i,r in enumerate(p.manual_overrides) if (i,'start') in state.done and (i,'end') not in state.done]


def _meter_states(state,p):
    active=_active(state,p)
    required={r.meter for r in active if r.meter_mode=='lock'}
    if len(required)>1:return []
    current=state.meters[-1].meter
    if required:options=list(required)
    elif not p.constraints.allow_mixed_meter:options=[current]
    else:
        options=[current]
        options.extend(tuple(m) for m in p.constraints.meters if tuple(m) not in options)
        options.extend(r.meter for r in active if r.meter_mode=='prefer' and r.meter not in options)
    result=[]
    for meter in options:
        if meter==current:result.append(state);continue
        if not p.constraints.allow_mixed_meter:continue
        if state.candidate('').bar_start(state.b)!=state.b:continue
        # All section endpoints at this boundary have already been consumed.
        events=list(state.meters)
        if events[-1].beat==state.b:events[-1]=MeterChange(state.b,meter)
        else:events.append(MeterChange(state.b,meter))
        result.append(replace(state,meters=events,score=state.score+.01))
    return result


def _next_points(state,p,mode,effect_times,forced_bpm=None):
    """Next independent picture boundary and next musical boundary."""
    c=state.candidate(mode);times={p.time(p.frame_count)};beats=set()
    for i,r in enumerate(p.manual_overrides):
        if r.tempo_mode==r.meter_mode=='auto':continue
        for side in ('start','end'):
            key,pos=_boundary(r,i,side)
            if key in state.done:continue
            if pos.kind=='bar':
                b=_endpoint_beat(pos,c)
                if b is not None and b>state.b:beats.add(b)
            else:
                t=position_time(pos,p,c)
                if t>state.t:times.add(t)
    for m in p.markers:
        t=p.time(m.frame)
        if t>state.t and m.target!='free' and (m.locked or mode=='Sync-first' or mode=='Balanced' and m.priority in ('high','critical')):times.add(t)
    index=bisect_right(effect_times,state.t)
    if index<len(effect_times):times.add(effect_times[index])
    # When a fixed tempo cannot land a later downbeat in the current meter,
    # offer an intervening complete bar even if picture has no marker there.
    # At most 64 additional layers are explored, so this remains bounded.
    next_time=min(times)
    if forced_bpm is not None and p.constraints.allow_mixed_meter and not any(r.meter_mode=='lock' for r in _active(state,p)):
        need_bar=any(m.locked and m.target=='downbeat' and p.time(m.frame)==next_time for m in p.markers)
        length=c.grid('downbeat',state.b);origin=state.meters[-1].beat
        arrival=state.b+(next_time-state.t)*forced_bpm/60
        if need_bar and ((arrival-origin)/length).denominator!=1:
            next_bar=c.bar_start(state.b)+length
            if state.b<next_bar<arrival:beats.add(next_bar)
    return min(times),min(beats) if beats else None


def _effect_schedule(p):
    markers={m.id:m for m in p.markers};regions=[];times=set()
    for e in p.tempo_effects:
        start=p.time(markers[e.start_id].frame);end=p.time(markers[e.end_id].frame)
        steps=1 if e.kind=='fermata' else min(4096,max(2,((end-start)*96).__ceil__()))
        regions.append((e,start,end,steps))
        times.update(start+(end-start)*F(i,steps) for i in range(steps+1))
    return regions,sorted(times)


def _effect_tempo(state,regions,p):
    initial=dict(state.effect_initial)
    active=next(((e,start,end,steps) for e,start,end,steps in regions if start<=state.t<end),None)
    if active:
        e,start,end,steps=active
        if e.id not in initial:
            initial[e.id]=_effect_incoming(((s.seconds,s.bpm) for s in state.segments),start,p)
        incoming=initial[e.id]
        if e.kind=='fermata':
            bpm=60*e.hold_beats/(end-start)
            if bpm>=incoming:return None,None,'Fermata must be slower than its incoming tempo.'
        else:
            first=e.start_bpm if e.start_bpm is not None else incoming
            if (e.end_bpm-first)*(1 if e.kind=='accelerando' else -1)<=0:return None,None,'Tempo effect direction conflicts with its incoming tempo.'
            step=min(steps-1,((state.t-start)*steps/(end-start)).__floor__())
            bpm=first+(e.end_bpm-first)*F(step,steps-1)
        return bpm,tuple(initial.items()),None
    ended=next((e for e,start,end,steps in regions if state.t==end),None)
    if ended:
        incoming=initial.get(ended.id,state.last)
        return ended.resume_bpm if ended.resume_bpm is not None else incoming,tuple(initial.items()),None
    return None,tuple(initial.items()),None


def _grid_at_target(state,p,t,mode):
    candidate=state.candidate(mode);meter=state.meters[-1].meter
    length=F(meter[0]*4,meter[1]);unit=F(4,meter[1]);origin=state.meters[-1].beat
    grids=[]
    for m in p.markers:
        if p.time(m.frame)==t and m.target!='free':
            if m.locked or mode=='Sync-first' or mode=='Balanced' and m.priority in ('high','critical'):
                grids.append({'downbeat':length,'beat':unit,'subdivision':unit/2}[m.target])
    # Starting a different locked meter at picture time needs a whole-bar
    # arrival; this actively refits the preceding unlocked interval.
    for r in p.manual_overrides:
        if r.meter_mode=='lock' and r.meter!=meter and r.start.kind!='bar' and position_time(r.start,p,candidate)==t:grids.append(length)
    return max(grids) if grids else unit,origin


def _forced_span(p,start,end,regions):
    """Exact quarter-note advance if a future picture interval is all forced.

    This is a proposal generator, never a substitute for final verification.
    Musical endpoints are deliberately excluded from this lookahead: they are
    solved self-consistently by the event beam, not guessed as fixed times.
    """
    locked=[];boundaries={start,end}
    for r in p.manual_overrides:
        if r.tempo_mode!='lock' or r.start.kind=='bar' or r.end.kind=='bar':continue
        a=position_time(r.start,p,None);b=position_time(r.end,p,None)
        if max(start,a)<min(end,b):
            locked.append((a,b,r.bpm));boundaries.update((max(start,a),min(end,b)))
    steps=[]
    for e,a,b,count in regions:
        if max(start,a)>=min(end,b):continue
        if e.kind!='fermata' and e.start_bpm is None:return None
        for i in range(count):
            left=a+(b-a)*F(i,count);right=a+(b-a)*F(i+1,count)
            if max(start,left)>=min(end,right):continue
            bpm=60*e.hold_beats/(b-a) if e.kind=='fermata' else e.start_bpm+(e.end_bpm-e.start_bpm)*F(i,count-1)
            steps.append((left,right,bpm));boundaries.update((max(start,left),min(end,right)))
    points=sorted(boundaries);advance=F(0)
    for a,b in zip(points,points[1:]):
        values={bpm for left,right,bpm in locked+steps if left<=a<right}
        if len(values)!=1:return None
        advance+=(b-a)*next(iter(values))/60
    return advance


def _lookahead_tempos(state,p,mode,t,regions):
    cfg=p.constraints;dt=t-state.t;result=set()
    meter=state.meters[-1].meter;origin=state.meters[-1].beat
    targets=[]
    for m in sorted(p.markers,key=lambda m:m.frame):
        end=p.time(m.frame)
        if end>t and m.target!='free' and (m.locked or mode=='Sync-first' or mode=='Balanced' and m.priority in ('high','critical')):
            targets.append((end,{'downbeat':F(meter[0]*4,meter[1]),'beat':F(4,meter[1]),'subdivision':F(2,meter[1])}[m.target]))
    for end,grid in targets[:32]:
        advance=_forced_span(p,t,end,regions)
        if advance is None:continue
        low=((state.b+dt*cfg.min_bpm/60+advance-origin)/grid).__ceil__()
        high=((state.b+dt*cfg.max_bpm/60+advance-origin)/grid).__floor__()
        ideal=round((state.b+dt*_preferred(cfg)/60+advance-origin)/grid)
        for k in {low,high}|set(range(max(low,ideal-3),min(high,ideal+3)+1)):
            if low<=k<=high:result.add(60*(origin+k*grid-state.b-advance)/dt)
    return result


def _tempos(state,p,mode,t,b,effect_bpm,regions):
    active=_active(state,p)
    locked={r.bpm for r in active if r.tempo_mode=='lock'}
    if len(locked)>1:return []
    if effect_bpm is not None:
        if locked and effect_bpm not in locked:return []
        return [(effect_bpm,True)]
    if locked:return [(next(iter(locked)),True)]
    cfg=p.constraints;dt=t-state.t
    preferred=[r.bpm for r in active if r.tempo_mode=='prefer']
    desired=preferred[0] if preferred else _preferred(cfg)
    tempos={desired,state.last,cfg.min_bpm,cfg.max_bpm}
    tempos.update(_lookahead_tempos(state,p,mode,t,regions))
    grid,origin=_grid_at_target(state,p,t,mode)
    low=((state.b+dt*cfg.min_bpm/60-origin)/grid).__ceil__()
    high=((state.b+dt*cfg.max_bpm/60-origin)/grid).__floor__()
    ideal=round((state.b+dt*desired/60-origin)/grid)
    for k in {low,high}|set(range(max(low,ideal-4),min(high,ideal+4)+1)):
        if low<=k<=high:tempos.add(60*(origin+k*grid-state.b)/dt)
    if b is not None:tempos.add(60*(b-state.b)/dt)
    return [(bpm,False) for bpm in sorted(tempos) if cfg.min_bpm<=bpm<=cfg.max_bpm and
            (not state.segments or state.hard or abs(bpm-state.last)<=cfg.max_jump)]


def _append(state,bpm,hard,t,b,p,mode,initial):
    end=min(t,state.t+(b-state.b)*60/bpm) if b is not None else t
    if end<=state.t:return None
    beat=state.b+(end-state.t)*bpm/60
    segments=state.segments
    if not segments or segments[-1].bpm!=bpm:segments=segments+[Segment(state.b,state.t,bpm)]
    # A manual endpoint and an effect endpoint share one exact event, never a
    # short artificial epsilon segment used merely to pass a point check.
    desired=_preferred(p.constraints)
    seconds=end-state.t
    deviation=float(bpm-desired)**2*float(seconds)*.0001
    continuity=float(bpm-state.last)**2*(.0001 if mode=='Sync-first' else .001)
    preference=0.
    for r in _active(state,p):
        if r.tempo_mode=='prefer':preference+=float(bpm-r.bpm)**2*float(seconds)*.02
        if r.meter_mode=='prefer' and state.meters[-1].meter!=r.meter:preference+=2*float(seconds)
    nxt=State(end,beat,bpm,segments,state.meters,state.done,state.score+deviation+continuity+preference,hard,initial)
    c=nxt.candidate(mode)
    for m in p.markers:
        if p.time(m.frame)!=end or m.target=='free':continue
        error=c.time_at(c.nearest_grid(m.target,end))-end
        if m.locked and abs(error)*p.rate.fps>p.constraints.tolerance_frames:return None
        nxt.score+=float(error)**2*(10000 if mode=='Sync-first' else 100)
    return nxt


def _effect_metadata(c,p,regions):
    result=[]
    for e,start,end,steps in regions:
        incoming=_effect_incoming(((s.seconds,s.bpm) for s in c.segments),start,p)
        result.append({'id':e.id,'kind':e.kind,'start_id':e.start_id,'end_id':e.end_id,'start_seconds':str(start),'end_seconds':str(end),
                       'start_bpm':str(e.start_bpm if e.start_bpm is not None else incoming),
                       'end_bpm':str(60*e.hold_beats/(end-start) if e.kind=='fermata' else e.end_bpm),
                       'resume_bpm':str(e.resume_bpm if e.resume_bpm is not None else incoming),'hold_beats':str(e.hold_beats),'steps':steps})
    return result


def _search(p,mode,cancel):
    locked_meters={r.meter for r in p.manual_overrides if r.meter_mode=='lock'}
    initial_meters=list(dict.fromkeys([tuple(m) for m in p.constraints.meters]+[r.meter for r in p.manual_overrides if r.meter_mode!='auto']))
    if not p.constraints.allow_mixed_meter and locked_meters:initial_meters=sorted(locked_meters)
    states=[State(F(0),F(0),_preferred(p.constraints),[],[MeterChange(F(0),m)]) for m in initial_meters]
    regions,effect_times=_effect_schedule(p)
    complete=[];expanded=0;failures=[]
    end_cue=p.time(p.frame_count)
    # Each layer advances to one of the finite picture/musical/effect events.
    # States can differ in their endpoint ordering; no fixed-time approximation
    # is used for musical endpoints.
    max_layers=len(effect_times)+2*len(p.manual_overrides)+len(p.markers)+68
    for layer in range(max_layers):
        if cancel():raise Cancelled()
        next_states=[]
        for raw in states:
            if cancel():raise Cancelled()
            state=_consume(raw,p)
            if state.t==end_cue:
                c=state.candidate(mode);c.effects=_effect_metadata(c,p,regions)
                c=evaluate(c,p,check_effects=True)
                try:validate_map(c)
                except ValueError:continue
                complete.append(c)
                continue
            for state in _meter_states(state,p):
                effect_bpm,initial,error=_effect_tempo(state,regions,p)
                if error:failures.append(error);continue
                locked_tempos={r.bpm for r in _active(state,p) if r.tempo_mode=='lock'}
                forced_bpm=effect_bpm if effect_bpm is not None else next(iter(locked_tempos)) if len(locked_tempos)==1 else None
                t,b=_next_points(state,p,mode,effect_times,forced_bpm)
                for bpm,hard in _tempos(state,p,mode,t,b,effect_bpm,regions):
                    if not hard:expanded+=1
                    if expanded>MAX_EXPANSIONS:break
                    nxt=_append(state,bpm,hard,t,b,p,mode,initial)
                    if nxt is not None:next_states.append(nxt)
            if expanded>MAX_EXPANSIONS:break
        if expanded>MAX_EXPANSIONS or not next_states:break
        # Deduplicate equal future state, retaining its best-scoring history.
        unique={}
        for state in sorted(next_states,key=lambda s:s.score):
            key=(state.t,state.b,state.last,tuple(state.meters),state.done,state.hard,state.effect_initial)
            if key not in unique:unique[key]=state
        states=list(unique.values())[:BEAM_WIDTH]
    return min(complete,key=lambda c:_rank(c,p,mode)) if complete else None,failures


def solve_manual(p,cancel):
    issues=contradictions(p)
    result=[]
    from .storage import musical_signature
    signature=musical_signature(p)
    for mode in ('Sync-first','Musical-first','Balanced'):
        if cancel():raise Cancelled()
        candidate=None;failures=[]
        if not issues:candidate,failures=_search(p,mode,cancel)
        if candidate is None:
            reasons=issues or ['No solution found within the search limits. Manual sections, hit locks, whole-bar meter changes and explicit effects could not all be satisfied.']+list(dict.fromkeys(failures))
            candidate=evaluate(Candidate(mode,tuple(p.constraints.meters[0]),[Segment(F(0),F(0),_preferred(p.constraints))],issues=reasons),p)
        elif not candidate.valid:
            candidate.issues=['No solution found within the search limits.']+candidate.warnings
            evaluate(candidate,p)
        candidate.signature=signature
        candidate.explanation='Manual sections construct exact rational tempo intervals. Musical endpoints resolve against this final meter map; meter changes require complete bars. The bounded search uses at most 48 states per layer and 24000 unlocked interval proposals per strategy; exhaustion is not proof of infeasibility. Lock overrides search proposals; Prefer affects scoring; Auto adds no constraint.'
        result.append(candidate)
    return result
