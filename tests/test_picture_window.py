import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QColor
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from filmcue.app import MainWindow
from filmcue.model import Project,Marker
from filmcue.widgets import VideoView

@pytest.fixture
def window():
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.show();QTest.qWait(20)
    yield w
    w.dirty=w.editor_dirty=w.settings_dirty=w.manual_dirty=w.effects_dirty=False
    w.close()

def test_surface_color_stays_prominent_on_every_edge_without_tinting_image():
    app=QApplication.instance() or QApplication([])
    p=Project(markers=[Marker(mood='Red',subtext='Blue')],mood_colors={'red':'#ff0000'},subtext_colors={'blue':'#0000ff'},mood_transition_seconds=0)
    view=VideoView();view.resize(600,400);view.project=p
    image=QImage(400,240,QImage.Format.Format_RGB888);image.fill(QColor('#102030'));view.set_image(image)
    rendered=view.grab().toImage();rect=view.picture_rect()
    for x,y in [(rect.left()-4,rect.center().y()),(rect.right()+4,rect.center().y()),(rect.center().x(),rect.top()-4),(rect.center().x(),rect.bottom()+4)]:
        color=rendered.pixelColor(round(x),round(y))
        assert color.red()>120 and color.blue()<25
    assert rendered.pixelColor(rect.center().toPoint()).name()=='#102030'
    view.close()

def test_popout_keeps_same_picture_and_returns_on_close(window):
    w=window;original=w.video;w.seek_frame(42);w.pop_out_picture()
    popup=w.picture_window
    assert popup.isVisible() and original.window()==popup
    assert w.current_frame==42
    w.step_frame(1);assert w.current_frame==43
    popup.close();QTest.qWait(20)
    assert not popup.isVisible() and w.video is original and original.window()==w
    assert w.current_frame==43

def test_expansion_fullscreen_and_owner_close(window):
    w=window;w.toggle_picture_expanded()
    assert not w.picture_controls.isVisible() and not w.editor_side.isVisible()
    w.toggle_picture_expanded();assert w.picture_controls.isVisible() and w.editor_side.isVisible()
    w.pop_out_picture();popup=w.picture_window;popup.toggle_fullscreen();assert popup.isFullScreen()
    QTest.keyClick(popup,Qt.Key.Key_Escape);assert not popup.isFullScreen()
    w.close();assert not popup.isVisible()

def test_selected_color_preview_is_explicit_and_clears_on_seek(window):
    w=window;w.seek_frame(24);w.add_marker();w.mood_combo.setCurrentText('Red');w.subtext_edit.setCurrentText('Blue');w.editor_dirty=True;w.apply_marker()
    w.preview_mood_colors()
    assert w.video.glow_preview is not None and w.video.glow_preview_label
    assert w.current_frame==24
    w.seek_frame(25);assert w.video.glow_preview is None

def test_two_layers_follow_order_and_master_switch():
    app=QApplication.instance() or QApplication([])
    p=Project(markers=[Marker(mood='R',subtext='G',intention='B',tension='Y')],mood_colors={'r':'#ff0000'},subtext_colors={'g':'#00ff00'},intention_colors={'b':'#0000ff'},tension_colors={'y':'#ffff00'},mood_transition_seconds=0)
    view=VideoView();view.resize(640,420);view.project=p
    picture=QImage(400,240,QImage.Format.Format_RGB888);picture.fill(QColor('#102030'));view.set_image(picture)
    pixels=view.grab().toImage();rect=view.picture_rect()
    colors=[pixels.pixelColor(round(rect.left()-d),round(rect.center().y())) for d in (3,29)]
    assert colors[0].red()>colors[0].green()+30
    assert colors[1].green()>max(colors[1].red(),colors[1].blue())+30
    p.mood_glow=False;view.project=p
    off=view.grab().toImage()
    assert all(off.pixelColor(round(rect.left()-d),round(rect.center().y())).name()=='#080f17' for d in (3,29))
    view.close()

def test_popup_receives_new_frames_and_project_colors(window):
    from filmcue.mood import marker_glow
    w=window;w.add_marker();w.pop_out_picture()
    picture=QImage(160,90,QImage.Format.Format_RGB888);picture.fill(QColor('#102030'))
    w.decoded(w.current_frame,picture)
    assert w.video.image==picture
    w.subtext_edit.setCurrentText('Secret hope');assert w.set_narrative_color('subtext','#00ff00')
    assert w.video.glow_preview.subtext==(0,1,0,1)
    w.mood_glow_check.setChecked(False)
    assert w.video.glow_preview is None and marker_glow(w.project,w.selected_marker()).subtext==(0,0,0,0)

def test_project_shortcuts_work_while_picture_window_is_active(window):
    from PySide6.QtGui import QAction
    w=window;calls=[]
    save=next(a for a in w.findChildren(QAction) if a.shortcut().toString()=='Ctrl+S')
    save.triggered.disconnect();save.triggered.connect(lambda:calls.append('save'))
    w.pop_out_picture();w.picture_window.activateWindow();w.video.setFocus();QTest.qWait(30)
    QTest.keyClick(w.video,Qt.Key.Key_S,Qt.KeyboardModifier.ControlModifier)
    assert calls==['save']
    QTest.keyClick(w.video,Qt.Key.Key_M,Qt.KeyboardModifier.ControlModifier)
    assert len(w.project.markers)==1
