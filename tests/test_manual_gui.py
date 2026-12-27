import os,time
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from fractions import Fraction as F
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from filmcue.app import MainWindow
from filmcue.model import Project,Marker
from filmcue.storage import load_project

@pytest.fixture
def window():
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.show();QTest.qWait(20)
    yield w
    for name in ('dirty','editor_dirty','settings_dirty','click_dirty','effects_dirty','manual_dirty'):setattr(w,name,False)
    w.close();QTest.qWait(20)

def wait(predicate):
    end=time.monotonic()+15
    while not predicate() and time.monotonic()<end:QTest.qWait(10);time.sleep(.01)
    assert predicate()

def add_rule(w,bpm='96'):
    w.new_manual();w.manual_bpm.setText(bpm);w.manual_tempo_mode.setCurrentText('Lock')
    assert w.apply_manual()

def test_whole_cue_override_persists_and_regenerates(window,tmp_path):
    w=window;add_rule(w)
    assert w.project.manual_overrides[0].bpm==96
    w.generate_maps();wait(lambda:w.job is None)
    assert all(c.valid and all(s.bpm==96 for s in c.segments) for c in w.candidates)
    path=tmp_path/'manual.filmcue';assert w.save_to(path)
    w.reset_project(load_project(path),path)
    assert w.manual_table.rowCount()==1 and w.project.manual_overrides[0].bpm==96

def test_selected_hit_defaults_and_delete_undo(window):
    w=window;a,b=[Marker(frame=f,target='free') for f in (24,96)]
    w.reset_project(Project(markers=[a,b]));w.select_id(a.id);w.manual_from_hit()
    assert w.manual_start.value().marker_id==a.id and w.manual_end.value().marker_id==b.id
    assert w.apply_manual();w.delete_marker(a.id)
    assert not w.project.manual_overrides
    w.undo();assert w.project.manual_overrides[0].start.marker_id==a.id

def test_pending_manual_edit_survives_save_and_same_row(window,tmp_path):
    w=window;add_rule(w);w.select_manual(0,0);w.manual_bpm.setText('101.25')
    w.select_manual(0,1);assert w.manual_bpm.text()=='101.25' and w.manual_dirty
    path=tmp_path/'pending.filmcue';assert w.save_to(path)
    assert load_project(path).manual_overrides[0].bpm==F(405,4)

def test_invalid_pending_manual_edit_stays_visible(window):
    w=window;add_rule(w);add_rule(w,'110');w.select_manual(0,0)
    first=w.manual_id;w.manual_bpm.setText('not a number');w.select_manual(1,0)
    assert w.manual_id==first and w.manual_bpm.text()=='not a number' and w.manual_dirty
    assert w.project.manual_overrides[0].bpm==96

def test_picture_timecode_and_bar_fraction_roundtrip(window):
    from filmcue.model import MusicPosition
    w=window;w.project.source_start=86400;w.refresh_manual()
    w.manual_start.set_value(MusicPosition(kind='frame',frame=37))
    assert w.manual_start.timecode.text()=='01:00:01:13'
    assert w.manual_start.value().frame==37
    pos=MusicPosition(kind='bar',bar=5,beat=F(5,2))
    w.manual_end.set_value(pos);assert w.manual_end.value()==pos

def test_manual_panel_fits_and_action_is_visible(window):
    w=window;w.open_manual();QTest.qWait(25);area=w.tabs.currentWidget()
    assert area.widget().width()<=area.viewport().width()
    point=w.manual_apply.mapTo(area.viewport(),w.manual_apply.rect().center())
    assert area.viewport().rect().contains(point)

def test_manual_override_entry_is_visible_on_tempo_maps(window):
    w=window;w.tabs.setCurrentIndex(1);QTest.qWait(25);area=w.tabs.currentWidget()
    point=w.manual_entry_button.mapTo(area.viewport(),w.manual_entry_button.rect().center())
    assert area.viewport().rect().contains(point)

def test_edit_generated_section_keeps_exact_musical_boundaries(window):
    from filmcue.solver import Candidate,Segment
    w=window;c=Candidate('Example',(4,4),[Segment(F(0),F(0),F(100)),Segment(F(3),F(9,5),F(120))])
    w.candidates=[c];w.select_candidate(0);w.edit_map_section(0)
    assert w.manual_start.value().kind=='bar'
    assert w.manual_end.value().bar==1 and w.manual_end.value().beat==4
    assert F(w.manual_bpm.text())==100

def test_conflict_remains_saveable_but_cannot_export(window,tmp_path):
    w=window;add_rule(w,'96');add_rule(w,'110');w.generate_maps();wait(lambda:w.job is None)
    assert w.candidates and all(not c.valid for c in w.candidates)
    assert 'No solution' in w.output_status.text()
    assert 'No solution' in w.warning_label.text()
    assert w.save_to(tmp_path/'conflict.filmcue')
    assert len(load_project(tmp_path/'conflict.filmcue').manual_overrides)==2

def test_undo_pending_manual_edit_does_not_undo_other_work(window):
    w=window;add_rule(w);w.select_manual(0,0);w.manual_bpm.setText('107');w.undo()
    assert len(w.project.manual_overrides)==1 and w.project.manual_overrides[0].bpm==96
    assert not w.manual_dirty and w.manual_bpm.text()=='96'

def test_identical_strategies_are_explained(window):
    w=window;add_rule(w);w.generate_maps();wait(lambda:w.job is None)
    assert 'same' in w.map_equivalence.text().lower()

def test_source_timecode_change_updates_loaded_picture_endpoint(window):
    from filmcue.model import MusicPosition
    w=window;w.manual_start.set_value(MusicPosition(kind='frame',frame=24));assert w.apply_manual()
    w.source_tc.setText('01:00:00:00');assert w.apply_settings()
    assert w.manual_start.timecode.text()=='01:00:01:00'
    w.manual_bpm.setText('101');assert w.apply_manual()
    assert w.project.manual_overrides[0].start.frame==24

def test_valid_row_switch_preserves_edit_and_remove_other_row(window):
    w=window;add_rule(w,'96');add_rule(w,'110');w.select_manual(0,0)
    w.manual_bpm.setText('103');w.select_manual(1,0)
    assert w.project.manual_overrides[0].bpm==103
    w.manual_bpm.setText('111');first=w.project.manual_overrides[0].id;w.remove_manual(first)
    assert len(w.project.manual_overrides)==1 and w.project.manual_overrides[0].bpm==111

def test_invalid_pending_rule_prevents_partial_scene_origin_change(window):
    w=window;w.manual_bpm.setText('invalid');w.source_tc.setText('01:00:00:00')
    assert not w.apply_settings()
    assert w.project.source_start==0 and w.manual_dirty
    assert w.manual_bpm.text()=='invalid' and w.source_tc.text()=='01:00:00:00'
