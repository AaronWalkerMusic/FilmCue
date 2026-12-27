from PySide6.QtCore import Qt,Signal,QRectF,QPointF,QSize
from PySide6.QtGui import QColor,QPainter,QPen,QFont,QFontMetricsF,QPainterPath,QPicture
from PySide6.QtWidgets import QWidget
from fractions import Fraction as F
from .overlays import paint_cues,cue_events
from .visual_timing import validate_visual_timing
from .mood import MoodTrack,paint_glow

COLORS={'critical':'#ffb56b','high':'#6de2ce','medium':'#81b5ee','low':'#aa9ac8'}

class VideoView(QWidget):
    doubleClicked=Signal()
    def __init__(self):
        super().__init__();self.image=None;self._project=None;self._visual_candidate=None;self._mood_track=None;self.visual_warning='';self.overlay_frame=0;self.setMinimumSize(400,210);self.setFocusPolicy(Qt.FocusPolicy.StrongFocus);self.setAccessibleName('Video and transport shortcut surface')
        self.glow_preview=None;self.glow_preview_label=''

    def mouseDoubleClickEvent(self,event):
        if event.button()==Qt.MouseButton.LeftButton:self.doubleClicked.emit();event.accept()
        else:super().mouseDoubleClickEvent(event)

    def clear_glow_preview(self):
        self.glow_preview=None;self.glow_preview_label='';self.update()
    @property
    def project(self):return self._project
    @project.setter
    def project(self,project):
        # The app assigns its project on every edit and map selection. Validate
        # once here, so video repaint never decodes a saved map per frame.
        self._project=project;self._visual_candidate=None;self._mood_track=MoodTrack(project) if project else None;self.visual_warning=''
        self.clear_glow_preview()
        if project:
            try:self._visual_candidate=validate_visual_timing(project)
            except ValueError as exc:self.visual_warning=str(exc)
        self.update()
    def set_image(self,image,frame=0):self.image=image;self.overlay_frame=frame;self.update()
    def set_preview_candidate(self,candidate):
        """Use the same transient map as guide click without touching saved data."""
        self._visual_candidate=candidate;self.visual_warning=''
        if self.project:
            try:validate_visual_timing(self.project,candidate)
            except ValueError as exc:self.visual_warning=str(exc)
        self.update()
    def picture_rect(self):
        if self.image is None:return QRectF()
        size=self.image.size();size.scale(self.size()-QSize(88,88),Qt.AspectRatioMode.KeepAspectRatio)
        return QRectF((self.width()-size.width())/2,(self.height()-size.height())/2,size.width(),size.height())
    def paintEvent(self,event):
        p=QPainter(self);p.fillRect(self.rect(),QColor('#080f17'))
        if self.image is not None:
            rect=self.picture_rect()
            if self._mood_track:paint_glow(p,QRectF(self.rect()),rect,self.glow_preview if self.glow_preview is not None else self._mood_track.at(self.overlay_frame),seconds=self.project.rate.seconds(self.overlay_frame))
            p.drawImage(rect,self.image)
            if self.project:paint_cues(p,rect,cue_events(self.project,self.overlay_frame,self._visual_candidate,strict=False))
            if self.visual_warning:
                banner=QRectF(8,self.height()-62,self.width()-16,54)
                p.fillRect(banner,QColor('#1b2634'));p.setPen(QColor('#ffd18a'));p.setFont(QFont('Segoe UI',9))
                p.drawText(banner.adjusted(8,4,-8,-4),Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignVCenter|Qt.TextFlag.TextWordWrap,self.visual_warning)
        else:
            p.setPen(QColor('#deebf4'));p.setFont(QFont('Segoe UI',23,QFont.Weight.DemiBold));p.drawText(self.rect().adjusted(24,0,-24,-25),Qt.AlignmentFlag.AlignCenter,'Make room for the story.')
            p.setPen(QColor('#8fa7bb'));p.setFont(QFont('Segoe UI',11));p.drawText(self.rect().adjusted(24,60,-24,0),Qt.AlignmentFlag.AlignCenter,'Open a local scene or explore the included demo.')
        if self.glow_preview_label:
            p.setPen(QColor('#eff8ff'));p.setFont(QFont('Segoe UI',9));p.drawText(self.rect().adjusted(12,0,-12,-3),Qt.AlignmentFlag.AlignBottom|Qt.AlignmentFlag.AlignHCenter,self.glow_preview_label)

