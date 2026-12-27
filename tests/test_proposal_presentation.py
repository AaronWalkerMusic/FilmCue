"""Read-only proposal statistics and conservative conflict editor targets."""
import copy
from fractions import Fraction as F

from filmcue.model import Project, Marker, ManualOverride, MusicPosition, TempoEffect
from filmcue.solver import Candidate, Segment, MeterChange, HitError


def helpers():
    from filmcue import presentation
    return presentation


def clock(events, **kwargs):
    segments=[]
    beat=F(0)
    for seconds,bpm in events:
        seconds,bpm=F(seconds),F(bpm)
        if segments:
            prev=segments[-1]
            beat+=(seconds-prev.seconds)*prev.bpm/60
        segments.append(Segment(beat,seconds,bpm))
    return Candidate('Proposal',(4,4),segments,**kwargs)


def test_required_error_is_exact_worst_by_id_not_free_or_duplicate_label():
    p=Project(markers=[Marker(id='required',label='Same',locked=True),
                       Marker(id='preference',label='Same'),Marker(id='free',target='free')])
    c=clock([(0,120)])
    c.errors=[HitError('required','stale name',F(0),F(-1,16),False,'medium','beat'),
              HitError('preference','Same',F(0),F(10),True,'medium','beat'),
              HitError('free','Free',F(0),F(0),False,'medium','free')]
    result=helpers().proposal_summary(p,c)
    assert result['worst_required_frames']==F(3,2)
    assert helpers().proposal_summary(Project(),c)['worst_required_frames'] is None


def test_ramp_is_one_region_and_internal_samples_are_not_boundary_jumps():
    p=Project(frame_count=240)
    effect={'id':'ramp','kind':'accelerando','start_seconds':'2','end_seconds':'4',
            'start_bpm':'70','end_bpm':'170','resume_bpm':'160'}
    c=clock([(0,60),(2,70),(F(5,2),100),(3,140),(F(7,2),170),(4,160)],effects=[effect])
    result=helpers().proposal_summary(p,c)
    assert result=={'worst_required_frames':None,'min_bpm':F(60),'max_bpm':F(170),
                   'largest_boundary_jump_bpm':F(10),'tempo_region_count':3,
                   'effect_region_count':1,'meter_change_count':0}


def test_all_adjacent_effect_and_meter_transitions_are_counted():
    p=Project(frame_count=240)
    effects=[{'id':str(i),'kind':'fermata','start_seconds':str(start),
              'end_seconds':str(end),'start_bpm':str(bpm),'end_bpm':str(bpm),
              'resume_bpm':'120'} for i,(start,end,bpm) in enumerate([(2,4,30),(4,6,80)])]
    c=clock([(0,120),(2,30),(4,80),(6,120)],effects=effects,
            meters=[MeterChange(F(0),(4,4)),MeterChange(F(4),(3,4)),
                    MeterChange(F(7),(3,4)),MeterChange(F(10),(5,8))])
    result=helpers().proposal_summary(p,c)
    assert result['tempo_region_count']==4 and result['effect_region_count']==2
    assert result['largest_boundary_jump_bpm']==90
    assert result['meter_change_count']==2


def test_duplicate_required_names_navigate_only_failed_stable_id_with_context():
    a=Marker(frame=24,id='a',label='Door',locked=True)
    b=Marker(frame=48,id='b',label='Door',locked=True)
    p=Project(source_start=86400,markers=[a,b])
    p.constraints.desired_meter=(4,4)
    p.manual_overrides=[ManualOverride(id='rule',name='Underlay',bpm=F(90))]
    c=clock([(0,120)],valid=False,warnings=['Door: lock misses by 2 frames.'])
    c.errors=[HitError('a','Door',F(2),F(0),True,'medium','beat'),
              HitError('b','Door',F(4),F(-1,12),True,'medium','beat')]
    hits=[t for t in helpers().conflict_targets(p,c) if t['kind']=='hit']
    assert len(hits)==1 and hits[0]['id']=='b'
    assert p.timecode(b.frame) in hits[0]['label']
    detail=hits[0]['detail']
    for text in ('beat','-2','1/2','desired','allowed','mixed','60','180','Underlay','90'):
        assert text in detail


