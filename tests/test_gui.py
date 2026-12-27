import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import time
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt,QPoint
from filmcue.app import MainWindow
from filmcue.storage import load_project
from filmcue.media import inspect_media
from filmcue.model import Project,Marker
from PySide6.QtWidgets import QComboBox,QPushButton

ROOT=Path(__file__).resolve().parents[1]
@pytest.fixture
def window():
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.show();QTest.qWait(30)
    yield w
    w.dirty=False;w.editor_dirty=False;w.settings_dirty=False;w.click_dirty=False;w.close();QTest.qWait(30)

def wait_for(predicate,timeout=6000):
    start=time.monotonic()
    while not predicate() and (time.monotonic()-start)*1000<timeout:
        QTest.qWait(10)
        time.sleep(.01) # Give the Python worker its GIL slice; the real Qt event loop does this.
    assert predicate()

def test_marker_edit_undo_save_and_stale_map_invalidation(window,tmp_path):
    w=window;w.seek_frame(72);w.add_marker()
    assert len(w.project.markers)==1 and w.project.markers[0].frame==72
    w.label_edit.setText('Revelation');w.notes_edit.setPlainText('Hidden motive');w.editor_dirty=True;w.apply_marker()
    assert w.project.markers[0].label=='Revelation'
    w.generate_maps();wait_for(lambda:w.job is None)
    assert len(w.candidates)==3 and w.export_button.isEnabled()
    w.move_marker(w.project.markers[0].id,96)
    assert not w.candidates and w.output_status.isVisible()
    w.undo();assert w.project.markers[0].frame==72
    path=tmp_path/'ui.filmcue';assert w.save_to(path)
    assert not w.dirty and load_project(path).markers[0].notes=='Hidden motive'

def test_async_index_exact_frame_step_and_reopen(window,tmp_path):
    w=window;w.load_from(ROOT/'demo'/'The Arrival.filmcue')
    wait_for(lambda:w.job is None and w.media is not None)
    w.seek_frame(389);wait_for(lambda:w.displayed_frame==389)
    w.step_frame(1);wait_for(lambda:w.displayed_frame==390)
    w.step_frame(-1);wait_for(lambda:w.displayed_frame==389)
    assert w.timecode_label.text()=='01:00:16:05'
    path=tmp_path/'saved.filmcue';w.save_to(path)
    assert load_project(path).cue_start==48

def test_keyboard_marker_does_not_steal_text_input(window):
    w=window;w.add_marker();w.label_edit.setFocus();w.label_edit.selectAll()
    QTest.keyClicks(w.label_edit,'Moon')
    assert len(w.project.markers)==1 and w.label_edit.text()=='Moon'
    w.video.setFocus();QTest.keyClick(w.video,Qt.Key.Key_M)
    assert len(w.project.markers)==2

def test_cancelled_job_preserves_project(window):
    w=window;w.add_marker();before=w.project.markers[0].id
    from filmcue.solver import Cancelled
    def cancellable(cancel,progress):
        while not cancel():time.sleep(.005)
        raise Cancelled()
    w.start_job('test',cancellable,lambda value:pytest.fail('Cancelled result applied'))
    w.cancel_job();wait_for(lambda:w.job is None)
    assert w.project.markers[0].id==before

def test_pending_constraints_are_saved_and_invalidate_map(window,tmp_path):
    w=window;w.generate_maps();wait_for(lambda:w.job is None)
    w.bpm_controls['min_bpm'].setValue(80)
    assert w.settings_dirty and 'pending' in w.output_status.text().lower()
    assert w.save_to(tmp_path/'constraints.filmcue')
    assert load_project(tmp_path/'constraints.filmcue').constraints.min_bpm==80
    assert not w.settings_dirty and not w.candidates

def test_nonzero_pts_playback_uses_file_relative_position(window):
    w=window;w.audio.setMuted(True)
    w.index_video(ROOT/'demo'/'offset_2997.mov',False)
    wait_for(lambda:w.job is None and w.media is not None)
    assert w.project.source_start==107892 and w.project.rate.drop
    w.toggle_play();wait_for(lambda:w.current_frame>=8)
    assert w.current_frame<40
    assert abs(float(w.project.rate.seconds(w.current_frame))*1000-w.player.position())<120
    w.seek_frame(12);wait_for(lambda:w.displayed_frame==12)

