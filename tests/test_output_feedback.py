import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from fractions import Fraction as F
import time
import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QMessageBox,QFileDialog
from PySide6.QtTest import QTest
from PySide6.QtMultimedia import QMediaPlayer
from filmcue.app import MainWindow
from filmcue.model import Project,Marker,Constraints
from filmcue.solver import Candidate,Segment,evaluate
from filmcue.exports import read_midi


@pytest.fixture
def window():
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.show();QTest.qWait(20)
    yield w
    for name in ('dirty','editor_dirty','settings_dirty','click_dirty','manual_dirty','effects_dirty'):setattr(w,name,False)
    w.close();QTest.qWait(20)


def map_for(w,blocked=False):
    # At 120 BPM, a 4/4 downbeat is every 48 frames; frame49 misses by1.
    p=Project(markers=[Marker(frame=49 if blocked else 48,label='Recognition',locked=True,target='downbeat')],constraints=Constraints(tolerance_frames=F(1,2)))
    w.reset_project(p)
    c=evaluate(Candidate('Test',(4,4),[Segment(F(0),F(0),F(120))]),p)
    w.candidates=[c];w.select_candidate(0)
    return c


def dialog_observer(monkeypatch):
    messages=[]
    monkeypatch.setattr(QMessageBox,'information',lambda parent,title,text,*args:messages.append((title,text)))
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *args:pytest.fail('Unavailable export must not ask for an output folder'))
    return messages


def test_blocked_export_click_explains_named_hit_without_writing(window,monkeypatch):
    w=window;map_for(w,True);messages=dialog_observer(monkeypatch)
    QTest.mouseClick(w.export_button,Qt.MouseButton.LeftButton)
    assert messages and 'Recognition' in messages[0][1] and '0.5' in messages[0][1]
    assert w.job is None and w.project.markers[0].locked
    assert w.tabs.currentIndex()==1


def test_no_map_export_has_a_recovery_message(window,monkeypatch):
    w=window;messages=dialog_observer(monkeypatch)
    QTest.mouseClick(w.export_button,Qt.MouseButton.LeftButton)
    assert messages and 'generate' in messages[0][1].lower()
    assert w.job is None


def test_cubase_export_action_uses_existing_validation_and_writes_named_package(window,monkeypatch,tmp_path):
    import json
    w=window;map_for(w,True);messages=dialog_observer(monkeypatch)
    w.cubase_export_action.trigger()
    assert messages and 'Recognition' in messages[-1][1] and w.job is None
    map_for(w,False)
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *args:str(tmp_path))
    w.cubase_export_action.trigger()
    deadline=time.monotonic()+10
    while w.job is not None and time.monotonic()<deadline:QTest.qWait(10)
    assert w.job is None
    folder=next(tmp_path.glob('FilmCue-Cubase-*'))
    assert (folder/'tempo_map.mid').is_file() and (folder/'IMPORT_INTO_CUBASE.html').is_file()
    assert json.loads((folder/'verification.json').read_text('utf-8'))['target_daw']=='cubase'
    assert 'Linear' in w.status.text()


def test_blocked_click_explanation_stays_visible_after_other_notices(window,monkeypatch):
    w=window;map_for(w,True);w.click_check.setChecked(True)
    assert 'Recognition' in w.status.text()
    w.notice('Project saved')
    assert w.output_status.isVisible() and 'Recognition' in w.output_status.text()
    assert 'silent' in w.click_detail.text().lower()
    assert 'Recognition' in w.click_detail.text()
    played=[]
    monkeypatch.setattr(w.player,'playbackState',lambda:QMediaPlayer.PlaybackState.PlayingState)
    monkeypatch.setattr(w.click_audio,'start',lambda *args:played.append(True))
    w.media=object();w.current_frame=48;w.update_position();w.restart_click_audio(48);assert played==[]
    w.review_map_button.click();assert w.tabs.currentIndex()==1


def test_invalid_pending_manual_edit_explains_failure_and_preserves_draft(window,monkeypatch):
    w=window;map_for(w);messages=dialog_observer(monkeypatch)
    w.manual_bpm.setText('not a tempo')
    QTest.mouseClick(w.export_button,Qt.MouseButton.LeftButton)
    assert messages and w.manual_dirty and w.manual_bpm.text()=='not a tempo'
    assert not w.project.manual_overrides and w.job is None


def test_busy_export_cannot_start_a_second_job(window,monkeypatch):
    w=window;map_for(w);dialog_observer(monkeypatch)
    # An existing job is owned by Qt; no second dialog or job may be started.
    w.start_job('Hold',lambda cancel,progress:time.sleep(.15),lambda value:None)
    w.export();assert not w.export_button.isEnabled()
    deadline=time.monotonic()+3
    while w.job is not None and time.monotonic()<deadline:QTest.qWait(10);time.sleep(.01)
    assert w.job is None and w.export_button.isEnabled()


def test_pending_settings_export_commits_but_cannot_export_stale_map(window,monkeypatch):
    w=window;map_for(w);messages=dialog_observer(monkeypatch)
    w.bpm_controls['min_bpm'].setValue(80)
    QTest.mouseClick(w.export_button,Qt.MouseButton.LeftButton)
    assert w.project.constraints.min_bpm==80 and not w.candidates
    assert messages and 'generate' in messages[0][1].lower() and w.job is None


def test_pending_warning_clears_after_narrative_apply_or_manual_undo(window):
    w=window;map_for(w);w.select_id(w.project.markers[0].id)
    w.notes_edit.setPlainText('Keep the pulse light')
    assert w.output_status.isVisible()
    assert w.apply_marker() and w.candidates
    assert not w.output_status.isVisible()
    w.manual_bpm.setText('103');assert w.output_status.isVisible()
    w.undo();assert not w.manual_dirty and not w.output_status.isVisible()


def test_valid_map_recovery_dispatches_click_and_writes_real_export(window,monkeypatch,tmp_path):
    w=window;map_for(w,True);w.click_check.setChecked(True)
    map_for(w)
    assert not w.output_status.isVisible()
    assert 'silent' not in w.click_detail.text().lower()
    played=[]
    monkeypatch.setattr(w.player,'playbackState',lambda:QMediaPlayer.PlaybackState.PlayingState)
    from filmcue.click_audio import pulse_events
    monkeypatch.setattr(w.click_audio,'start',lambda c,s,start,duration:played.append(next(pulse_events(c,s,start,start+1))[1]))
    w.media=object();w.current_frame=48;w.update_position();w.restart_click_audio(48)
    assert played==['downbeat']
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *args:str(tmp_path))
    from filmcue.daw_ui import DawTransferDialog
    def choose_standard(dialog):
        dialog.target.setCurrentIndex(dialog.target.findData('standard'));dialog.export_selected()
    monkeypatch.setattr(DawTransferDialog,'exec',choose_standard)
    QTest.mouseClick(w.export_button,Qt.MouseButton.LeftButton)
    deadline=time.monotonic()+6
    while w.job is not None and time.monotonic()<deadline:QTest.qWait(10);time.sleep(.01)
    assert w.job is None and 'package verified' in w.status.text()
    midi=list(tmp_path.glob('FilmCue-*/tempo_map.mid'))
    assert len(midi)==1 and read_midi(midi[0])['meters']==[[F(0),4,4]]
