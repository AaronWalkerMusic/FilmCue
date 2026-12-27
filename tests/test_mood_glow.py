"""Narrative surround timing and rendered-pixel checks, without native UI."""
import os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from fractions import Fraction as F
import pytest
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QColor,QImage
from filmcue.model import Project,Marker
from filmcue.widgets import VideoView


def test_frame_driven_colors_seek_rewind_and_interrupted_fade_continuously():
    from filmcue.mood import glow_at
    project=Project(markers=[Marker(frame=24,mood='Red'),Marker(frame=36,mood='Blue')],
        mood_colors={'red':'#ff0000','blue':'#0000ff'})
    assert glow_at(project,23).mood==(0,0,0,0)
    assert glow_at(project,24).mood==(0,0,0,0)
    assert glow_at(project,36).mood==(F(1,2),0,0,F(1,2))
    assert glow_at(project,48).mood==(F(1,4),0,F(1,2),F(3,4))
    assert glow_at(project,60).mood==(0,0,1,1)
    # No wall-clock state survives seeking backwards or repeated requests.
    assert glow_at(project,36).mood==(F(1,2),0,0,F(1,2))


def test_blank_layers_fade_to_transparent_independently_and_zero_is_instant():
    from filmcue.mood import glow_at
    project=Project(markers=[Marker(frame=0,mood='Red',subtext='Blue'),Marker(frame=48,mood='Red')],
        mood_colors={'red':'#ff0000'},subtext_colors={'blue':'#0000ff'})
    state=glow_at(project,60)
    assert state.mood==(1,0,0,1) and state.subtext==(0,0,F(1,2),F(1,2))
    assert glow_at(project,72).subtext==(0,0,0,0)
    project.mood_transition_seconds=F(0)
    assert glow_at(project,0).mood==(1,0,0,1)
    assert glow_at(project,48).subtext==(0,0,0,0)
    project.mood_glow=False
    assert glow_at(project,60).mood==(0,0,0,0)


def test_coincident_hits_use_priority_then_last_marker_and_fractional_fps():
    from filmcue.mood import glow_at
    from filmcue.timing import Rate
    project=Project(rate=Rate(24000,1001),markers=[
        Marker(frame=0,mood='Red',priority='high'),
        Marker(frame=0,mood='Green',priority='critical'),
        Marker(frame=0,mood='Blue',priority='critical'),
        Marker(frame=0,mood='Red',priority='low')],mood_transition_seconds=F(1001,1000),
        mood_colors={'red':'#ff0000','green':'#00ff00','blue':'#0000ff'})
    assert glow_at(project,12).mood==(0,0,F(1,2),F(1,2))
    assert glow_at(project,24).mood==(0,0,1,1)


def test_custom_palette_keys_and_fallback_colors_are_stable():
    from filmcue.mood import color_for
    project=Project(mood_colors={'quiet dread':'#123456'})
    assert color_for(project,'mood','  QUIET DREAD  ')=='#123456'
    assert color_for(project,'mood','') is None
    first=color_for(project,'subtext','A hidden motive')
    assert first==color_for(Project(),'subtext',' a HIDDEN motive ')
    assert len(first)==7 and first.startswith('#')
    assert len({color_for(project,'mood',name) for name in ('Warmth','Fear','Grief','Joy','Wonder','Unease')})==6


def test_diffuse_dual_surround_never_tints_picture_or_moves_punch_timing():
    app=QApplication.instance() or QApplication([])
    image=QImage(400,240,QImage.Format.Format_RGB888);image.fill(QColor('#102030'))
    marker=Marker(frame=24,mood='Red',subtext='Blue',punch=True,cue_color='#00ff00',punch_size=25)
    project=Project(markers=[marker],mood_colors={'red':'#ff0000'},subtext_colors={'blue':'#0000ff'},mood_transition_seconds=0)
    view=VideoView();view.resize(480,320);view.project=project;view.set_image(image,24)
    try:
        rect=view.picture_rect()
        on=view.grab().toImage()
        view.set_image(image,25);after=view.grab().toImage()
        center=rect.center().toPoint()
        assert on.pixelColor(center).green()>230
        assert after.pixelColor(center).name()=='#102030'
        assert after.pixelColor(rect.left()+12,rect.top()+12).name()=='#102030'
        # Surface is the inner layer on both sides; subtext is the next layer.
        left=after.pixelColor(rect.left()-4,rect.center().y())
        right=after.pixelColor(rect.right()+4,rect.center().y())
        assert left.red()>left.blue()+20 and right.red()>right.blue()+20
        subtext=after.pixelColor(rect.right()+29,rect.center().y())
        assert subtext.blue()>subtext.red()+20
        # The color falls away into the surround instead of forming a flat rim.
        farther=after.pixelColor(rect.left()-15,rect.center().y())
        assert left.red()>farther.red()
        assert view.picture_rect()==rect
        project.mood_glow=False;view.project=project
        off=view.grab().toImage()
        assert off.pixelColor(rect.left()-4,rect.center().y()).name()=='#080f17'
        assert off.pixelColor(center).name()=='#102030'
    finally:view.close()


def test_fading_subtext_clears_its_region_without_moving_the_surface_color():
    app=QApplication.instance() or QApplication([])
    image=QImage(400,240,QImage.Format.Format_RGB888);image.fill(QColor('#102030'))
    project=Project(markers=[Marker(frame=0,mood='Red',subtext='Blue',intention='',tension=''),Marker(frame=48,mood='Red',intention='',tension='')],
        mood_colors={'red':'#ff0000'},subtext_colors={'blue':'#0000ff'})
    view=VideoView();view.resize(480,320);view.project=project
    try:
        view.set_image(image,72);rect=view.picture_rect();done=view.grab().toImage()
        left=done.pixelColor(rect.left()-4,rect.center().y());right=done.pixelColor(rect.right()+4,rect.center().y())
        assert left.red()>left.blue()+20 and right.red()>right.blue()+20
        right=done.pixelColor(rect.right()+29,rect.center().y())
        view.set_image(image,48);start=view.grab().toImage().pixelColor(rect.right()+29,rect.center().y())
        view.set_image(image,60);middle=view.grab().toImage().pixelColor(rect.right()+29,rect.center().y())
        assert start.blue()>start.red()+20
        assert start.red()<=8 and right.red()==8
        assert middle.red()<=8
        assert start.blue()>middle.blue()>right.blue()
    finally:view.close()


def test_mood_surround_does_not_change_cue_video_image():
    from filmcue.overlays import render_image
    image=QImage(160,90,QImage.Format.Format_RGB888);image.fill(QColor('#204050'))
    project=Project(markers=[Marker(frame=24,mood='Red',subtext='Blue',punch=True)],
        mood_colors={'red':'#ff0000'},subtext_colors={'blue':'#0000ff'})
    with_glow=render_image(image,project,24)
    project.mood_glow=False;project.mood_transition_seconds=0
    assert render_image(image,project,24)==with_glow
