"""Independent frame/pixel checks for score-linked visual pulses."""
from fractions import Fraction as F
from pathlib import Path
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import pytest
from PySide6.QtGui import QImage, QColor
from filmcue.model import Project, Marker, ClickSettings
from filmcue.solver import Candidate, Segment, MeterChange
from filmcue.overlays import cue_events, render_image, cue_manifest, render_cue_video


def pulse_marker(frame, mode='meter', bars=1, pattern='1', subdivisions=2, **kw):
    marker=Marker(frame=frame,punch=True,cue_color='#ff0000',**kw)
    marker.punch_mode=mode;marker.punch_bars=bars
    marker.punch_pattern=pattern;marker.punch_subdivisions=subdivisions
    return marker


def test_four_four_pulses_precede_hit_on_real_quarter_beats():
    marker=pulse_marker(96)
    project=Project(frame_count=120,markers=[marker])
    candidate=Candidate('Test',(4,4),[Segment(F(0),F(0),F(120))])
    # At 24 fps and 120 quarter BPM the preceding bar starts at frame 48.
    frames=[f for f in range(120) if cue_events(project,f,candidate)]
    assert frames==[48,60,72,84,96]


def test_six_eight_uses_two_dotted_quarter_pulses():
    marker=pulse_marker(72)
    project=Project(frame_count=100,markers=[marker])
    candidate=Candidate('Test',(6,8),[Segment(F(0),F(0),F(120))])
    # Eighth positions 1 and 4 in the preceding 6/8 bar, plus the hit.
    assert [f for f in range(100) if cue_events(project,f,candidate)]==[36,54,72]


def test_hit_only_remains_usable_without_any_tempo_map():
    marker=pulse_marker(48,mode='hit',punch_frames=2)
    project=Project(frame_count=60,markers=[marker])
    assert [f for f in range(60) if cue_events(project,f)]==[48,49]


def test_audio_click_resets_bar_phase_when_denominator_changes():
    from filmcue.clicks import click_at, ClickTracker
    candidate=Candidate('Mixed',(4,4),[Segment(F(0),F(0),F(120))],
        meters=[MeterChange(F(0),(4,4)),MeterChange(F(4),(6,8))])
    settings=ClickSettings(subdivisions=2,groups='3+3')
    # The first 4/4 bar contains 8 subpulses; the 6/8 bar contains 12.
    assert [click_at(candidate,settings,t) for t in [F(2),F(17,8),F(9,4),F(11,4),F(7,2)]]==[
        (8,'downbeat'),(9,'subdivision'),(10,'beat'),(14,'group'),(20,'downbeat')]
    tracker=ClickTracker()
    assert tracker.advance(candidate,settings,F(2),False,True) is None
    assert tracker.advance(candidate,settings,F(2),True,False) is None
    candidate.valid=False
    assert tracker.advance(candidate,settings,F(2),True,True) is None


def test_custom_fractional_pulses_share_tempo_change_with_rendered_pixels():
    marker=pulse_marker(144,mode='custom',pattern='1, 5/2, 4',bars=2)
    project=Project(frame_count=160,markers=[marker])
    candidate=Candidate('Ritardando',(4,4),[
        Segment(F(0),F(0),F(120)),Segment(F(4),F(2),F(60))])
    image=QImage(80,60,QImage.Format.Format_RGB888);image.fill(QColor('#000000'))
    frames=[]
    for f in range(160):
        painted=render_image(image,project,f,candidate)
        if painted.pixelColor(40,30).red()>220:frames.append(f)
    assert frames==[0,18,36,48,84,120,144]


def test_mixed_meter_count_in_crosses_real_bars_and_tempo_change():
    from filmcue.visual_timing import punch_schedule,earliest_cue_frame
    marker=pulse_marker(120,bars=2)
    project=Project(frame_count=150,markers=[marker])
    candidate=Candidate('Mixed',(4,4),[Segment(F(0),F(0),F(120)),Segment(F(4),F(2),F(60))],
        meters=[MeterChange(F(0),(4,4)),MeterChange(F(4),(6,8))])
    assert punch_schedule(project,marker,candidate)==(0,12,24,36,48,84,120)
    assert earliest_cue_frame(project,marker,candidate)==0


