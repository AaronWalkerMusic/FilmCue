import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import copy
from fractions import Fraction as F
import pytest
from PySide6.QtWidgets import QApplication,QFileDialog
from PySide6.QtTest import QTest
from filmcue.app import MainWindow
from filmcue.model import Project,Marker,Constraints
from filmcue.solver import solve
from filmcue.storage import load_project,selected_candidate


@pytest.fixture
def window():
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.show();QTest.qWait(15)
    yield w
    for key in ('dirty','editor_dirty','settings_dirty','click_dirty','manual_dirty','effects_dirty'):setattr(w,key,False)
    w.close();QTest.qWait(15)


def ready_project(w):
    p=Project(title='Original cue',markers=[Marker(frame=48,label='Arrival',locked=True)],constraints=Constraints(min_bpm=F(120),max_bpm=F(120),initial_bpm=F(120),meters=[(4,4)]))
    w.reset_project(p);w.candidates=solve(w.project);w.select_candidate(0)


def test_title_only_scene_apply_preserves_map_dirty_and_undo(window):
    w=window;ready_project(w);maps=w.candidates;saved_map=copy.deepcopy(w.project.selected_map)
    w.tabs.setCurrentIndex(2);w.project_title.setFocus();w.project_title.selectAll();QTest.keyClicks(w.project_title,'Variation A')
    assert w.settings_dirty and w.apply_settings()
    assert w.candidates is maps and w.project.selected_map==saved_map
    assert w.dirty and w.project.title=='Variation A'
    w.undo()
    assert w.project.title=='Original cue' and selected_candidate(w.project) is not None


def test_pending_title_save_and_reopen_retains_valid_map_but_timing_edit_invalidates(window,tmp_path):
    w=window;ready_project(w);w.tabs.setCurrentIndex(2);w.project_title.setFocus();w.project_title.selectAll();QTest.keyClicks(w.project_title,'Saved variation')
    path=tmp_path/'variation.filmcue';assert w.save_to(path)
    p=load_project(path)
    assert p.title=='Saved variation' and selected_candidate(p) is not None
    w.reset_project(p,path)
    assert w.candidates and w.candidates[0].valid and not w.dirty
    w.cue_frame.setValue(1);assert w.apply_settings()
    assert not w.candidates and w.project.selected_map is None


def test_save_as_and_copy_preserve_original_and_track_correct_current_file(window,tmp_path,monkeypatch):
    w=window;ready_project(w);original=tmp_path/'original.filmcue';assert w.save_to(original)
    original_bytes=original.read_bytes()
    variation=tmp_path/'variation.filmcue'
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *a:(str(variation),'Film Cue project'))
    w.save_as_action.trigger()
    assert w.project_path==variation and variation.exists() and original.read_bytes()==original_bytes
    w.select_id(w.project.markers[0].id);w.notes_edit.setPlainText('Try a lighter approach')
    copy_path=tmp_path/'copy.filmcue'
    variation_bytes=variation.read_bytes()
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *a:(str(copy_path),'Film Cue project'))
    w.save_copy_action.trigger()
    assert w.project_path==variation and w.dirty
    assert variation.read_bytes()==variation_bytes and original.read_bytes()==original_bytes
    assert load_project(copy_path).markers[0].notes=='Try a lighter approach'
    assert selected_candidate(load_project(copy_path)) is not None


def test_save_copy_cancel_and_original_destination_do_not_overwrite(window,tmp_path,monkeypatch):
    w=window;ready_project(w);original=tmp_path/'original.filmcue';w.save_to(original);before=original.read_bytes()
    w.select_id(w.project.markers[0].id);w.notes_edit.setPlainText('Pending')
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *a:('',''))
    w.save_copy_action.trigger()
    assert w.editor_dirty and original.read_bytes()==before and w.project_path==original
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *a:(str(original),''))
    w.save_copy_action.trigger()
    assert original.read_bytes()==before and w.project_path==original


def test_spotting_export_action_works_with_blocked_map_without_midi(window,tmp_path,monkeypatch):
    import time,json
    from filmcue.solver import Candidate,Segment,evaluate
    w=window;ready_project(w);w.project.markers[0].frame=49
    w.candidates=[evaluate(Candidate('Blocked',(4,4),[Segment(F(0),F(0),F(120))]),w.project)];w.select_candidate(0)
    assert not w.candidates[0].valid
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *a:str(tmp_path))
    w.spotting_export_button.click()
    deadline=time.monotonic()+5
    while w.job is not None and time.monotonic()<deadline:QTest.qWait(10);time.sleep(.01)
    assert w.job is None
    outputs=list(tmp_path.glob('FilmCue-spotting-*'))
    assert len(outputs)==1 and (outputs[0]/'markers.csv').exists() and (outputs[0]/'spotting_report.html').exists()
    assert not list(outputs[0].glob('*.mid'))
    data=json.loads((outputs[0]/'markers.json').read_text('utf-8'))
    assert data['markers'][0]['frame']==49 and data['markers'][0]['locked']


