from fractions import Fraction as F
import pytest
from filmcue.timing import Rate
from filmcue.model import Project, Marker, Constraints
from filmcue.solver import solve, Cancelled

@pytest.mark.parametrize('n,d,frames,seconds', [(24000,1001,24000,1001),(30000,1001,30000,1001),(60000,1001,60000,1001),(24,1,172800,7200)])
def test_exact_elapsed_time(n,d,frames,seconds):
    assert Rate(n,d).seconds(frames) == seconds

@pytest.mark.parametrize('n,f,tc', [(30000,1799,'00:00:59;29'),(30000,1800,'00:01:00;02'),(30000,17982,'00:10:00;00'),(30000,107892,'01:00:00;00'),(60000,3600,'00:01:00;04'),(60000,215784,'01:00:00;00')])
def test_drop_frame_known_labels(n,f,tc):
    r=Rate(n,1001,True)
    assert r.timecode(f)==tc
    assert r.parse(tc)==f

def test_skipped_labels_and_invalid_rates_rejected():
    with pytest.raises(ValueError): Rate(30000,1001,True).parse('00:01:00;00')
    with pytest.raises(ValueError): Rate(24000,1001,True)
    with pytest.raises(ValueError): Rate(24).parse('00:00:00:24')
    with pytest.raises(ValueError): Rate(24).parse('01:60:00:00')

def test_24_hour_count_preserved_not_wrapped():
    r=Rate(30000,1001,True)
    assert r.timecode(2589408)=='24:00:00;00'
    assert r.parse('24:00:00;00')==2589408

def demo_project():
    return Project(rate=Rate(24), frame_count=1440, cue_start=48,
        markers=[Marker(frame=f,label=f'Hit {i}',priority=p,target=t,locked=(i==0)) for i,(f,p,t) in enumerate([(48,'critical','downbeat'),(127,'high','beat'),(251,'medium','beat'),(389,'critical','downbeat'),(578,'low','subdivision'),(793,'high','beat'),(1103,'medium','beat')])])

def test_three_distinct_maps_and_exact_cue_offset():
    p=demo_project(); maps=solve(p)
    assert [c.name for c in maps]==['Sync-first','Musical-first','Balanced']
    assert len({tuple((s.beat,s.bpm) for s in c.segments) for c in maps})==3
    assert all(c.time_at(F(0))==0 and c.errors[0].seconds==0 for c in maps)
    assert all(p.constraints.min_bpm <= s.bpm <= p.constraints.max_bpm for c in maps for s in c.segments)
    assert sum(abs(e.seconds) for e in maps[0].errors) < sum(abs(e.seconds) for e in maps[1].errors)

def test_known_impossible_lock_visible():
    p=Project(rate=Rate(24),frame_count=240,markers=[Marker(frame=1,label='Too early',locked=True,target='beat')],constraints=Constraints(min_bpm=60,max_bpm=120,tolerance_frames=F(1,10)))
    maps=solve(p)
    assert all(not c.valid for c in maps)
    assert all(any('Too early' in w for w in c.warnings) for c in maps)

def test_lock_tolerance_exact_and_tempo_jumps():
    p=demo_project(); p.constraints.max_jump=F(10)
    for c in solve(p):
        assert all(abs(a.bpm-b.bpm)<=10 for a,b in zip(c.segments,c.segments[1:]))
        assert all(abs(e.seconds)*p.rate.fps <= p.constraints.tolerance_frames for e in c.errors if e.locked) or not c.valid

def test_cancel_does_not_return_partial_candidates():
    with pytest.raises(Cancelled): solve(demo_project(),cancel=lambda:True)

def test_input_validation():
    p=demo_project();p.constraints.min_bpm=200;p.constraints.max_bpm=60
    with pytest.raises(ValueError): solve(p)
    p=demo_project();p.markers[0].frame=-1
    with pytest.raises(ValueError): solve(p)
