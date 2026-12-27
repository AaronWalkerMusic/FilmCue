import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import pytest
from PySide6.QtWidgets import QApplication
from filmcue.app import MainWindow
from fractions import Fraction as F
from filmcue.model import Project,Constraints,ManualOverride,MusicPosition
from filmcue.solver import Candidate,Segment,evaluate


@pytest.fixture
def window():
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.add_marker()
    yield w
    w.dirty=w.editor_dirty=w.settings_dirty=w.manual_dirty=w.effects_dirty=False;w.close()


def test_scene_default_navigation_preserves_unapplied_hit_draft(window):
    w=window;w.hit_window_mode.setCurrentText('Custom');w.hit_early.setText('1/3')
    w.hit_default_button.click()
    assert w.tabs.currentIndex()==2
    assert w.editor_dirty and w.hit_early.text()=='1/3'
    assert w.selected_marker().timing_early_frames is None
    assert 'half a frame' in w.hit_window_hint.text()
    assert '0.5' in w.hit_window_hint.text()


def test_selected_map_discloses_explicit_lock_jump_exception(window):
    p=Project(frame_count=240,constraints=Constraints(max_jump=F(1)),manual_overrides=[
        ManualOverride(name='Intentional lift',start=MusicPosition(kind='frame',frame=48),
            end=MusicPosition(kind='frame',frame=96),bpm=F(110))])
    w=window;w.reset_project(p)
    c=evaluate(Candidate('Authored lift',(4,4),[Segment(F(0),F(0),F(100)),
        Segment(F(10,3),F(2),F(110)),Segment(F(7),F(4),F(109))]),p)
    assert c.valid
    w.candidates=[c];w.select_candidate(0)
    assert 'jump' in w.warning_label.text().lower()
    assert 'Intentional lift' in w.warning_label.text()


def test_inspecting_a_section_then_saving_does_not_create_an_accidental_lock(window,tmp_path):
    from filmcue.storage import load_project
    w=window;c=evaluate(Candidate('Inspect',(4,4),[Segment(F(0),F(0),F(100))]),w.project)
    w.candidates=[c];w.select_candidate(0);w.edit_map_section(0)
    assert w.manual_bpm.text()=='100'
    path=tmp_path/'inspection.filmcue';assert w.save_to(path)
    assert not load_project(path).manual_overrides
    # Explicit Add override still locks the inspected section without requiring
    # a dummy field edit; ordinary subsequent field edits keep autosave behavior.
    assert w.apply_manual() and w.project.manual_overrides[0].bpm==100