def test_fractional_fps_rounding_duplicates_and_cue_start_clip():
    from filmcue.visual_timing import punch_schedule,punch_timing
    from filmcue.timing import Rate
    marker=pulse_marker(12,mode='custom',bars=8,pattern='1, 9/8, 5/4')
    project=Project(rate=Rate(30000,1001),cue_start=10,frame_count=20,markers=[marker])
    candidate=Candidate('Fast',(4,128),[Segment(F(0),F(0),F(240))])
    timing=punch_timing(project,marker,candidate)
    assert punch_schedule(project,marker,candidate)==(10,11,12)
    assert timing.merged_pulses>0
    assert any('cue start' in warning for warning in timing.warnings)


def test_manifest_discloses_quantization_and_shorter_meter_custom_positions():
    marker=pulse_marker(84,mode='custom',bars=2,pattern='1, 4')
    project=Project(frame_count=100,markers=[marker])
    candidate=Candidate('Mixed',(4,4),[Segment(F(0),F(0),F(120))],
        meters=[MeterChange(F(0),(4,4)),MeterChange(F(4),(3,4))])
    report=cue_manifest(project,candidate)
    row=report['markers'][0]
    assert row['punch_start_frames']==[0,36,48,84]
    assert row['punch_mode']=='custom'
    assert 'rounding' in report['pulse_timing'].lower()
    assert any('3/4' in warning and 'skipped' in warning for warning in report['warnings'])


def test_missing_and_stale_maps_refuse_preview_and_render_before_media(tmp_path):
    from filmcue.visual_timing import earliest_cue_frame
    from filmcue.storage import set_selected_map
    marker=pulse_marker(96)
    project=Project(frame_count=120,markers=[marker])
    for stale in (False,True):
        if stale:
            set_selected_map(project,Candidate('Test',(4,4),[Segment(F(0),F(0),F(120))]))
            project.cue_start=12
        with pytest.raises(ValueError,match='valid tempo map'):earliest_cue_frame(project,marker)
        with pytest.raises(ValueError,match='valid tempo map'):render_cue_video(project,tmp_path/f'render-{stale}')
        assert not (tmp_path/f'render-{stale}').exists()
        report=cue_manifest(project)
        assert report['markers'][0]['punch_start_frames']==[]
        assert any('valid tempo map' in warning for warning in report['warnings'])


def test_video_view_updates_selected_map_and_shows_unavailable_timing():
    from PySide6.QtWidgets import QApplication
    from filmcue.widgets import VideoView
    from filmcue.storage import set_selected_map
    app=QApplication.instance() or QApplication([])
    marker=pulse_marker(96)
    project=Project(frame_count=120,markers=[marker])
    image=QImage(400,240,QImage.Format.Format_RGB888);image.fill(QColor('#000000'))
    view=VideoView();view.resize(400,240);view.project=project;view.set_image(image,48)
    try:
        assert 'tempo map' in view.visual_warning
        assert view.grab().toImage().pixelColor(200,120).red()<20
        set_selected_map(project,Candidate('First',(4,4),[Segment(F(0),F(0),F(120))]))
        view.project=project
        assert not view.visual_warning
        assert view.grab().toImage().pixelColor(200,120).red()>220
        set_selected_map(project,Candidate('Second',(4,4),[Segment(F(0),F(0),F(90))]))
        view.project=project
        assert view.grab().toImage().pixelColor(200,120).red()<20
        marker.frame=84;view.project=project
        assert 'tempo map' in view.visual_warning
        assert view.grab().toImage().pixelColor(200,120).red()<20
    finally:view.close()


