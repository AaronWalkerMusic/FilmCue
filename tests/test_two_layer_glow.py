"""Owner's two-color contract: separated pixels, saved terms, video-time haze."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication,QPushButton
from PySide6.QtGui import QImage,QColor
from PySide6.QtTest import QTest
from filmcue.app import MainWindow
from filmcue.model import Project,Marker
from filmcue.mood import color_for
from filmcue.storage import project_data,from_data
from filmcue.controls import VisibleComboBox
from filmcue.widgets import VideoView


def test_surface_and_haze_are_separate_and_legacy_layers_never_render():
    app=QApplication.instance() or QApplication([])
    p=Project(markers=[Marker(mood='R',subtext='B',intention='G',tension='Y')],
        mood_colors={'r':'#ff0000'},subtext_colors={'b':'#0000ff'},
        intention_colors={'g':'#00ff00'},tension_colors={'y':'#ffff00'},mood_transition_seconds=0)
    view=VideoView();view.resize(640,420);view.project=p
    source=QImage(400,240,QImage.Format.Format_RGB888);source.fill(QColor('#102030'))
    try:
        view.set_image(source,24);on=view.grab().toImage();rect=view.picture_rect()
        for x,y in ((rect.left()-4,rect.center().y()),(rect.right()+4,rect.center().y()),
                    (rect.center().x(),rect.top()-4),(rect.center().x(),rect.bottom()+4)):
            color=on.pixelColor(round(x),round(y))
            assert color.red()>120 and color.blue()<25 and color.green()<20
        far=on.pixelColor(round(rect.left()-29),round(rect.center().y()))
        assert far.blue()>45 and far.red()<15 and far.green()<20
        assert on.pixelColor(rect.center().toPoint()).name()=='#102030'
        p.intention_colors={'g':'#ffffff'};p.tension_colors={'y':'#ff00ff'};view.project=p
        assert view.grab().toImage()==on
        p.markers[0].mood='';p.markers[0].subtext='';view.project=p
        off=view.grab().toImage()
        assert off.pixelColor(round(rect.left()-29),round(rect.center().y())).name()=='#080f17'
    finally:view.close()


def test_haze_uses_picture_time_and_returns_exactly_on_seek():
    app=QApplication.instance() or QApplication([])
    p=Project(markers=[Marker(subtext='Hidden danger')],mood_transition_seconds=0)
    view=VideoView();view.resize(640,420);view.project=p
    source=QImage(400,240,QImage.Format.Format_RGB888);source.fill(QColor('#102030'))
    try:
        view.set_image(source,24);first=view.grab().toImage()
        QTest.qWait(30);assert view.grab().toImage()==first
        view.set_image(source,240);assert view.grab().toImage()!=first
        view.set_image(source,24);assert view.grab().toImage()==first
    finally:view.close()


def test_curated_subtext_menu_custom_terms_and_old_palettes_survive(tmp_path):
    app=QApplication.instance() or QApplication([])
    w=MainWindow();w.show();w.add_marker()
    try:
        menu=w.subtext_edit
        assert isinstance(menu,VisibleComboBox) and menu.isEditable()
        assert menu.count()>=21
        assert color_for(w.project,'subtext','Hidden danger')=='#c94b63'
        assert color_for(w.project,'subtext','Secret hope')=='#d6b858'
        menu.setCurrentText('Hidden danger');assert w.editor_dirty
        assert w.apply_marker();assert w.selected_marker().subtext=='Hidden danger'
        menu.setCurrentText('A quiet private promise');assert w.set_narrative_color('subtext','#123456')
        w.project.intention_colors={'old intent':'#abc123'};w.project.tension_colors={'old energy':'#cba321'}
        mid=w.selected_id;w.seek_frame(80);w.add_marker()
        assert menu.findText('A quiet private promise')>=0
        w.select_id(mid)
        saved=tmp_path/'two-colors.filmcue';assert w.save_to(saved)
        restored=from_data(project_data(w.project))
        assert restored.intention_colors=={'old intent':'#abc123'}
        assert restored.tension_colors=={'old energy':'#cba321'}
        assert restored.subtext_colors['a quiet private promise']=='#123456'
        assert menu.currentText()=='A quiet private promise'
        assert len([b for b in w.findChildren(QPushButton) if b.text()=='Color…' and b.isVisible()])==2
        menu.showPopup();QTest.qWait(10);assert menu.view().isVisible();menu.hidePopup()
    finally:
        w.dirty=w.editor_dirty=w.settings_dirty=w.manual_dirty=w.effects_dirty=False;w.close()