def test_error_row_opens_exact_hit_and_constraint_context(window):
    from filmcue.solver import Candidate,Segment,evaluate
    w=window;p=Project(markers=[Marker(frame=49,label='Same name',locked=True,target='downbeat'),Marker(frame=97,label='Same name',locked=True,target='downbeat')])
    w.reset_project(p);w.candidates=[evaluate(Candidate('Blocked',(4,4),[Segment(F(0),F(0),F(120))]),p)];w.select_candidate(0)
    w.error_table.cellDoubleClicked.emit(1,0)
    assert w.selected_id==p.markers[1].id and w.current_frame==97 and w.tabs.currentIndex()==0
    assert 'tolerance' in w.inspection_context.toPlainText().lower()
    assert 'downbeat' in w.inspection_context.toPlainText().lower()


def test_named_manual_conflict_navigates_by_id_and_preserves_invalid_pending_draft(window):
    from filmcue.model import ManualOverride
    w=window;p=Project(manual_overrides=[ManualOverride(name='Hold',bpm=F(90)),ManualOverride(name='Hold',bpm=F(110))])
    w.reset_project(p);w.candidates=solve(p);w.select_candidate(0)
    targets=[w.conflict_selector.itemData(i) for i in range(w.conflict_selector.count())]
    index=next(i for i,t in enumerate(targets) if t['kind']=='manual' and t['id']==p.manual_overrides[1].id)
    w.conflict_selector.setCurrentIndex(index);w.conflict_go_button.click()
    assert w.manual_id==p.manual_overrides[1].id and w.tabs.currentIndex()==6
    w.manual_bpm.setText('invalid')
    index=next(i for i,t in enumerate(targets) if t['kind']=='manual' and t['id']==p.manual_overrides[0].id)
    w.conflict_selector.setCurrentIndex(index);w.conflict_go_button.click()
    assert w.manual_id==p.manual_overrides[1].id and w.manual_bpm.text()=='invalid' and w.manual_dirty


def test_effect_conflict_opens_effect_and_ramps_show_as_regions(window):
    from filmcue.model import TempoEffect
    w=window;a,b=Marker(frame=48,label='Start',target='free'),Marker(frame=96,label='Resume',target='free')
    effect=TempoEffect(kind='accelerando',start_id=a.id,end_id=b.id,end_bpm=F(60))
    p=Project(markers=[a,b],tempo_effects=[effect],constraints=Constraints(min_bpm=F(120),max_bpm=F(120),initial_bpm=F(120),meters=[(4,4)]));w.reset_project(p);w.candidates=solve(p);w.select_candidate(0)
    targets=[w.conflict_selector.itemData(i) for i in range(w.conflict_selector.count())]
    i=next(i for i,t in enumerate(targets) if t['kind']=='effect' and t['id']==effect.id)
    w.conflict_selector.setCurrentIndex(i);w.conflict_go_button.click()
    assert w.effect_id==effect.id and w.tabs.currentIndex()==5
    assert 'tempo range' in w.inspection_context.toPlainText().lower()
    # Hundreds of approximation events are a single editable musical effect.
    assert len(w.candidates[0].segments)>100 and w.section_table.rowCount()<10
    w.edit_map_section(1)
    assert w.effect_id==effect.id and w.tabs.currentIndex()==5 and not w.manual_dirty


@pytest.mark.parametrize('copy_only',[False,True])
def test_failed_variation_save_retains_path_bytes_and_unsaved_work(window,tmp_path,monkeypatch,copy_only):
    w=window;ready_project(w);original=tmp_path/'original.filmcue';w.save_to(original);before=original.read_bytes()
    w.select_id(w.project.markers[0].id);w.notes_edit.setPlainText('Keep this work')
    monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *a:(str(tmp_path/'new.filmcue'),''))
    def fail(*a,**kw):raise OSError('Synthetic full disk')
    monkeypatch.setattr('filmcue.workflow_ui.save_project' if copy_only else 'filmcue.app.save_project',fail)
    assert not (w.save_copy() if copy_only else w.save_as())
    assert w.project_path==original and original.read_bytes()==before and w.dirty
    assert w.project.markers[0].notes=='Keep this work'


def test_spotting_export_preserves_invalid_pending_editor_before_chooser(window,monkeypatch):
    w=window;ready_project(w);w.new_manual();w.manual_bpm.setText('invalid')
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *a:pytest.fail('Invalid drafts must remain for correction before choosing a destination'))
    w.spotting_export_action.trigger()
    assert w.manual_dirty and w.manual_bpm.text()=='invalid' and w.job is None


