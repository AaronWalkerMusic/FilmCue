"""Musical alternatives must honor automatic jumps and exact picture anchors."""
from fractions import Fraction as F
import pytest
from filmcue.model import Project,Marker,Constraints,ManualOverride,MusicPosition
from filmcue.solver import Candidate,Segment,MeterChange,solve,validate_map,evaluate


def test_automatic_exit_from_manual_interval_does_not_disable_jump_cap():
    from filmcue.constrained import State,_tempos
    p=Project(constraints=Constraints(min_bpm=80,max_bpm=120,initial_bpm=100,max_jump=1))
    state=State(F(2),F(10,3),F(110),[Segment(F(0),F(0),F(110))],[MeterChange(F(0),(4,4))],hard=True)
    choices=_tempos(state,p,'Sync-first',F(10),None,None,[])
    assert choices and all(abs(bpm-110)<=1 for bpm,hard in choices)


def test_fixed_tempo_can_combine_odd_bars_between_hits():
    # At100 BPM the first hit is after6quarter notes:5/8+7/8, neither meter alone.
    p=Project(frame_count=240,markers=[Marker(frame=90,locked=True,target='downbeat')],
        constraints=Constraints(min_bpm=100,max_bpm=100,initial_bpm=100,max_jump=0,meters=[(5,8),(7,8)],allow_mixed_meter=True,tolerance_frames=0))
    # Use25fps so the exact3.6second anchor lies on a picture frame.
    from filmcue.timing import Rate
    p.rate=Rate(25);p.markers[0].frame=90
    for c in solve(p):
        assert c.valid,c.warnings
        assert {s.bpm for s in c.segments}=={F(100)}
        assert c.time_at(F(6))==F(18,5)
        assert {m.meter for m in c.meters}=={(5,8),(7,8)}
        validate_map(c)


def test_small_steps_can_reach_a_hit_after_a_locked_opening():
    p=Project(frame_count=275,markers=[Marker(frame=235,locked=True,target='downbeat')],
        manual_overrides=[ManualOverride(bpm=F(100),end=MusicPosition(kind='frame',frame=60))],
        constraints=Constraints(min_bpm=99,max_bpm=110,initial_bpm=100,max_jump=1,meters=[(4,4)],tolerance_frames=0))
    # Opening1bar=2.4s. Then12beats in7s need gentle acceleration from100.
    from filmcue.timing import Rate
    p.rate=Rate(25)
    for c in solve(p):
        assert c.valid,c.warnings
        assert all(abs(b.bpm-a.bpm)<=1 for a,b in zip(c.segments,c.segments[1:]))
        assert len(c.segments)>2
        assert c.time_at(c.nearest_grid('downbeat',p.time(235)))==p.time(235)
        assert c.tempo_at(F(1))==100


def test_authored_jump_is_identified_without_relaxing_manual_rule():
    from filmcue.solver import tempo_jump_warnings
    p=Project(frame_count=120,constraints=Constraints(max_jump=1),manual_overrides=[
        ManualOverride(name='Explicit lift',start=MusicPosition(kind='frame',frame=48),bpm=F(110))])
    c=Candidate('Authored',(4,4),[Segment(F(0),F(0),F(100)),Segment(F(10,3),F(2),F(110))])
    notes=tempo_jump_warnings(c,p)
    assert any('Explicit lift' in note and '100' in note and '110' in note and '1 BPM' in note for note in notes)
    assert c.valid and c.segments[1].bpm==110


def test_desired_tempo_matters_for_musical_and_balanced_but_remains_soft():
    p=Project(frame_count=240,markers=[Marker(frame=12,target='beat',priority='medium')],
        constraints=Constraints(min_bpm=80,max_bpm=120,initial_bpm=100,max_jump=1,meters=[(4,4)]))
    maps=solve(p)
    assert all(c.valid for c in maps)
    # An advisory half-second beat is an exact120BPM fit. Sync may favor that;
    # Musical/Balanced should not abandon desired100 just to improve this weak hit.
    assert maps[0].tempo_at(F(0))==120
    assert all(abs(c.tempo_at(F(0))-100)<3 for c in maps[1:])
    p.constraints.initial_bpm=None
    assert all(c.tempo_at(F(0))==120 for c in solve(p))


def test_gradual_bridge_survives_save_reopen_and_verified_midi(tmp_path):
    from filmcue.timing import Rate
    from filmcue.storage import set_selected_map,save_project,load_project,selected_candidate
    from filmcue.exports import export_bundle
    p=Project(rate=Rate(25),frame_count=275,markers=[Marker(frame=235,locked=True,target='downbeat')],
        manual_overrides=[ManualOverride(bpm=F(100),end=MusicPosition(kind='frame',frame=60))],
        constraints=Constraints(min_bpm=99,max_bpm=110,initial_bpm=100,max_jump=1,
            meters=[(4,4)],tolerance_frames=F(1,2)))
    c=solve(p)[0];assert c.valid and len(c.segments)>2
    set_selected_map(p,c);path=tmp_path/'bridge.filmcue';save_project(p,path)
    restored=load_project(path);clock=selected_candidate(restored)
    assert clock.segments==c.segments and restored.markers[0].frame==235
    report=export_bundle(restored,clock,tmp_path/'package')
    assert report['max_marker_drift_ms']<=report['marker_precision_bound_ms']
