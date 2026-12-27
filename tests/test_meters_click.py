from fractions import Fraction as F
import pytest
from filmcue.model import Project,Constraints
from filmcue.solver import Candidate,Segment,evaluate
from filmcue.exports import export_bundle,read_midi
from filmcue.storage import save_project,load_project,project_data,from_data

@pytest.mark.parametrize('meter',[(5,4),(5,8),(7,8),(13,16),(17,32),(255,128)])
def test_odd_and_high_meter_survives_project_and_actual_midi(tmp_path,meter):
    p=Project(constraints=Constraints(meters=[meter]))
    p.validate();save_project(p,tmp_path/'meter.filmcue');assert load_project(tmp_path/'meter.filmcue').constraints.meters==[meter]
    c=evaluate(Candidate('Test',meter,[Segment(F(0),F(0),F(120))]),p)
    export_bundle(p,c,tmp_path/'midi')
    assert read_midi(tmp_path/'midi'/'tempo_map.mid')['meters']==[[F(0),*meter]]

def test_meter_parser_bounds_dedup_and_no_silent_bad_input():
    from filmcue.model import parse_meters
    assert parse_meters('5/4, 7/8 13/16; 7/8')==[(5,4),(7,8),(13,16)]
    for text in ('','7/3','0/4','256/8','6.5/4','7/8 rubbish'):
        with pytest.raises(ValueError):parse_meters(text)

def test_click_odd_meter_grouping_subdivision_and_tempo_change():
    from filmcue.clicks import click_at,ClickTracker
    from filmcue.model import ClickSettings
    settings=ClickSettings(subdivisions=2,groups='2+2+3')
    c=Candidate('Test',(7,8),[Segment(F(0),F(0),F(120)),Segment(F(7,2),F(7,4),F(60))])
    assert [click_at(c,settings,F(t,8))[1] for t in range(14)]==['downbeat','subdivision','beat','subdivision','group','subdivision','beat','subdivision','group','subdivision','beat','subdivision','beat','subdivision']
    assert click_at(c,settings,F(7,4))==(14,'downbeat')
    assert click_at(c,settings,F(2))==(15,'subdivision')
    tracker=ClickTracker()
    assert tracker.advance(c,settings,F(0),False,True) is None
    assert tracker.advance(c,settings,F(0),True,False) is None
    assert tracker.advance(c,settings,F(0),True,True)=='downbeat'
    assert tracker.advance(c,settings,F(1,100),True,True) is None
    assert tracker.advance(c,settings,F(1,8),True,True)=='subdivision'
    assert tracker.advance(c,settings,F(0),True,True)=='downbeat' # backwards seek resets identity
    settings.accent_downbeat=False
    assert click_at(c,settings,F(0))[1]=='beat'

def test_click_settings_roundtrip_and_old_schema_defaults(tmp_path):
    from filmcue.model import ClickSettings
    p=Project(click_settings=ClickSettings(subdivisions=3,groups='3+2',volume=42,accent_downbeat=False))
    save_project(p,tmp_path/'click.filmcue');assert load_project(tmp_path/'click.filmcue')==p
    old=project_data(Project());old['schema']=2;old.pop('click_settings')
    assert from_data(old).click_settings==ClickSettings()
    for bad in (ClickSettings(subdivisions=0),ClickSettings(groups='3+oops'),ClickSettings(volume=101)):
        with pytest.raises(ValueError):Project(click_settings=bad).validate()


@pytest.mark.parametrize('meter',[(5,4),(5,8),(7,8),(13,16),(255,128)])
def test_solver_uses_requested_odd_meter(meter):
    from filmcue.solver import solve
    from filmcue.model import Marker
    p=Project(markers=[Marker(frame=48),Marker(frame=144)],constraints=Constraints(meters=[meter]))
    candidates=solve(p)
    assert len(candidates)==3 and all(c.meter==meter and c.valid for c in candidates)


def test_generated_click_assets_are_distinct_short_pcm():
    from pathlib import Path
    import wave,struct
    root=Path(__file__).resolve().parents[1]/'demo';samples=[]
    for kind in ('downbeat','group','beat','subdivision'):
        with wave.open(str(root/f'click_{kind}.wav'),'rb') as audio:
            assert audio.getnchannels()==1 and audio.getsampwidth()==2 and audio.getframerate()==48000
            assert 0<audio.getnframes()<=2400
            pcm=audio.readframes(audio.getnframes());values=struct.unpack('<'+'h'*(len(pcm)//2),pcm)
            assert max(values)>1000 and max(map(abs,values))<32767 and abs(values[-1])<50
            samples.append(pcm)
    assert len(set(samples))==4
