import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from fractions import Fraction as F
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt,QPoint,QPointF
from PySide6.QtGui import QFontDatabase,QWheelEvent,QImage,QColor
from PySide6.QtTest import QTest
from filmcue.app import MainWindow
from filmcue.model import Project
from filmcue.solver import Candidate,Segment,MeterChange
from filmcue.widgets import Timeline


@pytest.fixture
def window():
    app=QApplication.instance()
    if app is None:
        app=QApplication([]);app.setStyle('Fusion')
    # The product sets its global style once at startup. Resetting it for every
    # case repolishes unrelated retained widgets from previous test modules.
    # Actual font-dependent screenshots are captured separately with Windows fonts.
    w=MainWindow();w.show();w.add_marker();QTest.qWait(20)
    yield w
    w.dirty=w.editor_dirty=w.settings_dirty=w.manual_dirty=w.effects_dirty=False;w.close()


@pytest.mark.parametrize('field',['priority_combo','table','mood_combo'])
def test_popup_rows_do_not_overlap_before_hover_or_after_resize(window,field):
    c=window.marker_table.cellWidget(0,2) if field=='table' else getattr(window,field)
    c.showPopup();QTest.qWait(10);view=c.view()
    for i in range(min(c.count()-1,10)):
        a=view.visualRect(c.model().index(i,0));b=view.visualRect(c.model().index(i+1,0))
        assert a.bottom()<b.top(),f'{field}: row{i} {a} paints over next row {b}'
    before=[view.visualRect(c.model().index(i,0)) for i in range(min(c.count(),10))]
    QTest.mouseMove(view.viewport(),before[1].center());QTest.qWait(5)
    assert before==[view.visualRect(c.model().index(i,0)) for i in range(len(before))]
    c.hidePopup();font=c.font();font.setPointSize(14);c.setFont(font)
    c.showPopup();QTest.qWait(10)
    for i in range(min(c.count()-1,10)):
        assert view.visualRect(c.model().index(i,0)).bottom()<view.visualRect(c.model().index(i+1,0)).top()
    c.hidePopup()


def mixed_timeline():
    t=Timeline();t.project=Project(frame_count=2400);t.resize(640,145);t.zoom=8;t.musical_ruler=True
    t.candidate=Candidate('Changes',(7,8),[Segment(F(0),F(0),F(100)),Segment(F(6),F(18,5),F(110))],
        meters=[MeterChange(F(0),(7,8)),MeterChange(F(7),(5,8))])
    return t


class Painter:
    def __init__(self):self.labels=[];self.lines=[]
    def setPen(self,*args):pass
    def drawLine(self,*args):self.lines.append(args)
    def drawText(self,rect,text):self.labels.append((rect,text))


def test_meter_transition_is_not_suppressed_by_nearby_tempo_label(window):
    t=mixed_timeline();p=Painter();t._draw_musical_ruler(p)
    assert any('5/8' in text for rect,text in p.labels),p.labels
    transition_x=t.x_at(float(t.candidate.time_at(F(7))*t.project.rate.fps))
    assert any(abs(points[0].x()-transition_x)<.001 for points in p.lines)


def test_ruler_current_meter_tracks_playhead_and_map_replacement(window):
    t=mixed_timeline();t.set_frame(80)
    assert '7/8' in t.playhead_music_label()
    t.grab();old_key=t._ruler_cache_key;t.set_frame(110);t.grab()
    assert '5/8' in t.playhead_music_label() and '110' in t.playhead_music_label()
    assert t._ruler_cache_key==old_key,'Playhead must not rebuild the static ruler'
    t.candidate.meters[-1]=MeterChange(F(7),(3,8));t.grab()
    assert t._ruler_cache_key!=old_key and '3/8' in t.playhead_music_label()


def wheel(t,delta,x):
    e=QWheelEvent(QPointF(x,50),QPointF(x,50),QPoint(),QPoint(0,delta),Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,Qt.ScrollPhase.NoScrollPhase,False)
    QApplication.sendEvent(t,e)


def test_timeline_wheel_zooms_under_cursor_without_seeking_or_moving_hits(window):
    t=window.timeline;t.project.frame_count=2400;t.resize(640,145);t.set_frame(800);t.set_zoom(2)
    x=365;anchor=t.frame_at(x);frame=t.frame;events=[]
    t.seek.connect(lambda f:events.append(f));t.moved.connect(lambda *a:events.append(a))
    wheel(t,120,x)
    assert t.zoom==4 and abs(t.frame_at(x)-anchor)<=1
    assert t.frame==frame and not events and window.zoom.currentText()=='4×'
    wheel(t,-120,x);assert t.zoom==2 and abs(t.frame_at(x)-anchor)<=1


def test_scrollbar_pans_and_stays_synced_to_zoom_and_seek_follow(window):
    w=window;t=w.timeline;t.project.frame_count=2400;t.set_zoom(4);frame=t.frame
    scroll=w.timeline_scroll
    assert scroll.maximum()==1800 and scroll.pageStep()==600
    scroll.setValue(1000);assert t.start==1000 and t.frame==frame
    t.set_frame(2390);assert scroll.value()==t.start==1800
    wheel(t,-120,20);assert t.zoom==2 and 0<=t.start<=1200 and scroll.maximum()==1200
    t.set_zoom(1);assert t.start==0 and scroll.maximum()==0 and not scroll.isEnabled()


def test_wheel_limits_and_small_scenes_keep_visible_range_valid(window):
    t=window.timeline;t.project.frame_count=40;t.set_zoom(1)
    for _ in range(8):wheel(t,120,20)
    assert t.zoom==16 and 0<=t.start<=max(0,40-t.span)
    for _ in range(8):wheel(t,-120,500)
    assert t.zoom==1 and t.start==0 and t.span==40


@pytest.mark.parametrize('with_map',[False,True])
def test_minimum_window_keeps_ruler_scrollbar_and_hit_tools_separate(window,with_map):
    w=window
    if with_map:
        from filmcue.solver import evaluate
        w.candidates=[evaluate(Candidate('Usable',(4,4),[Segment(F(0),F(0),F(120))]),w.project)]
        w.select_candidate(0);w.ruler_mode.setCurrentIndex(1)
    w.resize(1120,760);QTest.qWait(30)
    assert w.timeline.geometry().bottom()<w.timeline_scroll.geometry().top()
    assert w.timeline_scroll.geometry().bottom()<w.search.geometry().top()
    assert w.search.geometry().bottom()<w.marker_table.geometry().top()
    assert w.marker_table.height()>=60
    assert w.video.height()>=90
    assert w.picture_controls_scroll.horizontalScrollBar().maximum()==0


def test_minimum_window_keeps_real_picture_and_all_scoring_controls_usable(window):
    w=window;picture=QImage(640,360,QImage.Format.Format_RGB888);picture.fill(QColor('#446688'))
    w.video.set_image(picture);w.resize(1120,760);QTest.qWait(30)
    rect=w.video.picture_rect()
    assert rect.height()>=100 and rect.width()>=160,rect
    scroll=w.picture_controls_scroll;viewport=scroll.viewport()
    assert scroll.verticalScrollBar().maximum()>0
    for widget in (w.timeline,w.timeline_scroll,w.marker_table):
        scroll.ensureWidgetVisible(widget,0,0);QTest.qWait(5)
        top=widget.mapTo(viewport,QPoint(0,0)).y()
        assert top>=0 and top+widget.height()<=viewport.height(),(widget,top,viewport.height())
    w.toggle_picture_expanded();assert not scroll.isVisible()
    w.toggle_picture_expanded();assert scroll.isVisible()