def test_timeline_drag_scrubs_continuously_without_adding_a_marker(window):
    w=window;t=w.timeline
    QTest.mousePress(t,Qt.MouseButton.LeftButton,pos=QPoint(60,90))
    initial=w.current_frame
    QTest.mouseMove(t,QPoint(300,90),delay=10)
    assert w.current_frame>initial+100
    QTest.mouseRelease(t,Qt.MouseButton.LeftButton,pos=QPoint(300,90))
    assert w.current_frame==t.frame_at(300) and not w.project.markers

def test_visual_cue_editor_move_undo_save_and_actual_preview_frame(window,tmp_path):
    w=window;w.load_from(ROOT/'demo'/'The Arrival.filmcue');wait_for(lambda:w.job is None and w.media is not None)
    w.select_id(w.project.markers[0].id)
    w.streamer_check.setChecked(True);w.punch_check.setChecked(True);w.lead_seconds.setValue(1.5);w.cue_color.setCurrentText('#ff0000');w.apply_marker()
    w.seek_frame(48);wait_for(lambda:w.displayed_frame==48)
    assert w.video.overlay_frame==48
    image=w.video.grab().toImage();pixel=image.pixelColor(image.width()//2,image.height()//2)
    assert pixel.red()>230 and pixel.green()<30
    w.move_marker(w.selected_id,72);assert w.selected_marker().streamer and w.selected_marker().frame==72
    w.undo();assert w.selected_marker().frame==48
    w.redo();assert w.selected_marker().frame==72
    assert w.save_to(tmp_path/'cue-ui.filmcue')
    restored=load_project(tmp_path/'cue-ui.filmcue').markers[0]
    assert restored.streamer and restored.punch and restored.streamer_lead=='3/2' and restored.frame==72
    w.seek_frame(73);wait_for(lambda:w.displayed_frame==73)
    pixel=w.video.grab().toImage().pixelColor(image.width()//2,image.height()//2)
    assert pixel.red()<230

def test_table_priority_and_row_delete_follow_filtered_marker_id(window,tmp_path):
    w=window;a=Marker(frame=10,label='Alpha');b=Marker(frame=60,label='Beta');c=Marker(frame=100,label='Gamma')
    w.reset_project(Project(markers=[c,a,b]));w.generate_maps();wait_for(lambda:w.job is None)
    w.search.setText('Beta')
    choice=w.marker_table.cellWidget(0,2)
    assert isinstance(choice,QComboBox)
    choice.setCurrentText('high')
    assert next(m for m in w.project.markers if m.id==b.id).priority=='high'
    assert not w.candidates and w.output_status.isVisible()
    assert w.save_to(tmp_path/'priority.filmcue')
    assert next(m for m in load_project(tmp_path/'priority.filmcue').markers if m.id==b.id).priority=='high'
    remove=w.marker_table.cellWidget(0,5);assert isinstance(remove,QPushButton)
    remove.click();assert {m.id for m in w.project.markers}=={a.id,c.id}
    w.undo();assert next(m for m in w.project.markers if m.id==b.id).priority=='high'

def test_delete_key_removes_selected_hit_but_edits_text_normally(window):
    w=window;w.add_marker();mid=w.selected_id
    w.label_edit.setFocus();w.label_edit.setText('AB');w.label_edit.setCursorPosition(0)
    QTest.keyClick(w.label_edit,Qt.Key.Key_Delete)
    assert w.label_edit.text()=='B' and len(w.project.markers)==1
    w.flush_editor();w.marker_table.setFocus();QTest.keyClick(w.marker_table,Qt.Key.Key_Delete)
    assert not w.project.markers
    w.undo();assert w.project.markers[0].id==mid

def test_custom_narrative_values_reopen_and_are_reusable(window,tmp_path):
    w=window;w.add_marker()
    for widget,text in [(w.mood_combo,'False calm'),(w.intention_combo,'Distract from the clue'),(w.tension_combo,'Almost breaking')]:
        assert widget.isEditable()
        widget.setCurrentText(text)
    w.apply_marker();w.seek_frame(24);w.add_marker()
    assert w.intention_combo.findText('Distract from the clue')>=0
    p=tmp_path/'custom.filmcue';w.save_to(p);w.load_from(p);w.select_id(w.project.markers[0].id)
    assert w.mood_combo.currentText()=='False calm'
    assert w.intention_combo.currentText()=='Distract from the clue'
    assert w.tension_combo.currentText()=='Almost breaking'

def test_custom_meter_list_survives_other_scene_edits_and_save(window,tmp_path):
    w=window;w.meters_edit.setText('5/4, 5/8, 7/8, 17/32')
    assert w.apply_settings()
    assert w.project.constraints.meters==[(5,4),(5,8),(7,8),(17,32)]
    w.load_settings_controls();w.bpm_controls['initial_bpm'].setValue(111);assert w.apply_settings()
    assert w.save_to(tmp_path/'meters.filmcue')
    assert load_project(tmp_path/'meters.filmcue').constraints.meters==[(5,4),(5,8),(7,8),(17,32)]
    w.meters_edit.setText('7/3');assert not w.apply_settings()
    assert w.project.constraints.meters==[(5,4),(5,8),(7,8),(17,32)]

def test_visual_selector_commits_previous_edits_and_preview_stops(window):
    w=window;w.audio.setMuted(True);w.load_from(ROOT/'demo'/'Visual Cues.filmcue');wait_for(lambda:w.job is None)
    first,second=w.project.markers[:2]
    w.cue_selector.setCurrentIndex(w.cue_selector.findData(first.id))
    assert w.selected_id==first.id
    w.lead_seconds.setValue(.05);w.cue_color.setCurrentText('#ff0000')
    w.cue_selector.setCurrentIndex(w.cue_selector.findData(second.id))
    assert w.selected_id==second.id and w.project.markers[0].streamer_lead=='1/20'
    w.select_id(first.id);assert w.cue_selector.currentData()==first.id
    w.preview_selected_cue();assert w.preview_end==61
    wait_for(lambda:w.preview_end is None and w.displayed_frame==61)
    assert w.displayed_frame==61 and w.current_frame==61
    w.preview_selected_cue();w.step_frame(-1);assert w.preview_end is None


def test_click_options_survive_scene_apply_save_and_retain_maps(window,tmp_path):
    w=window;w.generate_maps();wait_for(lambda:w.job is None)
    maps=w.candidates
    w.click_subdivision.setCurrentIndex(2);w.click_accent.setChecked(False)
    w.click_groups.setText('2+2+3');w.click_volume.setValue(42)
    assert w.click_dirty and w.apply_click_settings() and w.candidates is maps
    w.click_subdivision.setCurrentIndex(3)
    w.bpm_controls['initial_bpm'].setValue(112)
    assert w.apply_settings() and w.project.click_settings.subdivisions==4
    assert w.save_to(tmp_path/'options.filmcue')
    w.load_from(tmp_path/'options.filmcue')
    assert w.click_subdivision.currentIndex()==3 and not w.click_accent.isChecked()
    assert w.click_groups.text()=='2+2+3' and w.click_volume.value()==42


def test_preview_last_frame_and_hit_change_stop_playback(window):
    from PySide6.QtMultimedia import QMediaPlayer
    w=window;w.audio.setMuted(True);w.load_from(ROOT/'demo'/'Visual Cues.filmcue');wait_for(lambda:w.job is None)
    first,second=w.project.markers[:2];w.select_id(first.id)
    w.move_marker(first.id,w.project.frame_count-1);w.lead_seconds.setValue(.05)
    w.preview_selected_cue();assert w.preview_end==w.project.frame_count-1
    wait_for(lambda:w.preview_end is None and w.displayed_frame==w.project.frame_count-1)
    assert w.player.playbackState()!=QMediaPlayer.PlaybackState.PlayingState
    w.preview_selected_cue();w.select_id(second.id)
    assert w.preview_end is None and w.player.playbackState()!=QMediaPlayer.PlaybackState.PlayingState


def test_click_assets_load_and_stay_quiet_when_disabled(window):
    from PySide6.QtMultimedia import QAudio
    from filmcue.click_audio import load_tones
    w=window
    assert set(load_tones(str(ROOT/'demo')))=={'downbeat','group','beat','subdivision'}
    w.generate_maps();wait_for(lambda:w.job is None)
    w.click_check.setChecked(False)
    for f in range(24):w.current_frame=f;w.update_position()
    assert w.click_audio.device is None and w.click_audio.sink.state().name=='StoppedState'


def test_scene_controls_fit_the_default_side_panel(window):
    w=window;w.load_from(ROOT/'demo'/'The Arrival.filmcue');wait_for(lambda:w.job is None)
    w.tabs.setCurrentIndex(2);QTest.qWait(20)
    area=w.tabs.widget(2)
    assert area.widget().width()<=area.viewport().width()
