from pathlib import Path
from fractions import Fraction as F
import pytest
from filmcue.media import inspect_media, FrameReader
from filmcue.solver import Cancelled

FIXTURES=Path(__file__).resolve().parents[1]/'demo'

@pytest.mark.parametrize('name,rate,count',[('arrival_24.mp4',F(24),1440),('fractional_2997.mov',F(30000,1001),90),('fractional_23976.mp4',F(24000,1001),72)])
def test_index_and_exact_random_backward_last_frame(name,rate,count):
    meta=inspect_media(FIXTURES/name)
    assert meta.rate.fps==rate and len(meta.pts)==count
    reader=FrameReader(meta)
    for index in [0,count-1,17,1,count//2]:
        frame=reader.read(index)
        assert frame.pts==meta.pts[index]
        assert F(frame.pts-meta.pts[0])*meta.time_base==F(index)/rate
    reader.close()

def test_bad_file_cancel_and_variable_rate(tmp_path):
    bad=tmp_path/'bad.mp4';bad.write_bytes(b'not a movie')
    with pytest.raises(ValueError):inspect_media(bad)
    with pytest.raises(Cancelled):inspect_media(FIXTURES/'arrival_24.mp4',cancel=lambda:True)
    with pytest.raises(ValueError,match='[Vv]ariable|constant'):inspect_media(FIXTURES/'variable_rate.mp4')

def test_nonzero_container_start_keeps_relative_frames_and_source_tc():
    meta=inspect_media(FIXTURES/'offset_2997.mov')
    assert meta.start_seconds==5
    assert meta.timecode=='01:00:00;00'
    reader=FrameReader(meta)
    assert F(reader.read(30).pts-meta.pts[0])*meta.time_base==F(1001,1000)
    reader.close()
