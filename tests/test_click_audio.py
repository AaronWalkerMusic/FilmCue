from fractions import Fraction as F
from filmcue.model import ClickSettings
from filmcue.solver import Candidate,Segment,MeterChange

def test_audio_pulses_accent_beat_one_and_do_not_replay_a_late_beat():
    from filmcue.click_audio import pulse_events
    c=Candidate('test',(4,4),[Segment(F(0),F(0),F(120))])
    events=list(pulse_events(c,ClickSettings(),F(0),F(4)))
    assert [t for t,k in events]==[F(i,2) for i in range(8)]
    assert [k for t,k in events]==['downbeat','beat','beat','beat']*2
    assert list(pulse_events(c,ClickSettings(),F(1,10),F(1)))==[(F(1,2),'beat')]

def test_audio_pulses_preserve_subdivisions_and_changing_meter():
    from filmcue.click_audio import pulse_events
    c=Candidate('test',(4,4),[Segment(F(0),F(0),F(120)),Segment(F(4),F(2),F(60))],meters=[MeterChange(F(0),(4,4)),MeterChange(F(4),(7,8))])
    events=list(pulse_events(c,ClickSettings(subdivisions=2,groups='2+2+3'),F(0),F(6)))
    assert (F(2),'downbeat') in events and (F(11,2),'downbeat') in events
    assert (F(3),'group') in events and (F(9,4),'subdivision') in events
    assert len({t for t,k in events})==len(events)

def test_pcm_is_independent_of_read_chunk_sizes_and_picture_stalls():
    from filmcue.click_audio import ClickPcm
    from pathlib import Path
    c=Candidate('test',(4,4),[Segment(F(0),F(0),F(120))]);root=Path(__file__).resolve().parents[1]/'demo'
    a=ClickPcm(c,ClickSettings(),F(0),root);b=ClickPcm(c,ClickSettings(),F(0),root)
    expected=a.render(48000*4)
    # Irregular pulls stand in for scheduling jitter. Every pulse remains in PCM.
    sizes=[111,23991,400,50000,1000,70000,46498]
    assert sum(sizes)==48000*4
    assert b''.join(b.render(n) for n in sizes)==expected
    assert any(expected[:1000]) and any(expected[48000:49000])
    preroll=ClickPcm(c,ClickSettings(),F(-1),root).render(48000)
    assert not any(preroll)

def test_audio_device_preserves_sample_bytes_across_odd_reads():
    from pathlib import Path
    from filmcue.click_audio import ClickPcm,ClickDevice
    root=Path(__file__).resolve().parents[1]/'demo'
    c=Candidate('test',(4,4),[Segment(F(0),F(0),F(120))]);settings=ClickSettings()
    expected=ClickPcm(c,settings,F(0),root).render(48000)
    device=ClickDevice(ClickPcm(c,settings,F(0),root),48000)
    result=b''
    for n in (1,101,7,20303,12345,63243):result+=bytes(device.read(n))
    result+=bytes(device.readAll())
    assert result==expected
    device.close()
