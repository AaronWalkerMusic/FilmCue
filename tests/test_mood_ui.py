import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from fractions import Fraction as F
import pytest
from PySide6.QtWidgets import QApplication,QColorDialog
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from filmcue.app import MainWindow
from filmcue.storage import set_selected_map,selected_candidate,load_project
from filmcue.solver import Candidate,Segment


def assert_swatch_fill(button,color):
    image=button.grab().toImage()
    # Do not sample a text glyph: verify the requested color occupies a large
    # visible area regardless of the platform font's exact glyph placement.
    count=sum(image.pixelColor(x,y).name()==color for y in range(image.height()) for x in range(image.width()))
    assert count>image.width()*image.height()*.35


@pytest.fixture
def window():
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.show();QTest.qWait(20)
    yield w
    w.dirty=w.editor_dirty=w.settings_dirty=w.click_dirty=w.effects_dirty=w.manual_dirty=False
    w.close();QTest.qWait(20)


def test_swatches_commit_custom_term_colors_undo_save_and_keep_map(window,tmp_path,monkeypatch):
    w=window;w.add_marker()
    candidate=Candidate('Retained',(4,4),[Segment(F(0),F(0),F(120))])
    set_selected_map(w.project,candidate);w.restore_map()
    w.mood_combo.setCurrentText('  Quiet Dread  ')
    monkeypatch.setattr(QColorDialog,'getColor',lambda *args,**kwargs:QColor('#e82365'))
    w.mood_color_button.click()
    assert w.selected_marker().mood=='  Quiet Dread  '
    assert w.project.mood_colors=={'quiet dread':'#e82365'}
    assert selected_candidate(w.project) is not None and w.candidates
    assert not w.editor_dirty
    assert_swatch_fill(w.mood_color_button,'#e82365')
    assert 'Surface emotion' in w.mood_color_button.accessibleName()
    w.undo();assert not w.project.mood_colors and w.selected_marker().mood.strip()=='Quiet Dread'
    w.redo();assert w.project.mood_colors=={'quiet dread':'#e82365'}
    w.subtext_edit.setCurrentText('A hidden motive');w.editor_dirty=True
    assert w.set_narrative_color('subtext','#123456')
    path=tmp_path/'palette.filmcue';assert w.save_to(path)
    w.reset_project(load_project(path),path);w.select_id(w.project.markers[0].id)
    assert w.project.subtext_colors=={'a hidden motive':'#123456'}
    assert selected_candidate(w.project) is not None
    assert_swatch_fill(w.subtext_color_button,'#123456')


def test_glow_settings_work_without_selection_and_restore_on_undo_reopen(window,tmp_path):
    w=window
    set_selected_map(w.project,Candidate('Retained',(4,4),[Segment(F(0),F(0),F(120))]))
    w.restore_map()
    assert w.selected_marker() is None
    assert w.mood_glow_check.isEnabled() and w.mood_transition_spin.isEnabled()
    assert not w.mood_color_button.isEnabled()
    w.mood_transition_spin.setValue(2.25)
    assert w.project.mood_transition_seconds==F(9,4)
    w.mood_glow_check.setChecked(False)
    assert not w.project.mood_glow
    w.undo();assert w.project.mood_glow and w.mood_glow_check.isChecked()
    w.undo();assert w.project.mood_transition_seconds==1 and w.mood_transition_spin.value()==1
    w.redo();w.mood_glow_check.setChecked(False)
    path=tmp_path/'glow.filmcue';assert w.save_to(path)
    w.reset_project(load_project(path),path)
    assert not w.mood_glow_check.isChecked() and w.mood_transition_spin.value()==2.25
    assert selected_candidate(w.project) is not None and w.candidates


def test_cancelled_picker_and_invalid_marker_do_not_commit_or_discard_edits(window,monkeypatch):
    w=window;w.add_marker();w.mood_combo.setCurrentText('Uncommitted feeling')
    before=len(w.undo_stack)
    monkeypatch.setattr(QColorDialog,'getColor',lambda *args,**kwargs:QColor())
    w.mood_color_button.click()
    assert w.editor_dirty and w.selected_marker().mood=='' and len(w.undo_stack)==before
    w.marker_tc.setText('invalid time');w.editor_dirty=True
    assert not w.set_narrative_color('mood','#112233')
    assert not w.project.mood_colors and w.editor_dirty
    assert w.mood_combo.currentText()=='Uncommitted feeling' and w.marker_tc.text()=='invalid time'
    assert len(w.undo_stack)==before
    w.mood_glow_check.setChecked(False)
    assert w.project.mood_glow and w.mood_glow_check.isChecked()
    assert w.editor_dirty and w.marker_tc.text()=='invalid time'


def test_spotting_color_rows_fit_and_follow_selected_term(window):
    w=window;w.add_marker();w.mood_combo.setCurrentText('First');assert w.set_narrative_color('mood','#d03050')
    first=w.selected_id;w.seek_frame(72);w.add_marker();w.mood_combo.setCurrentText('Second');assert w.set_narrative_color('mood','#2060d0')
    w.select_id(first);QTest.qWait(20)
    assert_swatch_fill(w.mood_color_button,'#d03050')
    assert w.mood_color_button.width()>=70 and w.mood_color_button.height()>=30
    area=w.tabs.widget(0)
    assert area.widget().width()<=area.viewport().width()
