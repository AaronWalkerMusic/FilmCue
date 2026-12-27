import copy
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from fractions import Fraction as F
import mido
import pytest
from PySide6.QtWidgets import QApplication
from filmcue.app import MainWindow
from filmcue.daw_ui import DawTransferDialog, MidiImportDialog
from filmcue.model import Marker
from filmcue.solver import Candidate, Segment, evaluate
from filmcue.storage import project_data, selected_candidate, save_project, load_project
from filmcue.midi_import import preview_midi_map


@pytest.fixture
def window():
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.project.frame_count=240
    a=Candidate('Selected',(4,4),[Segment(F(0),F(0),F(120))])
    b=Candidate('Audition',(4,4),[Segment(F(0),F(0),F(90))])
    for c in (a,b):evaluate(c,w.project)
    w.candidates=[a,b];w.select_candidate(0)
    yield w
    w.media=None;w.dirty=w.editor_dirty=w.settings_dirty=w.manual_dirty=w.effects_dirty=False;w.close()


def incoming(tmp_path,tempo=1000000):
    path=tmp_path/'daw.mid';m=mido.MidiFile(type=0)
    m.tracks.append(mido.MidiTrack([mido.MetaMessage('set_tempo',tempo=tempo),mido.MetaMessage('time_signature',numerator=4,denominator=4)]));m.save(path)
    return path


def test_transfer_uses_committed_map_and_dispatches_target(window,monkeypatch):
    w=window;w.media=object();monkeypatch.setattr(w,'play_from_frame',lambda frame:None)
    assert w.start_audition(1,0,96)
    sent=[];monkeypatch.setattr(w,'export_midi',lambda target:sent.append(target))
    dialog=DawTransferDialog(w)
    assert dialog.candidate.segments[0].bpm==120
    assert dialog.plan['native_time_lock_applied'] is False
    dialog.target.setCurrentIndex(dialog.target.findData('cubase'));dialog.export_button.click()
    assert sent==['cubase'];dialog.close()


def test_import_apply_is_undoable_persistent_and_keeps_picture_hits(window,tmp_path):
    w=window;w.project.markers=[Marker(frame=37,label='Picture',position_locked=True)]
    w.changed();c=Candidate('Before',(4,4),[Segment(F(0),F(0),F(120))]);evaluate(c,w.project);w.candidates=[c];w.select_candidate(0)
    before=copy.deepcopy(project_data(w.project));preview=preview_midi_map(incoming(tmp_path),w.project)
    assert w.apply_returned_map(preview)
    assert selected_candidate(w.project).segments[0].bpm==60
    assert w.project.markers[0].frame==37 and w.project.markers[0].position_locked
    path=tmp_path/'saved.filmcue';save_project(w.project,path)
    assert selected_candidate(load_project(path)).segments[0].bpm==60
    w.undo();assert project_data(w.project)==before


def test_invalid_or_stale_import_cannot_replace_selected_map(window,tmp_path):
    w=window;w.project.markers=[Marker(frame=12,locked=True,target='downbeat')]
    preview=preview_midi_map(incoming(tmp_path),w.project);before=project_data(w.project)
    dialog=MidiImportDialog(w,preview)
    assert not dialog.apply_button.isEnabled()
    assert not w.apply_returned_map(preview) and project_data(w.project)==before
    dialog.close();w.project.markers=[]
    preview=preview_midi_map(incoming(tmp_path),w.project);w.project.cue_start=1;before=project_data(w.project)
    assert not w.apply_returned_map(preview) and project_data(w.project)==before


def test_cancelled_chooser_does_not_change_project(window,monkeypatch):
    from filmcue import daw_ui
    before=project_data(window.project)
    monkeypatch.setattr(daw_ui.QFileDialog,'getOpenFileName',lambda *a,**k:('',''))
    window.open_midi_import();assert project_data(window.project)==before


def test_open_transfer_cancels_audition(window,monkeypatch):
    from filmcue import daw_ui
    w=window;w.media=object();monkeypatch.setattr(w,'play_from_frame',lambda frame:None)
    assert w.start_audition(1,0,96)
    monkeypatch.setattr(daw_ui.DawTransferDialog,'exec',lambda self:0)
    w.open_daw_transfer();assert w.playback_candidate().segments[0].bpm==120