class Timeline(QWidget):
    seek=Signal(int);selected=Signal(str);moved=Signal(str,int)
    viewChanged=Signal()
    def __init__(self):
        super().__init__();self.project=None;self.candidate=None;self.musical_ruler=False;self.frame=0;self.zoom=1;self.start=0;self.drag_id=None;self.drag_frame=0;self.scrubbing=False
        self._view_state=None;self._wheel_delta=0
        self.setMinimumHeight(138);self.setMaximumHeight(158);self.setMouseTracking(True);self.setAccessibleName('Spotting timeline; wheel to zoom, click to seek, drag an unlocked marker to move it')
    @property
    def span(self):
        count=self.project.frame_count if self.project else 1440
        return min(count,max(24,int(count/self.zoom)))
    def x_at(self,frame):return 20+(frame-self.start)/self.span*(self.width()-40)
    def frame_at(self,x):return max(0,min(self.project.frame_count-1,round(self.start+(x-20)/(self.width()-40)*self.span)))
    def set_frame(self,frame):
        self.frame=frame
        if frame<self.start or frame>self.start+self.span:self.start=max(0,frame-self.span//4)
        self.set_start(self.start)

    def set_start(self,value):
        count=self.project.frame_count if self.project else 1440
        self.start=max(0,min(max(0,count-self.span),round(value)));self.update()
        state=(self.start,self.span,self.zoom,count)
        if state!=self._view_state:self._view_state=state;self.viewChanged.emit()

    def set_zoom(self,value,anchor_frame=None,anchor_ratio=F(1,3)):
        if anchor_frame is None:anchor_frame=self.frame
        self.zoom=min((1,2,4,8,16),key=lambda z:abs(z-value))
        self.set_start(float(anchor_frame)-float(anchor_ratio)*self.span)
    def paintEvent(self,event):
        p=QPainter(self);p.setRenderHint(QPainter.RenderHint.Antialiasing);p.fillRect(self.rect(),QColor('#101c29'))
        if not self.project:return
        p.setFont(QFont('Segoe UI',8))
        for i in range(0 if self.musical_ruler and self.candidate else 9):
            frame=self.start+round(self.span*i/8);x=self.x_at(frame)
            p.setPen(QColor('#2b3e51'));p.drawLine(QPointF(x,24),QPointF(x,self.height()-14))
            p.setPen(QColor('#8fa8ba'));p.drawText(QRectF(x-30,3,95,18),self.project.timecode(frame))
        if self.musical_ruler and self.candidate:self.paint_musical_ruler(p)
        x=self.x_at(self.project.cue_start);p.fillRect(QRectF(x,25,max(0,self.width()-x-20),self.height()-40),QColor(80,170,150,13))
        for i,m in enumerate(self.project.markers):
            f=self.drag_frame if m.id==self.drag_id else m.frame;x=self.x_at(f)
            if not 15<=x<=self.width()-15:continue
            color=QColor(COLORS[m.priority]);p.setPen(QPen(color,2));p.drawLine(QPointF(x,32),QPointF(x,self.height()-20));p.setBrush(color);p.drawEllipse(QPointF(x,36),4,4)
            p.setPen(color);p.drawText(QRectF(x+6,44+(i%2)*22,140,20),m.label[:18]+(' [L]' if m.position_locked else '')+(' •' if m.locked else ''))
        musical=self.musical_ruler and self.candidate is not None
        bottom=self.height()-(45 if musical else 7)
        x=self.x_at(self.frame);p.setPen(QPen(QColor('#f3f8fc'),2));p.drawLine(QPointF(x,22),QPointF(x,bottom))
        p.setBrush(QColor('#f3f8fc'));p.drawEllipse(QPointF(x,bottom-3),3,3)
        if musical:
            p.fillRect(QRectF(0,self.height()-22,self.width(),22),QColor('#0a1521'))
            p.setPen(QColor('#d9f5ed'));p.drawText(QRectF(20,self.height()-21,self.width()-40,20),self.playhead_music_label())

    def playhead_music_label(self):
        if self.candidate is None or self.project is None:return ''
        if self.frame<self.project.cue_start:return 'At playhead · before cue start'
        c=self.candidate;seconds=self.project.time(self.frame);beat=c.beat_at(seconds)
        meter=c.meter_at(beat);bar,_,offset=c.bar_beat(beat);number=1+offset/F(4,meter[1])
        return f'At playhead · {meter[0]}/{meter[1]} · {float(c.tempo_at(seconds)):.6g} BPM · bar {bar}, beat {float(number):.3f}'

    def paint_musical_ruler(self,p):
        key=(id(self.candidate),id(self.candidate.segments),len(self.candidate.segments),tuple(self.candidate.meters),self.start,self.span,self.width(),self.height(),self.project.cue_start,self.project.rate)
        if getattr(self,'_ruler_cache_key',None)!=key:
            self._ruler_picture=QPicture();record=QPainter(self._ruler_picture);record.setFont(QFont('Segoe UI',8))
            self._draw_musical_ruler(record);record.end();self._ruler_cache_key=key;self._ruler_cached_candidate=self.candidate
        p.drawPicture(0,0,self._ruler_picture)

    def _draw_musical_ruler(self,p):
        c=self.candidate;project=self.project
        end=min(project.frame_count-1,self.start+self.span)
        first=max(self.start,project.cue_start)
        if end<first:return
        start_beat=c.beat_at(project.time(first));end_beat=c.beat_at(project.time(end))
        last_label=-1000
        # Walk each meter section independently; ticks are denominator beats.
        for i,change in enumerate(c.meters):
            section_end=c.meters[i+1].beat if i+1<len(c.meters) else end_beat+1
            lo=max(change.beat,start_beat);hi=min(section_end,end_beat)
            if hi<lo:continue
            unit=F(4,change.meter[1]);bar_length=change.meter[0]*unit
            beat=change.beat+max(0,(lo-change.beat)//bar_length)*bar_length
            # Limit work at extreme zoom-out; show fewer labeled bars.
            bar_stride=max(1,int((hi-lo)/bar_length)//100)
            while beat<=hi:
                seconds=c.time_at(beat);frame=float(seconds*project.rate.fps+project.cue_start);x=self.x_at(frame)
                if self.start<=frame<=end:
                    bar,number,_=c.bar_beat(beat)
                    p.setPen(QColor('#4b7f86'));p.drawLine(QPointF(x,24),QPointF(x,self.height()-43))
                    if x-last_label>=80:
                        p.setPen(QColor('#b6eade'));p.drawText(QRectF(x+3,2,100,20),f'{bar} | {number}');last_label=x
                if bar_stride==1:
                    for n in range(1,change.meter[0]):
                        b=beat+n*unit
                        if b>=hi:break
                        bf=float(c.time_at(b)*project.rate.fps+project.cue_start);bx=self.x_at(bf)
                        if self.start<=bf<=end and self.x_at(float(c.time_at(b+unit)*project.rate.fps+project.cue_start))-bx>=18:
                            p.setPen(QColor('#375161'));p.drawLine(QPointF(bx,26),QPointF(bx,33))
                            if self.x_at(float(c.time_at(b+unit)*project.rate.fps+project.cue_start))-bx>=50:
                                p.setPen(QColor('#8fa8ba'));p.drawText(QRectF(bx+2,3,45,18),f'{n+1}')
                beat+=bar_length*bar_stride
        # Meter transitions own their exact boundary and take priority over tempo
        # annotations. A nearby tempo step must never suppress a changed meter.
        metrics=QFontMetricsF(QFont('Segoe UI',8));occupied=[]
        beats=sorted({start_beat}|{m.beat for m in c.meters if start_beat<m.beat<=end_beat})
        xs=[max(20,self.x_at(float(c.time_at(b)*project.rate.fps+project.cue_start))) for b in beats]
        for i,(beat,x) in enumerate(zip(beats,xs)):
            meter=c.meter_at(beat);tempo=c.tempo_at(c.time_at(beat));compact=f'{meter[0]}/{meter[1]}'
            full=f'{compact} · {float(tempo):g} BPM';available=(xs[i+1] if i+1<len(xs) else self.width()-18)-x-5
            text=full if metrics.horizontalAdvance(full)<=available else compact
            width=metrics.horizontalAdvance(text)+7
            p.setPen(QColor('#9aeee0'))
            if beat!=start_beat:p.drawLine(QPointF(x,24),QPointF(x,self.height()-24))
            # Even extremely dense changes retain their boundary tick. Hover and
            # the playhead strip show the exact meter when a label cannot fit.
            if available>=metrics.horizontalAdvance(compact):
                p.drawText(QRectF(x+3,self.height()-42,width,18),text);occupied.append((x,x+width))
        for segment in c.segments:
            if not start_beat<segment.beat<=end_beat:continue
            x=self.x_at(float(segment.seconds*project.rate.fps+project.cue_start))
            text=f'{float(segment.bpm):g} BPM';width=metrics.horizontalAdvance(text)+7
            if x+width>self.width()-18 or any(x<right+8 and x+width>left-8 for left,right in occupied):continue
            p.setPen(QColor('#77dfc5'));p.drawText(QRectF(x+3,self.height()-42,width,18),text);occupied.append((x,x+width))
    def mousePressEvent(self,event):
        if not self.project or event.button()!=Qt.MouseButton.LeftButton:return
        x=event.position().x();hit=min(self.project.markers,key=lambda m:abs(self.x_at(m.frame)-x),default=None)
        if hit and abs(self.x_at(hit.frame)-x)<9 and event.position().y()>24:
            self.selected.emit(hit.id)
            if not hit.position_locked:self.drag_id=hit.id;self.drag_frame=hit.frame
        else:self.scrubbing=True;self.seek.emit(self.frame_at(x))
    def mouseMoveEvent(self,event):
        if self.drag_id:self.drag_frame=self.frame_at(event.position().x());self.update()
        elif self.scrubbing:self.seek.emit(self.frame_at(event.position().x()))
        elif self.project and self.musical_ruler and self.candidate:
            frame=self.frame_at(event.position().x())
            if frame<self.project.cue_start:self.setToolTip('Before cue start. Wheel to zoom; scrollbar pans the timeline.')
            else:
                seconds=self.project.time(frame);c=self.candidate;beat=c.beat_at(seconds);meter=c.meter_at(beat)
                bar,number,_=c.bar_beat(beat)
                self.setToolTip(f'At pointer: {meter[0]}/{meter[1]} · {float(c.tempo_at(seconds)):.6g} BPM · bar {bar}, beat {number}\nWheel to zoom around the pointer. Use the scrollbar to move through the scene.')
    def mouseReleaseEvent(self,event):
        self.scrubbing=False
        if self.drag_id:
            mid=self.drag_id;self.drag_id=None;self.moved.emit(mid,self.drag_frame);self.update()
    def wheelEvent(self,event):
        if not self.project:event.ignore();return
        delta=event.angleDelta().y()
        if not delta and event.pixelDelta().y():delta=120 if event.pixelDelta().y()>0 else -120
        self._wheel_delta+=delta;steps=int(self._wheel_delta/120)
        if not steps:event.accept();return
        self._wheel_delta-=steps*120
        levels=(1,2,4,8,16);index=levels.index(self.zoom)
        ratio=max(0,min(1,(event.position().x()-20)/max(1,self.width()-40)))
        anchor=self.start+ratio*self.span
        self.set_zoom(levels[max(0,min(4,index+steps))],anchor_frame=anchor,anchor_ratio=ratio)
        event.accept()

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

