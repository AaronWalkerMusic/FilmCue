from PySide6.QtCore import Qt,Signal,QRectF,QPointF,QSize
from PySide6.QtGui import QColor,QPainter,QPen,QFont,QPainterPath
from PySide6.QtWidgets import QWidget
from fractions import Fraction as F
from .overlays import paint_cues,cue_events
from .visual_timing import validate_visual_timing
from .mood import MoodTrack,paint_glow

COLORS={'critical':'#ffb56b','high':'#6de2ce','medium':'#81b5ee','low':'#aa9ac8'}

class VideoView(QWidget):
    def __init__(self):
        super().__init__();self.image=None;self._project=None;self._visual_candidate=None;self._mood_track=None;self.visual_warning='';self.overlay_frame=0;self.setMinimumSize(400,210);self.setFocusPolicy(Qt.FocusPolicy.StrongFocus);self.setAccessibleName('Video and transport shortcut surface')
    @property
    def project(self):return self._project
    @project.setter
    def project(self,project):
        # The app assigns its project on every edit and map selection. Validate
        # once here, so video repaint never decodes a saved map per frame.
        self._project=project;self._visual_candidate=None;self._mood_track=MoodTrack(project) if project else None;self.visual_warning=''
        if project:
            try:self._visual_candidate=validate_visual_timing(project)
            except ValueError as exc:self.visual_warning=str(exc)
        self.update()
    def set_image(self,image,frame=0):self.image=image;self.overlay_frame=frame;self.update()
    def picture_rect(self):
        if self.image is None:return QRectF()
        size=self.image.size();size.scale(self.size()-QSize(48,48),Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF((self.width()-size.width())/2,(self.height()-size.height())/2,size.width(),size.height())
    def paintEvent(self,event):
        p=QPainter(self);p.fillRect(self.rect(),QColor('#080f17'))
        if self.image is not None:
            rect=self.picture_rect()
            if self._mood_track:paint_glow(p,QRectF(self.rect()),rect,self._mood_track.at(self.overlay_frame))
            p.drawImage(rect,self.image)
            if self.project:paint_cues(p,rect,cue_events(self.project,self.overlay_frame,self._visual_candidate,strict=False))
            if self.visual_warning:
                banner=QRectF(8,self.height()-62,self.width()-16,54)
                p.fillRect(banner,QColor('#1b2634'));p.setPen(QColor('#ffd18a'));p.setFont(QFont('Segoe UI',9))
                p.drawText(banner.adjusted(8,4,-8,-4),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter|Qt.TextFlag.TextWordWrap,self.visual_warning)
        else:
            p.setPen(QColor('#deebf4'));p.setFont(QFont('Segoe UI',23,QFont.Weight.DemiBold));p.drawText(self.rect().adjusted(24,0,-24,-25),Qt.AlignmentFlag.AlignCenter,'Make room for the story.')
            p.setPen(QColor('#8fa7bb'));p.setFont(QFont('Segoe UI',11));p.drawText(self.rect().adjusted(24,60,-24,0),Qt.AlignmentFlag.AlignCenter,'Open a local scene or explore the included demo.')

class Timeline(QWidget):
    seek=Signal(int);selected=Signal(str);moved=Signal(str,int)
    def __init__(self):
        super().__init__();self.project=None;self.frame=0;self.zoom=1;self.start=0;self.drag_id=None;self.drag_frame=0;self.scrubbing=False
        self.setMinimumHeight(115);self.setMaximumHeight(145);self.setMouseTracking(True);self.setAccessibleName('Spotting timeline; click to seek, drag a marker to move it')
    @property
    def span(self):return max(24,int((self.project.frame_count if self.project else 1440)/self.zoom))
    def x_at(self,frame):return 20+(frame-self.start)/self.span*(self.width()-40)
    def frame_at(self,x):return max(0,min(self.project.frame_count-1,round(self.start+(x-20)/(self.width()-40)*self.span)))
    def set_frame(self,frame):
        self.frame=frame
        if frame<self.start or frame>self.start+self.span:self.start=max(0,frame-self.span//4)
        self.update()
    def set_zoom(self,value):
        self.zoom=value;self.start=max(0,self.frame-self.span//3);self.update()
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.fillRect(self.rect(),QColor('#101c29'))
        if not self.project:return
        p.setFont(QFont('Segoe UI',8))
        for i in range(9):
            frame=self.start+round(self.span*i/8);x=self.x_at(frame)
            p.setPen(QColor('#2b3e51'));p.drawLine(QPointF(x,24),QPointF(x,self.height()-14))
            p.setPen(QColor('#8fa8ba'));p.drawText(QRectF(x-30,3,95,18),self.project.timecode(frame))
        x=self.x_at(self.project.cue_start);p.fillRect(QRectF(x,25,max(0,self.width()-x-20),self.height()-40),QColor(80,170,150,13))
        for i,m in enumerate(self.project.markers):
            f=self.drag_frame if m.id==self.drag_id else m.frame;x=self.x_at(f)
            if not 15<=x<=self.width()-15:continue
            color=QColor(COLORS[m.priority]);p.setPen(QPen(color,2));p.drawLine(QPointF(x,32),QPointF(x,self.height()-20));p.setBrush(color);p.drawEllipse(QPointF(x,36),4,4)
            p.setPen(color);p.drawText(QRectF(x+6,44+(i%2)*22,120,20),m.label[:18]+(' •' if m.locked else ''))
        x=self.x_at(self.frame);p.setPen(QPen(QColor('#f3f8fc'),2));p.drawLine(QPointF(x,22),QPointF(x,self.height()-7))
        p.setBrush(QColor('#f3f8fc'));p.drawEllipse(QPointF(x,self.height()-10),3,3)
    def mousePressEvent(self,event):
        if not self.project or event.button()!=Qt.MouseButton.LeftButton:return
        x=event.position().x();hit=min(self.project.markers,key=lambda m:abs(self.x_at(m.frame)-x),default=None)
        if hit and abs(self.x_at(hit.frame)-x)<9 and event.position().y()>24:
            self.drag_id=hit.id;self.drag_frame=hit.frame;self.selected.emit(hit.id)
        else:self.scrubbing=True;self.seek.emit(self.frame_at(x))
    def mouseMoveEvent(self,event):
        if self.drag_id:self.drag_frame=self.frame_at(event.position().x());self.update()
        elif self.scrubbing:self.seek.emit(self.frame_at(event.position().x()))
    def mouseReleaseEvent(self,event):
        self.scrubbing=False
        if self.drag_id:
            mid=self.drag_id;self.drag_id=None;self.moved.emit(mid,self.drag_frame);self.update()
    def wheelEvent(self,event):
        if self.project:
            self.start=max(0,min(self.project.frame_count-self.span,self.start-int(event.angleDelta().y()/120*self.span/8)));self.update()

class TempoPlot(QWidget):
    def __init__(self):
        super().__init__();self.candidate=None;self.project=None;self.setMinimumHeight(145);self.setAccessibleName('Tempo curve preview')
    def paintEvent(self,event):
        p=QPainter(self);p.fillRect(self.rect(),QColor('#0c1722'));p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.candidate or not self.project:
            p.setPen(QColor('#8fa7bb'));p.drawText(self.rect(),Qt.AlignmentFlag.AlignCenter,'Generate maps to compare the shape.');return
        c=self.candidate;pr=self.project;duration=max(.01,float(pr.time(pr.frame_count-1)))
        tempos=[float(segment.bpm) for segment in c.segments]
        lo=min(float(pr.constraints.min_bpm),*tempos);hi=max(float(pr.constraints.max_bpm),*tempos);scale=max(1,hi-lo)
        x=lambda t:38+float(t)/duration*(self.width()-48)
        y=lambda bpm:self.height()-24-(float(bpm)-lo)/scale*(self.height()-45)
        p.setFont(QFont('Segoe UI',8))
        for bpm in [lo,(lo+hi)/2,hi]:
            p.setPen(QColor('#2c4152'));p.drawLine(QPointF(35,y(bpm)),QPointF(self.width()-10,y(bpm)));p.setPen(QColor('#91a8bb'));p.drawText(QRectF(0,y(bpm)-9,33,18),f'{bpm:g}')
        p.setPen(QPen(QColor('#67dfc5'),2.5));path=QPainterPath();path.moveTo(x(0),y(c.segments[0].bpm))
        for s in c.segments[1:]:path.lineTo(x(s.seconds),path.currentPosition().y());path.lineTo(x(s.seconds),y(s.bpm))
        path.lineTo(x(duration),path.currentPosition().y());p.drawPath(path)
        p.setPen(QColor('#91a8bb'));p.drawText(QRectF(38,self.height()-21,self.width()-48,20),'Cue start                                      Scene end')