def test_duplicate_manual_names_offer_separate_disambiguated_choices():
    p=Project(manual_overrides=[ManualOverride(id='first',name='Same',bpm=F(90)),
                               ManualOverride(id='second',name='Same',bpm=F(120))])
    c=clock([(0,120)],valid=False,issues=[
        'No solution with these locks: Same and Same require incompatible tempo values in overlapping sections.'])
    targets=helpers().conflict_targets(p,c)
    assert {(t['kind'],t['id']) for t in targets}=={('manual','first'),('manual','second')}
    assert len({t['label'] for t in targets})==2
    assert all('Related choice' in t['detail'] for t in targets)
    assert all(p.timecode(0) in t['label'] and p.timecode(p.frame_count) in t['label'] for t in targets)


def test_effect_failures_with_no_required_hits_offer_all_same_kind_choices():
    a,b,d=Marker(frame=0,id='a'),Marker(frame=24,id='b'),Marker(frame=48,id='d')
    p=Project(markers=[a,b,d],tempo_effects=[
        TempoEffect(id='one',start_id='a',end_id='b'),
        TempoEffect(id='two',start_id='b',end_id='d')])
    c=clock([(0,120)],valid=False,issues=['Ritardando effect has the wrong tempo direction.'])
    before=copy.deepcopy((p,c))
    targets=helpers().conflict_targets(p,c)
    assert {(t['kind'],t['id']) for t in targets}=={('effect','one'),('effect','two')}
    assert all('Related choice' in t['detail'] and 'incoming' in t['detail'] for t in targets)
    assert (p,c)==before


def test_unexplained_invalid_is_bounded_failure_not_infeasibility_proof():
    p=Project(manual_overrides=[ManualOverride(id='rule')])
    c=clock([(0,120)],valid=False)
    targets=helpers().conflict_targets(p,c)
    assert len(targets)==1 and targets[0]['id']=='rule'
    assert 'bounded search' in targets[0]['detail']
    assert 'proven contradiction' not in targets[0]['detail']


def test_summary_and_navigation_do_not_evaluate_mutate_or_relax_inputs():
    p=Project(markers=[Marker(id='m',locked=True)])
    c=clock([(0,120)],valid=False)
    before=copy.deepcopy((p,c))
    helpers().proposal_summary(p,c)
    helpers().conflict_targets(p,c)
    assert (p,c)==before


def test_hit_name_matching_rule_or_effect_kind_does_not_implicate_that_editor():
    marker=Marker(id='hit',label='Ritardando',locked=True)
    end=Marker(id='end',frame=24)
    p=Project(markers=[marker,end],
              manual_overrides=[ManualOverride(id='rule',name='Ritardando')],
              tempo_effects=[TempoEffect(id='effect',start_id='hit',end_id='end')])
    c=clock([(0,120)],valid=False,
            warnings=['Ritardando: lock misses by 2 frames (limit 0.5). No valid solution found in this search.'])
    c.errors=[HitError('hit','Ritardando',F(0),F(1,12),True,'medium','beat')]
    assert [(t['kind'],t['id']) for t in helpers().conflict_targets(p,c)]==[('hit','hit')]


def test_unique_named_rule_retains_its_exact_id_and_other_rule_is_context_only():
    p=Project(manual_overrides=[ManualOverride(id='one',name='Pulse',bpm=F(90)),
                               ManualOverride(id='two',name='Pulses',bpm=F(100))])
    c=clock([(0,120)],valid=False,
            warnings=['Pulse: manual tempo lock requires exactly 90 BPM throughout the section.'])
    targets=helpers().conflict_targets(p,c)
    assert [(t['kind'],t['id']) for t in targets]==[('manual','one')]
    assert 'Pulses [two]' in targets[0]['detail']
