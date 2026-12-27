import os,time
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import pytest
from PySide6.QtWidgets import QApplication,QStyleOptionButton,QStyle
from PySide6.QtTest import QTest
from filmcue.app import MainWindow

@pytest.fixture
def window():
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.show();QTest.qWait(30)
    yield w
    w.dirty=False;w.editor_dirty=False;w.settings_dirty=False;w.click_dirty=False
    if hasattr(w,'effects_dirty'):w.effects_dirty=False
    w.close();QTest.qWait(30)

def wait(predicate,timeout=8000):
    end=time.monotonic()+timeout/1000
    while not predicate() and time.monotonic()<end:QTest.qWait(10);time.sleep(.01)
    assert predicate()

def test_checkbox_is_large_and_contrasting_in_both_states(window):
    w=window;w.add_marker();w.tabs.setCurrentIndex(3);QTest.qWait(20)
    box=w.streamer_check;option=QStyleOptionButton();box.initStyleOption(option)
    rect=box.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator,option,box)
    assert rect.width()>=22 and rect.height()>=22
    off=box.grab().toImage();p=off.pixelColor(rect.center().x(),rect.top()+1)
    assert min(p.red(),p.green(),p.blue())>150
    box.setChecked(True);on=box.grab().toImage()
    assert on!=off

def test_none_preferences_and_mixed_meter_roundtrip(window,tmp_path):
    w=window
    w.no_desired_tempo.setChecked(True)
    w.desired_meter.setCurrentText('None')
    w.mixed_meter_check.setChecked(True)
    assert w.apply_settings()
    assert w.project.constraints.initial_bpm is None
    assert w.project.constraints.desired_meter is None
    assert w.project.constraints.allow_mixed_meter
    path=tmp_path/'preferences.filmcue'
    assert w.save_to(path)
    from filmcue.storage import load_project
    w.reset_project(load_project(path),path)
    assert w.no_desired_tempo.isChecked()
    assert not w.bpm_controls['initial_bpm'].isEnabled()
    assert w.mixed_meter_check.isChecked()

def test_effect_anchors_delete_and_undo_together(window):
    from fractions import Fraction as F
    w=window;w.seek_frame(24);w.add_marker();first=w.selected_id
    w.seek_frame(120);w.add_marker();last=w.selected_id
    w.effect_kind.setCurrentIndex(w.effect_kind.findData('ritardando'))
    w.effect_start.setCurrentIndex(w.effect_start.findData(first))
    w.effect_end.setCurrentIndex(w.effect_end.findData(last))
    w.effect_end_bpm.setValue(65)
    assert w.apply_effect()
    assert len(w.project.tempo_effects)==1
    assert w.project.tempo_effects[0].end_bpm==F(65)
    w.delete_marker(first)
    assert not w.project.tempo_effects
    w.undo()
    assert len(w.project.tempo_effects)==1
    assert w.project.tempo_effects[0].start_id==first

def test_visual_countin_keeps_selected_map_and_restores_it(window,tmp_path):
    w=window;w.seek_frame(240);w.add_marker()
    w.generate_maps();wait(lambda:w.job is None)
    assert w.candidates
    w.punch_check.setChecked(True)
    w.punch_mode.setCurrentIndex(w.punch_mode.findData('meter'))
    w.punch_bars.setValue(2)
    assert w.apply_marker()
    assert w.candidates, 'Visual settings must not discard their own timing map'
    from filmcue.storage import selected_candidate,load_project
    assert selected_candidate(w.project) is not None
    path=tmp_path/'countin.filmcue';assert w.save_to(path)
    w.reset_project(load_project(path),path)
    assert w.candidates and selected_candidate(w.project) is not None
    w.select_id(w.project.markers[0].id)
    assert w.punch_bars.value()==2
    assert w.punch_mode.currentData()=='meter'

def test_advanced_panels_fit_default_width(window):
    w=window;w.add_marker()
    for index in (2,3,5):
        w.tabs.setCurrentIndex(index);QTest.qWait(25)
        area=w.tabs.widget(index)
        assert area.widget().width()<=area.viewport().width(),w.tabs.tabText(index)

def test_moving_effect_endpoint_past_start_is_rejected_without_mutation(window):
    w=window;w.seek_frame(48);w.add_marker();first=w.selected_id
    w.seek_frame(120);w.add_marker();last=w.selected_id
    w.effect_start.setCurrentIndex(w.effect_start.findData(first));w.effect_end.setCurrentIndex(w.effect_end.findData(last));assert w.apply_effect()
    w.move_marker(last,24)
    assert next(m for m in w.project.markers if m.id==last).frame==120
    assert 'after' in w.status.text()
    w.project.validate()

def test_cue_preview_uses_countin_and_blocks_missing_map(window,monkeypatch):
    from fractions import Fraction as F
    from filmcue.model import Project,Marker,Constraints
    from filmcue.solver import Candidate,Segment
    from filmcue.storage import set_selected_map
    m=Marker(frame=72,punch=True,punch_mode='meter',punch_frames=1)
    p=Project(frame_count=144,markers=[m],constraints=Constraints(meters=[(6,8)]))
    c=Candidate('Test',(6,8),[Segment(F(0),F(0),F(120))]);set_selected_map(p,c)
    w=window;w.reset_project(p);w.select_id(m.id);w.media=object()
    played=[];monkeypatch.setattr(w,'play_from_frame',lambda frame:played.append(frame))
    w.preview_selected_cue();assert played==[36];assert w.preview_end==85
    w.project.selected_map=None;w.preview_end=None;w.preview_selected_cue()
    assert played==[36] and w.preview_end is None
    assert 'valid tempo map' in w.status.text()
    w.media=None

def test_effect_row_selection_retains_invalid_or_same_row_edits(window):
    from filmcue.model import Project,Marker,TempoEffect
    w=window;a,b,c,d=[Marker(frame=f,target='free') for f in (24,72,120,168)]
    first=TempoEffect(start_id=a.id,end_id=b.id);second=TempoEffect(start_id=c.id,end_id=d.id)
    w.reset_project(Project(markers=[a,b,c,d],tempo_effects=[first,second]))
    w.select_effect(0,0);w.effect_end_bpm.setValue(47);w.select_effect(0,1)
    assert w.effects_dirty and w.effect_end_bpm.value()==47
    w.effect_end.setCurrentIndex(w.effect_end.findData(a.id));w.select_effect(1,0)
    assert w.effect_id==first.id and w.effects_dirty
    assert w.effect_end.currentData()==a.id and w.effect_end_bpm.value()==47
    assert 'after' in w.status.text()
    assert next(e for e in w.project.tempo_effects if e.id==first.id).end_id==b.id

def test_preview_action_visible_without_scrolling(window):
    w=window;w.add_marker();w.tabs.setCurrentIndex(3);QTest.qWait(25)
    area=w.tabs.widget(3);point=w.cue_preview_button.mapTo(area.viewport(),w.cue_preview_button.rect().center())
    assert area.viewport().rect().contains(point),'Preview must be visible beside the selected hit, above lengthy settings/warnings'
