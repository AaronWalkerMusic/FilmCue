import copy
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from fractions import Fraction as F
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt, QPoint
from filmcue.app import MainWindow
from filmcue.model import Marker
from filmcue.solver import Candidate, Segment, MeterChange, evaluate
from filmcue.storage import project_data, set_selected_map, from_data

@pytest.fixture
def window():
    app = QApplication.instance() or QApplication([])
    w = MainWindow()
    yield w
    if getattr(w, 'workbench', None): w.workbench.close()
    w.dirty=w.editor_dirty=w.settings_dirty=w.manual_dirty=w.effects_dirty=False
    w.close()

def maps(w):
    w.project.frame_count=240
    a=Candidate('Steady', (4,4), [Segment(F(0), F(0), F(120))])
    b=Candidate('Lift', (3,4), [Segment(F(0), F(0), F(90)), Segment(F(3), F(2), F(150))])
    for c in (a,b): evaluate(c,w.project)
    w.candidates=[a,b];w.select_candidate(0)
    return a,b


def test_lanes_reuse_static_curve_but_refresh_after_map_or_hit_change(window,monkeypatch):
    from filmcue.workbench import MapLanes
    w=window;a,b=maps(w);lane=MapLanes(w);lane.resize(1100,400);lane.a=a;lane.b=b
    calls=[];original=lane.draw_static
    monkeypatch.setattr(lane,'draw_static',lambda painter:(calls.append(1),original(painter)))
    lane.grab();w.current_frame=40;lane.grab()
    assert len(calls)==1
    lane.a=b;lane.grab();assert len(calls)==2
    w.project.markers.append(Marker(frame=50,label='New picture hit'));lane.grab()
    assert len(calls)==3

def test_audition_uses_one_map_without_changing_committed_export_state(window,monkeypatch):
    w=window;a,b=maps(w);before=copy.deepcopy(project_data(w.project));undo=len(w.undo_stack)
    w.media=object();played=[];monkeypatch.setattr(w,'play_from_frame',lambda frame:played.append(frame))
    assert w.start_audition(1,24,96)
    assert w.playback_candidate() is b
    assert w.video._visual_candidate is b and w.timeline.candidate is b
    assert w.candidate_index==0 and project_data(w.project)==before and len(w.undo_stack)==undo
    assert played==[24]
    w.cancel_audition()
    assert w.playback_candidate() is a and w.video._visual_candidate is not b
    assert project_data(w.project)==before
    w.media=None

def test_loop_restarts_at_identical_frame_and_seek_cancels_queued_restart(window,monkeypatch):
    w=window;maps(w);w.media=object();played=[]
    monkeypatch.setattr(w,'play_from_frame',lambda frame:played.append(frame))
    assert w.start_audition(1,30,90)
    assert not w.audition_boundary(89)
    assert w.audition_boundary(90)
    QTest.qWait(1)
    assert played==[30,30]
    assert w.audition_boundary(91)
    w.seek_frame(40);QTest.qWait(1)
    assert played==[30,30] and w.playback_candidate() is w.candidates[0]
    w.media=None

@pytest.mark.parametrize('action', ['stop','constraint','close','switch','pause'])
def test_all_cancellation_paths_prevent_stale_loop_restart(window,monkeypatch,action):
    from PySide6.QtMultimedia import QMediaPlayer
    w=window;maps(w);w.media=object();played=[]
    monkeypatch.setattr(w,'play_from_frame',lambda frame:played.append(frame))
    w.open_workbench();assert w.start_audition(1,20,80)
    assert w.audition_boundary(80)
    if action=='stop':w.stop_transport()
    elif action=='constraint':w.bpm_controls['min_bpm'].setValue(65)
    elif action=='close':w.workbench.close()
    elif action=='switch':w.reset_project(copy.deepcopy(w.project))
    else:w.playback_changed(QMediaPlayer.PlaybackState.PausedState)
    QTest.qWait(1)
    assert played==[20] and w._audition is None
    w.media=None