def test_variation_conflict_recovery_and_both_handoffs_end_to_end(window,tmp_path,monkeypatch):
    import json,time,mido
    from filmcue.model import ManualOverride,MusicPosition,TempoEffect,Rate
    from filmcue.clicks import ClickTracker
    from PySide6.QtGui import QFontDatabase
    # Register actual Windows fonts for readable offscreen evidence only.
    for font in ('segoeui.ttf','segoeuib.ttf','consola.ttf'):QFontDatabase.addApplicationFont('C:/Windows/Fonts/'+font)
    def wait_job():
        deadline=time.monotonic()+15
        while w.job is not None and time.monotonic()<deadline:QTest.qWait(10);time.sleep(.01)
        assert w.job is None
    w=window
    p=Project(title='Synthetic variation',rate=Rate(30000,1001,True),frame_count=480,cue_start=30,source_start=107892,
        markers=[Marker(frame=210,label='Ease',target='free',tension='Rising'),Marker(frame=270,label='Return',target='free')],
        constraints=Constraints(min_bpm=120,max_bpm=120,initial_bpm=120,meters=[(4,4),(7,8)],allow_mixed_meter=True))
    opening=ManualOverride(name='Opening',end=MusicPosition(kind='bar',bar=2),bpm=F(120),meter_mode='lock',meter=(4,4))
    p.manual_overrides=[opening,ManualOverride(name='Seven',start=MusicPosition(kind='bar',bar=2),tempo_mode='auto',meter_mode='lock',meter=(7,8))]
    p.tempo_effects=[TempoEffect(start_id=p.markers[0].id,end_id=p.markers[1].id,end_bpm=F(60))]
    w.reset_project(p);w.generate_maps();wait_job();assert all(c.valid for c in w.candidates)
    original=tmp_path/'original.filmcue';assert w.save_to(original);before=original.read_bytes()
    variation=tmp_path/'variation.filmcue';monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *a:(str(variation),''));w.save_as_action.trigger()
    w.new_manual();w.manual_name.setText('Temporary conflict');w.manual_bpm.setText('90');w.manual_end.set_value(MusicPosition(kind='bar',bar=2));assert w.apply_manual()
    conflict_id=w.manual_id;w.generate_maps();wait_job();assert all(not c.valid for c in w.candidates)
    tracker=ClickTracker();assert tracker.advance(w.candidates[0],w.project.click_settings,F(0),True,True) is None
    # Spotting remains a real independently written output while MIDI is blocked.
    monkeypatch.setattr(QFileDialog,'getExistingDirectory',lambda *a:str(tmp_path));w.spotting_export_button.click();wait_job()
    spotting=next(tmp_path.glob('FilmCue-spotting-*'));assert not list(spotting.glob('*.mid'))
    data=json.loads((spotting/'markers.json').read_text('utf-8'));assert data['markers'][0]['cue_seconds_exact']=='3003/500'
    assert data['markers'][0]['tension']=='Rising' and 'bar' not in data['markers'][0]
    for width in (1440,1120):
        w.resize(width,900);w.tabs.setCurrentIndex(1);QTest.qWait(30);area=w.tabs.currentWidget()
        assert area.widget().width()<=area.viewport().width()
        assert w.grab().save(str(tmp_path/f'blocked-{width}.png'))
    # Navigate the exact conflict, explicitly correct it, then regenerate.
    choices=[w.conflict_selector.itemData(i) for i in range(w.conflict_selector.count())]
    w.conflict_selector.setCurrentIndex(next(i for i,t in enumerate(choices) if t['kind']=='manual' and t['id']==conflict_id));w.conflict_go_button.click()
    assert w.manual_id==conflict_id;w.manual_bpm.setText('120');assert w.apply_manual()
    w.generate_maps();wait_job();assert all(c.valid for c in w.candidates)
    assert w.project.constraints.tolerance_frames==p.constraints.tolerance_frames
    assert tracker.advance(w.candidates[0],w.project.click_settings,F(0),True,True)=='downbeat'
    w.resize(1440,900);QTest.qWait(30);assert w.grab().save(str(tmp_path/'valid-1440.png'))
    w.midi_export_action.trigger();wait_job()
    midi_path=next(tmp_path.glob('FilmCue-*/tempo_map.mid'));midi=mido.MidiFile(midi_path)
    events=list(mido.merge_tracks(midi.tracks))
    assert [(e.numerator,e.denominator) for e in events if e.type=='time_signature']==[(4,4),(7,8)]
    assert sum(e.type=='set_tempo' for e in events)>100
    report=json.loads((midi_path.parent/'markers.json').read_text('utf-8'))
    assert report['max_marker_drift_ms']<=report['marker_precision_bound_ms'] and report['max_effect_boundary_drift_ms']<1
    assert w.save_to(variation);w.reset_project(load_project(variation),variation)
    assert w.candidates[0].valid and selected_candidate(w.project) is not None
    copy_path=tmp_path/'copy.filmcue';monkeypatch.setattr(QFileDialog,'getSaveFileName',lambda *a:(str(copy_path),''));w.save_copy_action.trigger()
    assert selected_candidate(load_project(copy_path)) is not None and w.project_path==variation
    assert original.read_bytes()==before
