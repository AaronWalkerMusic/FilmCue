"""Bounded exact bar combinations and gradual beat-sized tempo bridges.

These are proposals, not feasibility proofs. Every returned clock is validated
again by the caller against the original picture hits and authored constraints.
"""
from fractions import Fraction as F
from dataclasses import replace
from .solver import Candidate,Segment,MeterChange,Cancelled,validate_map,_preferred
from .model import hit_within_window

MAX_PLANS=40
MAX_BARS=128
MAX_STEPS=128


def _plans(p,c,start,end,allowed,cancel):
    """One- and two-meter runs, with an exact partial opening bar if needed."""
    beat=c.beat_at(start);current=c.meter_at(beat);length=F(current[0]*4,current[1])
    offset=c.bar_beat(beat)[2];prefix=[(current,length-offset)] if offset else []
    prefix_length=sum((n for _,n in prefix),F(0))
    targets={(end-start)*c.tempo_at(start)/60,(end-start)*_preferred(p.constraints)/60}
    options={};meters=list(dict.fromkeys([current]+list(allowed)))
    # Existing meter remains available only if authorized for the upcoming span.
    if current not in allowed and not offset:meters=list(allowed)
    def add(runs):
        spans=prefix+[(meter,F(meter[0]*4,meter[1])) for meter,count in runs for _ in range(count)]
        if not spans or len(spans)>MAX_BARS:return
        total=sum((length for _,length in spans),F(0));key=tuple(spans)
        score=min(abs(total-target) for target in targets)
        changes=sum(a[0]!=b[0] for a,b in zip(spans,spans[1:]))
        options[key]=(score,changes)
    for meter in meters:
        if cancel():raise Cancelled()
        length=F(meter[0]*4,meter[1])
        for target in targets:
            ideal=round((target-prefix_length)/length)
            for count in range(max(0,ideal-2),min(MAX_BARS,ideal+2)+1):add([(meter,count)])
    if len(meters)>1:
        for first in meters:
            if cancel():raise Cancelled()
            left=F(first[0]*4,first[1])
            for second in meters:
                if cancel():raise Cancelled()
                if second==first:continue
                right=F(second[0]*4,second[1])
                for target in targets:
                    high=min(MAX_BARS-1,max(1,int((target-prefix_length)/left)+2))
                    # Favor a short changed-meter run near either end, plus small
                    # exact combinations. Long spans do not expand every ordering.
                    counts=set(range(1,min(16,high)+1))|set(range(max(1,high-4),high+1))
                    for n in counts:
                        ideal=round((target-prefix_length-n*left)/right)
                        for m in (ideal-1,ideal,ideal+1):
                            if m>0 and n+m<=MAX_BARS:add([(first,n),(second,m)])
    return [list(key) for key in sorted(options,key=lambda key:(*options[key],key))[:MAX_PLANS]]


