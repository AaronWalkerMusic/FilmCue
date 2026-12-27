import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtTest import QTest
from PySide6.QtCore import Qt,QPoint
from filmcue.app import MainWindow,NARRATIVE_DEFAULTS
from filmcue.storage import project_data,from_data

@pytest.fixture
def window():
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.show();QTest.qWait(20)
    yield w
    w.dirty=w.editor_dirty=w.settings_dirty=w.manual_dirty=w.effects_dirty=False
    w.close()

def test_position_lock_blocks_drag_and_move_and_survives_save(window):
    w=window;w.seek_frame(48);w.add_marker();mid=w.selected_id
    w.set_position_lock(mid,True)
    w.move_marker(mid,80)
    assert w.selected_marker().frame==48
    assert not w.position_edit.isEnabled() and not w.marker_tc.isEnabled()
    t=w.timeline;x=round(t.x_at(48))
    QTest.mousePress(t,Qt.MouseButton.LeftButton,pos=QPoint(x,36))
    QTest.mouseMove(t,QPoint(x+80,36));QTest.mouseRelease(t,Qt.MouseButton.LeftButton,pos=QPoint(x+80,36))
    assert w.selected_marker().frame==48
    assert from_data(project_data(w.project)).markers[0].position_locked
    w.set_position_lock(mid,False);w.move_marker(mid,80)
    assert w.selected_marker().frame==80

def test_narrative_palette_and_visible_popup(window):
    w=window;w.add_marker()
    for name in ('mood','intention','tension'):
        assert len(NARRATIVE_DEFAULTS[name])>=20
        c=getattr(w,name+'_combo');c.showPopup();QTest.qWait(20)
        assert c.view().isVisible();c.hidePopup()
    w.intention_combo.setCurrentText('Foreshadow betrayal')
    assert w.set_narrative_color('intention','#12ab34')
    w.tension_combo.setCurrentText('About to fracture')
    assert w.set_narrative_color('tension','#ab1234')
    p=from_data(project_data(w.project))
    assert p.intention_colors['foreshadow betrayal']=='#12ab34'
    assert p.tension_colors['about to fracture']=='#ab1234'

def test_transport_and_tempo_navigation(window):
    w=window
    for f in (20,60,100):w.seek_frame(f);w.add_marker()
    w.seek_frame(45);w.navigate_hit(1);assert w.current_frame==60
    w.navigate_hit(-1);assert w.current_frame==20
    w.jump_timecode.setText(w.project.timecode(85));w.jump_to_timecode();assert w.current_frame==85
    w.open_tempo_settings();assert w.tabs.currentIndex()==2
    w.open_manual();assert w.tabs.currentWidget()==w.manual_tab

def test_scrub_pcm_uses_source_audio():
    from filmcue.scrub import AudioScrubReader
    from filmcue.media import inspect_media
    root=Path(__file__).resolve().parents[1]
    media=root/'demo'/'arrival_24.mp4'
    info=inspect_media(media)
    reader=AudioScrubReader(info)
    try:
        pcm=reader.read(24)
        assert len(pcm)==round(.12*48000)*4
        assert any(pcm)
    finally:reader.close()

def test_musical_ruler_follows_meter_and_tempo_and_clears_stale_map(window):
    from fractions import Fraction as F
    from filmcue.solver import Candidate,Segment,MeterChange
    from filmcue.storage import set_selected_map
    w=window;w.project.frame_count=240
    c=Candidate('Mixed',(4,4),[Segment(F(0),F(0),F(120)),Segment(F(4),F(2),F(90))],meters=[MeterChange(F(0),(4,4)),MeterChange(F(4),(7,8))])
    set_selected_map(w.project,c);w.refresh();w.timeline.resize(1200,140);w.ruler_mode.setCurrentIndex(1)
    class Painter:
        labels=[]
        def setPen(self,*args):pass
        def drawLine(self,*args):pass
        def drawText(self,rect,text):self.labels.append(text)
    painter=Painter();w.timeline._draw_musical_ruler(painter)
    assert '4/4 · 120 BPM' in painter.labels and '7/8 · 90 BPM' in painter.labels
    assert '2 | 1' in painter.labels and '3 | 1' in painter.labels
    w.add_marker()
    assert w.timeline.candidate is None and w.ruler_mode.currentIndex()==0

def test_scrub_cancels_stale_requests_and_respects_mute(window):
    w=window
    class Decoder:
        requests=[]
        def request(self,*args):self.requests.append(args)
    decoder=Decoder();w.scrub_decoder=decoder
    w.scrub_to_frame(48);w.dispatch_scrub();old=w.scrub_token
    assert decoder.requests[-1]==(old,48)
    w.seek_frame(50);w.receive_scrub(old,bytes(100))
    assert w.scrub_buffer is None
    w.mute.setChecked(True);w.scrub_to_frame(60)
    assert not w.scrub_timer.isActive()
    w.scrub_decoder=None

def test_cue_start_action_creates_one_linked_marker_and_honors_lock(window):
    w=window;w.seek_frame(30);w.cue_here()
    starts=[m for m in w.project.markers if m.category=='Cue start']
    assert len(starts)==1 and starts[0].frame==30
    mid=starts[0].id;w.seek_frame(60);w.cue_here()
    assert len(w.project.markers)==1 and w.project.markers[0].id==mid and w.project.markers[0].frame==60
    w.set_position_lock(mid,True);w.seek_frame(80);w.cue_here()
    assert w.project.cue_start==60 and w.project.markers[0].frame==60

def test_meter_policies_required_downbeats_and_odd_meter():
    from fractions import Fraction as F
    from filmcue.model import Project,Marker,Constraints
    from filmcue.solver import solve
    p=Project(frame_count=150,markers=[Marker(frame=48,target='downbeat',locked=True),Marker(frame=90,target='downbeat',locked=True)],constraints=Constraints(min_bpm=F(120),max_bpm=F(120),initial_bpm=F(120),meters=[(4,4),(7,8)],allow_mixed_meter=False,meter_policy='strict'))
    assert all(not c.valid for c in solve(p))
    p.constraints.allow_mixed_meter=True;p.constraints.meter_policy='adaptive'
    assert all(c.valid and len(c.meters)>1 for c in solve(p))
    for m in p.markers:m.locked=False;m.target='beat'
    p.constraints.meter_policy='flexible';p.constraints.prefer_odd_meters=True
    for c in solve(p):
        assert c.valid and any(m.meter==(7,8) for m in c.meters)
        assert all(c.bar_beat(c.beat_at(p.time(m.frame)))[2]==0 for m in p.markers)
    from filmcue.model import ManualOverride
    p.manual_overrides=[ManualOverride(bpm=F(120))]
    for c in solve(p):
        assert c.valid and all(c.bar_beat(c.beat_at(p.time(m.frame)))[2]==0 for m in p.markers)

def test_existing_mixed_project_can_choose_adaptive(window):
    w=window;w.project.constraints.allow_mixed_meter=True;w.load_settings_controls()
    assert w.meter_policy_combo.currentData()=='legacy'
    w.meter_policy_combo.setCurrentIndex(w.meter_policy_combo.findData('adaptive'))
    assert w.apply_settings() and w.project.constraints.meter_policy=='adaptive'