def test_hit_allowance_editor_preserves_exact_fractions_and_undo(window,tmp_path):
    w=window;w.add_marker();mid=w.selected_id
    w.hit_window_mode.setCurrentText('Custom');w.hit_early.setText('1/3');w.hit_late.setText('5/2')
    assert w.apply_marker()
    m=w.selected_marker();assert (m.timing_early_frames,m.timing_late_frames)==(F(1,3),F(5,2))
    assert w.save_to(tmp_path/'allowance.filmcue')
    p=from_data(project_data(w.project));assert p.markers[0].timing_early_frames==F(1,3)
    w.hit_window_mode.setCurrentText('Exact');assert w.apply_marker()
    assert w.selected_marker().timing_late_frames==0
    w.undo();assert w.selected_marker().timing_early_frames==F(1,3)
    w.redo();assert w.selected_marker().timing_early_frames==0
    w.hit_window_mode.setCurrentText('Scene default');assert w.apply_marker()
    assert w.selected_marker().timing_early_frames is None

@pytest.mark.parametrize('early,late',[('-1','0'),('0','121'),('nan','1'),('1/0','1'),('','1')])
def test_invalid_custom_allowance_preserves_original(window,early,late):
    w=window;w.add_marker();before=copy.deepcopy(project_data(w.project))
    w.hit_window_mode.setCurrentText('Custom');w.hit_early.setText(early);w.hit_late.setText(late)
    assert not w.apply_marker() and project_data(w.project)==before

def test_workbench_compares_maps_and_routes_clicks_without_changing_map(window):
    w=window;a,b=maps(w);w.open_workbench();d=w.workbench
    assert d.width()>=1100 and d.minimumWidth()>=950
    d.b_choice.setCurrentIndex(d.b_choice.findData(1));d.refresh_comparison()
    assert 'different' in d.comparison.text().lower()
    assert d.change_table.rowCount()>0 and d.hit_table.columnCount()==5
    before=copy.deepcopy(project_data(w.project));canvas=d.canvas
    QTest.mouseClick(canvas,Qt.MouseButton.LeftButton,pos=QPoint(round(canvas.x_at(48)),80))
    assert w.tabs.currentWidget()==w.manual_tab and not w.manual_dirty
    assert project_data(w.project)==before
    w.manual_dirty=False
    d.a_choice.setCurrentIndex(d.a_choice.findData(0));d.b_choice.setCurrentIndex(d.b_choice.findData(0));d.refresh_comparison()
    assert 'same' in d.comparison.text().lower()
    b.valid=False;d.refresh_maps()
    assert d.b_choice.findData(1)==-1

def test_guide_click_uses_valid_audition_even_when_committed_choice_is_blocked(window,monkeypatch):
    from PySide6.QtMultimedia import QMediaPlayer
    w=window;a,b=maps(w);a.valid=False
    w.media=object();monkeypatch.setattr(w,'play_from_frame',lambda frame:None)
    assert w.start_audition(1,24,96)
    starts=[]
    monkeypatch.setattr(w.player,'playbackState',lambda:QMediaPlayer.PlaybackState.PlayingState)
    monkeypatch.setattr(w.click_audio,'start',lambda candidate,settings,start,duration:starts.append((candidate,start,duration)))
    w.click_check.setChecked(True);w.restart_click_audio(24)
    assert starts and starts[-1][0] is b
    assert starts[-1][1]==F(1) and starts[-1][2]==F(3)
    w.cancel_audition();w.media=None

def test_end_of_media_loops_but_invalid_media_cancels(window,monkeypatch):
    from PySide6.QtMultimedia import QMediaPlayer
    w=window;maps(w);w.media=object();played=[]
    monkeypatch.setattr(w,'play_from_frame',lambda frame:played.append(frame))
    w.start_audition(1,24,239)
    w.media_status_changed(QMediaPlayer.MediaStatus.EndOfMedia);QTest.qWait(1)
    assert played==[24,24]
    w.audition_boundary(239);w.media_status_changed(QMediaPlayer.MediaStatus.InvalidMedia);QTest.qWait(1)
    assert played==[24,24] and w._audition is None
    w.media=None

def test_escape_and_pending_constraint_edit_cancel_audition(window,monkeypatch):
    w=window;maps(w);w.media=object();monkeypatch.setattr(w,'play_from_frame',lambda frame:None)
    w.open_workbench();w.start_audition(1,24,96)
    QTest.keyClick(w.workbench,Qt.Key.Key_Escape)
    assert w._audition is None
    w.start_audition(1,24,96);w.settings_changed();w.resume_pending_play()
    assert w._audition is None and w.pending_play_frame is None
    w.media=None