def bridge_candidates(p,c,start,end,allowed,cancel=lambda:False):
    """Fit exact end time using legal meters and <=max_jump tempo steps.

    Meter transitions occur only after complete bars. Tempo transitions first
    try bars, then denominator beats if gentler subdivisions are necessary.
    Time-per-quarter is interpolated rationally, so the final anchor is exact.
    """
    if end<=start:return []
    if cancel():raise Cancelled()
    cfg=p.constraints;start_beat=c.beat_at(start);last=c.tempo_at(start)
    initial=not c.segments or start==0
    firsts={last,max(cfg.min_bpm,last-cfg.max_jump),min(cfg.max_bpm,last+cfg.max_jump)}
    desired=_preferred(cfg)
    if initial or abs(desired-last)<=cfg.max_jump:firsts.add(desired)
    results=[];seen=set()
    for spans in _plans(p,c,start,end,allowed,cancel):
        if cancel():raise Cancelled()
        for subdivide in (False,True):
            steps=[]
            for meter,length in spans:
                unit=F(4,meter[1]) if subdivide else length
                remaining=length
                while remaining:
                    part=min(unit,remaining);steps.append((meter,part));remaining-=part
                    if len(steps)>MAX_STEPS:break
                if len(steps)>MAX_STEPS:break
            if len(steps)>MAX_STEPS:continue
            total=sum((n for _,n in steps),F(0));weight=sum((i*n for i,(_,n) in enumerate(steps)),F(0))
            starts=firsts|{60*total/(end-start)}
            for first in sorted(starts):
                if not cfg.min_bpm<=first<=cfg.max_bpm or not initial and abs(first-last)>cfg.max_jump:continue
                tau=60/first
                if not weight:
                    if tau*total!=end-start:continue
                    slope=F(0)
                else:slope=(end-start-tau*total)/weight
                tempos=[]
                for i in range(len(steps)):
                    duration=tau+i*slope
                    if duration<=0:break
                    bpm=60/duration
                    if not cfg.min_bpm<=bpm<=cfg.max_bpm or tempos and abs(bpm-tempos[-1])>cfg.max_jump:break
                    tempos.append(bpm)
                if len(tempos)!=len(steps):continue
                segments=[s for s in c.segments if s.seconds<start];meters=[m for m in c.meters if m.beat<=start_beat]
                beat=start_beat;seconds=start;index=0
                for meter,length in spans:
                    if not meters or meters[-1].meter!=meter:
                        if meters and meters[-1].beat==beat:meters[-1]=MeterChange(beat,meter)
                        else:meters.append(MeterChange(beat,meter))
                    remaining=length
                    while remaining:
                        _,part=steps[index];bpm=tempos[index]
                        if not segments or segments[-1].bpm!=bpm:segments.append(Segment(beat,seconds,bpm))
                        seconds+=part*60/bpm;beat+=part;remaining-=part;index+=1
                if seconds!=end:raise AssertionError('Exact bridge failed its integrated endpoint.')
                candidate=Candidate(c.name,meters[0].meter,segments,meters=meters)
                key=(tuple(candidate.segments),tuple(candidate.meters))
                if key in seen:continue
                seen.add(key)
                try:validate_map(candidate)
                except ValueError:continue
                results.append(candidate)
    # Keep continuity and simplicity diverse; exact target/requirements ranking
    # is done after this finite proposal list is attached to its search state.
    def cost(candidate):
        new=[s for s in candidate.segments if s.seconds>=start]
        jumps=sum(float(b.bpm-a.bpm)**2 for a,b in zip(candidate.segments,candidate.segments[1:]))
        deviation=sum(float(s.bpm-desired)**2 for s in new)/max(1,len(new))
        return jumps*.01+deviation*.01+len(new)*.01+(len(candidate.meters)-len(c.meters))*.01
    return sorted(results,key=cost)[:8]


def search_bridges(p,mode,cancel):
    """Supplement the ordinary solver with complete-bar paths between hits."""
    from .solver import evaluate,_rank,_anchor_times
    if p.tempo_effects:return None
    anchors=sorted({m.frame for m in p.markers if m.frame>p.cue_start and m.target!='free' and
        (m.locked or mode=='Sync-first' or m.priority in ('critical','high') or p.constraints.meter_policy=='flexible')})
    if not anchors or len(anchors)>32:return None
    cfg=p.constraints
    initial=list(cfg.meters) if cfg.desired_meter is None else [tuple(cfg.desired_meter)]+[m for m in cfg.meters if m!=tuple(cfg.desired_meter)]
    starts=initial[:1] if cfg.allow_mixed_meter else initial[:8]
    states=[(F(0),Candidate(mode,m,[Segment(F(0),F(0),_preferred(cfg))])) for m in starts]
    for frame in anchors:
        if cancel():raise Cancelled()
        times=sorted({t for m in p.markers if m.frame==frame for t in _anchor_times(p,m)})
        proposals=[]
        for start,c in states:
            allowed=cfg.meters if cfg.allow_mixed_meter else [c.meter]
            for end in times:
                for candidate in bridge_candidates(p,c,start,end,allowed,cancel):
                    evaluate(candidate,p);proposals.append((end,candidate))
        if not proposals:return None
        # Rank only hits already passed: extrapolated future errors must not
        # discard a prefix that can align those future anchors independently.
        def rank(item):
            end,c=item;errors=c.errors;valid=c.valid
            prefix=replace(p,markers=[m for m in p.markers if p.time(m.frame)<=end])
            hits={m.id:m for m in prefix.markers};c.errors=[e for e in errors if e.marker_id in hits]
            c.valid=all(not e.locked or hit_within_window(prefix,hits[e.marker_id],e.seconds) for e in c.errors)
            value=_rank(c,prefix,mode);c.errors=errors;c.valid=valid;return value
        states=sorted(proposals,key=rank)[:6]
    return min((evaluate(c,p) for _,c in states),key=lambda c:_rank(c,p,mode))