def test_saved_selected_map_drives_actual_movie_frames_and_preview(tmp_path):
    from filmcue.storage import set_selected_map,save_project,load_project
    from filmcue.media import inspect_media,FrameReader,frame_image
    root=Path(__file__).resolve().parents[1]
    path=root/'demo'/'arrival_24.mp4';info=inspect_media(path)
    project=Project(media_path=str(path),media_fingerprint=info.fingerprint,rate=info.rate,
        frame_count=len(info.pts),markers=[pulse_marker(72,punch_size=30)])
    set_selected_map(project,Candidate('Compound',(6,8),[Segment(F(0),F(0),F(120))]))
    save_project(project,tmp_path/'saved.filmcue');project=load_project(tmp_path/'saved.filmcue')
    assert [f for f in range(80) if cue_events(project,f)]==[36,54,72]
    report=render_cue_video(project,tmp_path/'render')
    assert report['audio_verified']
    assert report['cues']['markers'][0]['punch_start_frames']==[36,54,72]
    reader=FrameReader(inspect_media(tmp_path/'render'/'cue_video.mov'))
    try:
        for frame in (35,36,37,53,54,55,71,72,73):
            color=frame_image(reader.read(frame)).pixelColor(320,180)
            assert (color.red()>220 and color.green()<45)==(frame in (36,54,72))
    finally:reader.close()


@pytest.mark.parametrize('mode,subdivisions,want',[
    ('beats',2,(36,42,48,54,60,66,72)),
    ('subdivision',2,(36,39,42,45,48,51,54,57,60,63,66,69,72)),
    ('subdivision',3,(36,38,40,42,44,46,48,50,52,54,56,58,60,62,64,66,68,70,72)),
])
def test_denominator_and_subdivision_modes_keep_eighth_note_units(mode,subdivisions,want):
    from filmcue.visual_timing import punch_schedule
    marker=pulse_marker(72,mode=mode,subdivisions=subdivisions)
    project=Project(frame_count=100,markers=[marker])
    candidate=Candidate('Compound',(6,8),[Segment(F(0),F(0),F(120))])
    assert punch_schedule(project,marker,candidate)==want


def test_offbeat_hit_keeps_partial_bar_phase_and_half_up_frame_rounding():
    from filmcue.visual_timing import punch_timing
    marker=pulse_marker(70,mode='custom',pattern='1, 25/24, 2, 5/2',punch_frames=2)
    project=Project(frame_count=100,markers=[marker])
    candidate=Candidate('Offbeat',(4,4),[Segment(F(0),F(0),F(120))])
    timing=punch_timing(project,marker,candidate)
    # 25/24 means 1/24 of a denominator beat after the downbeat:
    # 48 + 0.5 frames rounds upward to 49, not banker's rounding to 48.
    assert timing.frames==(48,49,60,66,70)
    assert any('partial bar' in warning for warning in timing.warnings)
    assert [f for f in range(100) if cue_events(project,f,candidate)]==[48,49,50,60,61,66,67,70,71]


def test_compound_meter_pulses_use_dotted_unit_in_six_four_too():
    from filmcue.visual_timing import punch_schedule
    marker=pulse_marker(144)
    project=Project(frame_count=160,markers=[marker])
    candidate=Candidate('Compound',(6,4),[Segment(F(0),F(0),F(120))])
    assert punch_schedule(project,marker,candidate)==(72,108,144)


def test_tempo_plot_keeps_fermata_outside_search_range_visible():
    from PySide6.QtWidgets import QApplication
    from filmcue.widgets import TempoPlot
    from filmcue.model import Constraints,TempoEffect
    from filmcue.solver import solve
    app=QApplication.instance() or QApplication([])
    a=Marker(frame=48,target='free');b=Marker(frame=96,target='free')
    project=Project(frame_count=241,markers=[a,b],constraints=Constraints(
        min_bpm=F(120),max_bpm=F(120),initial_bpm=F(120),meters=[(4,4)]),
        tempo_effects=[TempoEffect(kind='fermata',start_id=a.id,end_id=b.id,hold_beats=F(1))])
    candidate=solve(project)[0]
    assert next(segment.bpm for segment in candidate.segments if segment.seconds==2)==30
    plot=TempoPlot();plot.resize(400,200);plot.project=project;plot.candidate=candidate
    try:
        pixels=plot.grab().toImage()
        green=lambda x,y:pixels.pixelColor(x,y).green()>150 and pixels.pixelColor(x,y).red()<140
        # Ten seconds spans x38..390. At three seconds the visible 30 BPM
        # plateau must lie near the bottom; the resumed 120 BPM lies near top.
        assert any(green(x,y) for x in range(142,147) for y in range(172,180))
        assert any(green(x,y) for x in range(247,252) for y in range(17,26))
    finally:plot.close()