def test_ab_restart_supersedes_previously_queued_map_and_explicit_use_commits(window,monkeypatch):
    w=window;a,b=maps(w);w.media=object();played=[]
    monkeypatch.setattr(w,'play_from_frame',lambda frame:played.append((w.playback_candidate(),frame)))
    w.open_workbench();w.start_audition(0,30,90);w.audition_boundary(90)
    w.start_audition(1,30,90);QTest.qWait(1)
    assert played==[(a,30),(b,30)]
    d=w.workbench;d.b_choice.setCurrentIndex(d.b_choice.findData(1));d.use_map(d.b_choice)
    assert w._audition is None and w.candidate_index==1
    assert w.project.selected_map['candidate']['name']=='Lift'
    w.media=None

def test_export_during_audition_writes_committed_map_only(window,tmp_path,monkeypatch):
    import json,time
    from PySide6.QtWidgets import QFileDialog
    w=window;a,b=maps(w);w.media=object();monkeypatch.setattr(w,'play_from_frame',lambda frame:None)
    w.start_audition(1,24,96)
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *args:str(tmp_path))
    w.export_midi('standard')
    deadline=time.monotonic()+5
    while w.job is not None and time.monotonic()<deadline:QTest.qWait(10);time.sleep(.005)
    assert w.job is None and not w._job_error
    import mido
    midi=mido.MidiFile(next(tmp_path.rglob('*.mid')))
    assert [m.tempo for t in midi.tracks for m in t if m.type=='set_tempo']==[500000]
    assert w.project.selected_map['candidate']['name']=='Steady' and w.candidate_index==0
    w.media=None

def test_b_meter_lane_opens_b_exact_section_without_selecting_it(window):
    w=window;a,b=maps(w);w.open_workbench();d=w.workbench
    d.b_choice.setCurrentIndex(d.b_choice.findData(1));d.refresh_comparison()
    before=copy.deepcopy(project_data(w.project))
    QTest.mouseClick(d.canvas,Qt.MouseButton.LeftButton,pos=QPoint(round(d.canvas.x_at(24)),270))
    assert w.manual_bpm.text()=='90' and w.manual_meter.currentText()=='3/4'
    assert w.manual_start.value().kind=='bar' and w.manual_start.value().bar==1
    assert w.candidate_index==0 and project_data(w.project)==before
    w.manual_dirty=False

def test_allowance_error_highlights_are_signed_and_picture_anchors_stay_fixed(window):
    from PySide6.QtGui import QColor
    w=window;m=Marker(frame=1,label='Late only',timing_early_frames=F(0),timing_late_frames=F(3))
    w.project.markers=[m];a,b=maps(w);w.open_workbench();d=w.workbench
    d.b_choice.setCurrentIndex(d.b_choice.findData(1));d.refresh_comparison()
    error=next(e for e in a.errors if e.marker_id==m.id)
    assert error.seconds<0 and w.project.markers[0].frame==1
    # Signed -1 frame is forbidden by the zero early allowance; advisory still highlights.
    assert d.hit_table.item(0,2).foreground().color()==QColor('#ffb56b')
    w.select_id(m.id);w.hit_window_mode.setCurrentText('Custom');w.hit_early.setText('12');w.hit_late.setText('0');w.apply_marker()
    assert w.project.markers[0].frame==1 and not w.candidates

def test_loop_seek_restarts_click_when_player_remains_in_playing_state(window,monkeypatch):
    from PySide6.QtMultimedia import QMediaPlayer
    w=window;maps(w);w.media=object();starts=[]
    monkeypatch.setattr(w.player,'mediaStatus',lambda:QMediaPlayer.MediaStatus.BufferedMedia)
    monkeypatch.setattr(w.player,'playbackState',lambda:QMediaPlayer.PlaybackState.PlayingState)
    monkeypatch.setattr(w.player,'setPosition',lambda ms:None)
    monkeypatch.setattr(w.player,'play',lambda:None)
    monkeypatch.setattr(w,'restart_click_audio',lambda frame=None:starts.append(frame))
    w.play_from_frame(30)
    assert starts==[30] and w._click_start_frame is None
    w.media=None
