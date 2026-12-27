"""Wide map inspection and transient A/B playback; committed exports stay separate."""
from dataclasses import dataclass
from fractions import Fraction as F
from PySide6.QtCore import Qt, QTimer, Signal, QPointF, QRectF
from PySide6.QtGui import QColor, QPainter, QPen, QPainterPath, QFont, QPixmap
from PySide6.QtWidgets import (QDialog, QWidget, QVBoxLayout, QHBoxLayout, QLabel,
    QPushButton, QSpinBox, QScrollArea, QSplitter, QTableWidget,
    QTableWidgetItem, QHeaderView, QAbstractItemView)
from .controls import VisibleComboBox as QComboBox
from .storage import musical_signature, selected_candidate
from .solver import evaluate, validate_map
from .model import marker_timing_window, hit_within_window


def map_identity(candidate):
    return (tuple((s.seconds, s.bpm) for s in candidate.segments),
            tuple((m.beat, m.meter) for m in candidate.meters))


@dataclass
class Audition:
    candidate: object
    start: int
    end: int  # exclusive picture-frame endpoint
    generation: int
    revision: int
    signature: str
    pending: bool = False


class MapLanes(QWidget):
    regionClicked = Signal(object, int)
    hitClicked = Signal(str)
    seek = Signal(int)

    def __init__(self, owner):
        super().__init__(); self.owner=owner; self.a=None; self.b=None
        self._static_key=None;self._static_image=None
        self.setMinimumSize(1000, 365); self.setMouseTracking(True)
        self.setAccessibleName('Aligned tempo, meter and picture hit lanes; click a region to edit its exact boundaries')

    def x_at(self, frame):
        return 100 + float(frame) / max(1, self.owner.project.frame_count-1) * (self.width()-124)

    def frame_at(self, x):
        return max(0, min(self.owner.project.frame_count-1,
            round((x-100)/max(1,self.width()-124)*(self.owner.project.frame_count-1))))

    def paintEvent(self, event):
        pr=self.owner.project;ratio=self.devicePixelRatioF()
        key=(id(self.a),id(self.b),self.width(),self.height(),ratio,pr.frame_count,pr.cue_start,
             pr.rate,pr.source_start,tuple((m.frame,m.label,m.locked) for m in pr.markers))
        if key!=self._static_key:
            self._static_image=QPixmap(round(self.width()*ratio),round(self.height()*ratio));self._static_image.setDevicePixelRatio(ratio)
            static=QPainter(self._static_image);static.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.draw_static(static);static.end();self._static_key=key
        p=QPainter(self);p.drawPixmap(0,0,self._static_image);p.setFont(QFont('Segoe UI',9))
        x=self.x_at(self.owner.current_frame);p.setPen(QPen(QColor('#f4f8fc'),1.5));p.drawLine(QPointF(x,38),QPointF(x,339))
        c=self.owner.playback_candidate()
        if c and self.owner.current_frame>=pr.cue_start:
            beat=c.beat_at(pr.time(self.owner.current_frame));bar,_,offset=c.bar_beat(beat)
            text=f'Playhead   {pr.timecode(self.owner.current_frame)}   ·   bar {bar}, beat {float(1+offset/F(4,c.meter_at(beat)[1])):.3f}'
        else:text=f'Playhead   {pr.timecode(self.owner.current_frame)}   ·   frame {self.owner.current_frame}'
        p.setPen(QColor('#c1d4e3'));p.drawText(QRectF(100,342,self.width()-120,22),text)

    def draw_static(self,p):
        p.fillRect(self.rect(), QColor('#0b1724'));pr=self.owner.project
        p.setFont(QFont('Segoe UI', 9))
        for y, text in ((35,'TEMPO'), (226,'METER A'), (260,'METER B'), (303,'HITS')):
            p.setPen(QColor('#91a9bd')); p.drawText(QRectF(12,y,80,22), text)
        for i in range(9):
            frame=round((pr.frame_count-1)*i/8); x=self.x_at(frame)
            p.setPen(QColor('#213448')); p.drawLine(QPointF(x,43),QPointF(x,336))
            p.setPen(QColor('#a7bfd0')); p.drawText(QRectF(x-46,5,100,20),pr.timecode(frame))
        candidates=[c for c in (self.a,self.b) if c]
        if candidates:
            bpms=[float(s.bpm) for c in candidates for s in c.segments]
            low=min(bpms)-5; high=max(bpms)+5
            y=lambda bpm:203-(float(bpm)-low)/max(1,high-low)*136
            for bpm in (low,(low+high)/2,high):
                p.setPen(QColor('#273d50'));p.drawLine(QPointF(100,y(bpm)),QPointF(self.width()-24,y(bpm)))
                p.setPen(QColor('#809aad'));p.drawText(QRectF(15,y(bpm)-9,76,18),f'{bpm:.1f} BPM')
            for c,color,dashed,lane in ((self.a,'#70e3c9',False,223),(self.b,'#ffbb85',True,257)):
                if not c:continue
                pen=QPen(QColor(color),2.5)
                if dashed:pen.setStyle(Qt.PenStyle.DashLine)
                p.setPen(pen);path=QPainterPath();path.moveTo(self.x_at(pr.cue_start),y(c.segments[0].bpm))
                last_label=-1000
                for s in c.segments:
                    frame=pr.cue_start+s.seconds*pr.rate.fps
                    if frame>pr.frame_count:break
                    x=self.x_at(frame);path.lineTo(x,path.currentPosition().y());path.lineTo(x,y(s.bpm))
                    if x-last_label>125:
                        other=self.b if c is self.a else self.a
                        above=other is None or s.bpm>other.tempo_at(s.seconds) or (s.bpm==other.tempo_at(s.seconds) and not dashed)
                        p.drawText(QRectF(x+5,y(s.bpm)+(-23 if above else 5),120,20),f'{float(s.bpm):.4g} BPM')
                        last_label=x
                path.lineTo(self.x_at(pr.frame_count-1),path.currentPosition().y());p.drawPath(path)
                for n,m in enumerate(c.meters):
                    start=self.x_at(pr.cue_start+c.time_at(m.beat)*pr.rate.fps)
                    end=self.x_at(pr.cue_start+c.time_at(c.meters[n+1].beat)*pr.rate.fps) if n+1<len(c.meters) else self.width()-24
                    if start>self.width()-24:break
                    p.fillRect(QRectF(start,lane,max(1,end-start-2),29),QColor('#204337' if not dashed else '#493a30'))
                    p.setPen(QColor(color));p.drawText(QRectF(start+7,lane+4,max(0,end-start-8),22),f'{m.meter[0]}/{m.meter[1]}')
        else:
            p.setPen(QColor('#adc1d1'));p.drawText(QRectF(100,85,self.width()-130,80),Qt.AlignmentFlag.AlignCenter,'Generate a valid tempo map to inspect and compare.')
        for i,m in enumerate(sorted(pr.markers,key=lambda m:m.frame)):
            x=self.x_at(m.frame);color=QColor('#ffc08a' if m.locked else '#91c5ee')
            p.setPen(QPen(color,1));p.drawLine(QPointF(x,293),QPointF(x,336));p.setBrush(color);p.drawEllipse(QPointF(x,298),4,4)
            p.drawText(QRectF(x+7,293+(i%2)*20,150,20),m.label[:23])

    def mousePressEvent(self,event):
        if event.button()!=Qt.MouseButton.LeftButton:return
        x=event.position().x();y=event.position().y();frame=self.frame_at(x)
        if x<100:return
        if 289<=y<=337:
            hit=min(self.owner.project.markers,key=lambda m:abs(self.x_at(m.frame)-x),default=None)
            if hit and abs(self.x_at(hit.frame)-x)<12:self.hitClicked.emit(hit.id);return
        if 45<=y<289:
            candidate=self.b if y>=255 else self.a
            if candidate:self.regionClicked.emit(candidate,frame)
        else:self.seek.emit(frame)


class WorkbenchDialog(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.setWindowTitle('Tempo workbench — compare, audition, edit')
        self.setMinimumSize(1000,720);self.resize(1380,890);self.setSizeGripEnabled(True)
        box=QVBoxLayout(self);box.setContentsMargins(20,16,20,16);box.setSpacing(10)
        row=QHBoxLayout();title=QLabel('TEMPO WORKBENCH');title.setStyleSheet('font-size:19pt;font-weight:650;color:#eff8ff;');row.addWidget(title);row.addStretch()
        self.committed=QLabel();row.addWidget(self.committed);box.addLayout(row)
        hint=QLabel('Compare timing against fixed picture hits. Click a tempo or meter region to open its exact section editor; click a hit for its allowances.');hint.setWordWrap(True);hint.setStyleSheet('color:#a9bfd0;');box.addWidget(hint)
        row=QHBoxLayout();self.a_choice=QComboBox();self.b_choice=QComboBox()
        for label,combo,color in (('A',self.a_choice,'#70e3c9'),('B',self.b_choice,'#ffbb85')):
            tag=QLabel(label);tag.setStyleSheet(f'font-size:14pt;font-weight:700;color:{color}');row.addWidget(tag);combo.setMinimumContentsLength(16);row.addWidget(combo,1)
            play=QPushButton('Audition '+label);play.clicked.connect(lambda checked=False,c=combo:self.audition(c));row.addWidget(play)
            use=QPushButton('Use '+label+' map');use.clicked.connect(lambda checked=False,c=combo:self.use_map(c));row.addWidget(use)
        box.addLayout(row)
        row=QHBoxLayout();row.addWidget(QLabel('LOOP · file frames'));self.loop_in=QSpinBox();self.loop_out=QSpinBox()
        for label,control in (('In',self.loop_in),('Out (exclusive)',self.loop_out)):
            row.addWidget(QLabel(label));control.setMaximum(20_000_000);control.setMinimumWidth(98);row.addWidget(control)
        for label,control in (('In at playhead',self.loop_in),('Out at playhead',self.loop_out)):
            b=QPushButton(label);b.clicked.connect(lambda checked=False,c=control:c.setValue(owner.current_frame));row.addWidget(b)
        stop=QPushButton('Stop audition');stop.clicked.connect(lambda:owner.seek_frame(owner.current_frame));row.addWidget(stop);row.addStretch()
        row.addWidget(QLabel('View'));self.zoom=QComboBox();self.zoom.addItems(['Fit','2×','4×','8×']);row.addWidget(self.zoom);box.addLayout(row)
        self.loop_label=QLabel();self.loop_label.setStyleSheet('color:#a2bbcb;');box.addWidget(self.loop_label)
        self.canvas=MapLanes(owner);scroll=QScrollArea();scroll.setWidget(self.canvas);scroll.setWidgetResizable(True);scroll.setMinimumHeight(385);box.addWidget(scroll,2);self.scroll=scroll
        self.zoom.currentIndexChanged.connect(lambda i:self.canvas.setMinimumWidth(1000*2**i))
        self.canvas.regionClicked.connect(owner.workbench_edit_region);self.canvas.hitClicked.connect(owner.workbench_edit_hit);self.canvas.seek.connect(owner.seek_frame)
        self.comparison=QLabel();self.comparison.setWordWrap(True);box.addWidget(self.comparison)
        tables=QSplitter(Qt.Orientation.Horizontal)
        def table(headers):
            t=QTableWidget(0,len(headers));t.setHorizontalHeaderLabels(headers);t.verticalHeader().hide();t.setAlternatingRowColors(True);t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
            t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);t.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);return t
        self.change_table=table(['Source / musical position','A · tempo / meter','B · tempo / meter']);tables.addWidget(self.change_table)
        self.hit_table=table(['Picture hit','Source timecode','A · ± fr','B · ± fr','Allowed early / late']);tables.addWidget(self.hit_table);tables.setSizes([590,700]);box.addWidget(tables,1)
        self.hit_table.cellDoubleClicked.connect(self.open_hit_row)
        self.a_choice.currentIndexChanged.connect(self.refresh_comparison);self.b_choice.currentIndexChanged.connect(self.refresh_comparison)
        self.loop_in.valueChanged.connect(self.loop_changed);self.loop_out.valueChanged.connect(self.loop_changed)
        self.audition_status=QLabel('Audition is temporary. Use A map / Use B map commits a choice for Save and Export.');self.audition_status.setWordWrap(True);self.audition_status.setStyleSheet('color:#70e3c9;');box.addWidget(self.audition_status)
        self.loop_in.setValue(owner.project.cue_start);self.loop_out.setValue(owner.project.frame_count-1)
        self.refresh_maps()

    def choice(self,combo):
        i=combo.currentData();return self.owner.candidates[i] if i is not None and 0<=i<len(self.owner.candidates) else None

    def refresh_maps(self):
        for combo in (self.a_choice,self.b_choice):
            old=combo.currentData();combo.blockSignals(True);combo.clear()
            for i,c in enumerate(self.owner.candidates):
                if c.valid:combo.addItem(c.name,i)
            combo.setCurrentIndex(max(0,combo.findData(old)));combo.blockSignals(False)
        if self.a_choice.count()>1 and self.a_choice.currentData()==self.b_choice.currentData():self.b_choice.setCurrentIndex(1)
        maximum=self.owner.project.frame_count-1
        self.loop_in.setMaximum(maximum);self.loop_out.setMaximum(maximum)
        self.committed.setText('Selected for export: '+(self.owner.candidates[self.owner.candidate_index].name if self.owner.candidates else 'none'))
        self.refresh_comparison();self.loop_changed(cancel=False)

    def refresh_comparison(self,*args):
        pr=self.owner.project;a=self.choice(self.a_choice);b=self.choice(self.b_choice);self.canvas.a=a;self.canvas.b=b;self.canvas._static_key=None;self.canvas.update()
        self.change_table.setRowCount(0);self.hit_table.setRowCount(0)
        if not a or not b:self.comparison.setText('No valid maps available. Generate again after changing requirements.');return
        equal=map_identity(a)==map_identity(b)
        self.comparison.setText('A and B are the same tempo / meter map.' if equal else 'A and B are different. Solid mint = A; dashed amber = B. Changes and hit errors below share the picture timeline.')
        events={F(0)}
        for c in (a,b):events.update(s.seconds for s in c.segments);events.update(c.time_at(m.beat) for m in c.meters)
        # Group large effect curves in the existing section editor; cap display only.
        for seconds in sorted(t for t in events if 0<=t<pr.time(pr.frame_count))[:250]:
            r=self.change_table.rowCount();self.change_table.insertRow(r);frame=round(pr.cue_start+seconds*pr.rate.fps)
            beat=a.beat_at(seconds);bar,_,offset=a.bar_beat(beat);number=1+offset/F(4,a.meter_at(beat)[1])
            texts=[pr.timecode(frame)+f'\nA: bar {bar}, beat {float(number):.3f}']
            for c in (a,b):
                meter=c.meter_at(c.beat_at(seconds));texts.append(f'{float(c.tempo_at(seconds)):.5g} BPM · {meter[0]}/{meter[1]}')
            for col,text in enumerate(texts):self.change_table.setItem(r,col,QTableWidgetItem(text))
            self.change_table.setRowHeight(r,48)
        if len(events)>250:self.comparison.setText(self.comparison.text()+' First 250 change positions shown; zoom and the section editor retain the complete map.')
        for m in sorted(pr.markers,key=lambda m:m.frame):
            r=self.hit_table.rowCount();self.hit_table.insertRow(r);early,late=marker_timing_window(pr,m)
            texts=[m.label,pr.timecode(m.frame)]
            errors=[]
            for c in (a,b):
                e=next((e for e in c.errors if e.marker_id==m.id),None);errors.append(e);texts.append(f'{float(e.seconds*pr.rate.fps):+.3f}' if e else '—')
            texts.append(f'−{early} / +{late}'+(' · required' if m.locked else ' · advisory'))
            for col,text in enumerate(texts):
                item=QTableWidgetItem(text);item.setData(Qt.ItemDataRole.UserRole,m.id)
                if col in (2,3) and errors[col-2] and not hit_within_window(pr,m,errors[col-2].seconds):item.setForeground(QColor('#ffb56b'))
                self.hit_table.setItem(r,col,item)

    def loop_changed(self,*args,cancel=True):
        if cancel:self.owner.cancel_audition()
        p=self.owner.project;start=self.loop_in.value();end=self.loop_out.value()
        self.loop_label.setText(f'{p.timecode(start)}  →  {p.timecode(end)}   ·   {max(0,end-start):,} frames   ·   both auditions restart at In')

    def audition(self,combo):
        index=combo.currentData()
        if index is not None:self.owner.start_audition(index,self.loop_in.value(),self.loop_out.value())

    def use_map(self,combo):
        index=combo.currentData()
        if index is not None:
            self.owner.cancel_audition();self.owner.select_candidate(index);self.refresh_maps()

    def open_hit_row(self,row,col):
        item=self.hit_table.item(row,0)
        if item:self.owner.workbench_edit_hit(item.data(Qt.ItemDataRole.UserRole))

    def closeEvent(self,event):
        self.owner.cancel_audition();super().closeEvent(event)

    def reject(self):
        self.owner.cancel_audition();super().reject()


class WorkbenchUi:
    def init_workbench(self):
        self.workbench=None;self._audition=None;self._audition_generation=0

    def playback_candidate(self):
        if self._audition:return self._audition.candidate
        return self.candidates[self.candidate_index] if self.candidates else selected_candidate(self.project)

    def playback_block_reason(self):
        c=self.playback_candidate()
        if c is None:return 'Generate a tempo map for the current hits and settings first.'
        return ('\n'.join(c.warnings) or 'The preview map does not satisfy the current requirements.') if not c.valid else ''

    def sync_playback_map(self):
        c=self.playback_candidate()
        if hasattr(self,'video'):self.video.set_preview_candidate(c if c and c.valid else None)
        if hasattr(self,'timeline'):
            self.timeline.candidate=c if c and c.valid else None;self.timeline.update()
        if self.workbench:self.workbench.canvas.update()

    def cancel_audition(self):
        if not self._audition:return
        self._audition_generation+=1;self._audition=None;self.pending_play_frame=None
        self.stop_clicks();self.player.pause();self.sync_playback_map();self.update_position()
        if self.workbench:self.workbench.audition_status.setText('Audition stopped. Selected map restored for ordinary preview and export.')

    def start_audition(self,index,start,end):
        self.cancel_audition()
        if not self.flush_editor() or not self.flush_settings():return False
        if not 0<=index<len(self.candidates):return False
        c=self.candidates[index]
        try:
            validate_map(c);evaluate(c,self.project,check_effects=True)
            if not c.valid:raise ValueError('Choose a valid map for audition.')
            if c.signature and c.signature!=musical_signature(self.project):raise ValueError('This map is stale. Generate again.')
            if not 0<=start<end<self.project.frame_count:raise ValueError('Loop In must precede Out, within the scene frames.')
            if not self.media:raise ValueError('Open or relink the scene video to audition the loop.')
        except ValueError as exc:self.notice(str(exc),True);return False
        self.seek_frame(start);self._audition_generation+=1
        self._audition=Audition(c,start,end,self._audition_generation,self.revision,musical_signature(self.project))
        self.sync_playback_map();self.play_from_frame(start)
        if self.workbench:self.workbench.audition_status.setText(f'Auditioning {c.name} · frames {start}–{end} (Out exclusive). Saved / exported map is unchanged.')
        return True

    def audition_boundary(self,frame):
        session=self._audition
        if not session:return False
        if self.revision!=session.revision or not session.candidate.valid:
            self.cancel_audition();return True
        if frame<session.end:return False
        if not session.pending:
            session.pending=True;generation=session.generation
            QTimer.singleShot(0,lambda:self.restart_audition_loop(generation))
        return True

    def restart_audition_loop(self,generation):
        session=self._audition
        if not session or generation!=session.generation or generation!=self._audition_generation:return
        if self.revision!=session.revision or musical_signature(self.project)!=session.signature or not session.candidate.valid:
            self.cancel_audition();return
        session.pending=False;self.current_frame=session.start;self.update_position();self.play_from_frame(session.start)

    def refresh_workbench(self):
        if self.workbench:self.workbench.refresh_maps()

    def open_workbench(self):
        if not self.flush_editor() or not self.flush_settings():return
        if self.workbench is None:self.workbench=WorkbenchDialog(self)
        else:self.workbench.refresh_maps()
        self.workbench.show();self.workbench.raise_();self.workbench.activateWindow()

    def workbench_edit_hit(self,mid):
        self.cancel_audition()
        if self.navigate_target('hit',mid) and self.workbench:self.workbench.hide()

    def workbench_edit_region(self,candidate,frame):
        self.cancel_audition()
        if not self.flush_editor() or not self.flush_settings():return
        if not candidate.valid or not any(candidate is c for c in self.candidates):return
        from .reporting import tempo_regions
        end=candidate.beat_at(self.project.time(self.project.frame_count))
        beats=sorted({candidate.beat_at(F(r['start_seconds'])) for r in tempo_regions(self.project,candidate) if candidate.beat_at(F(r['start_seconds']))<end}|{m.beat for m in candidate.meters if m.beat<end})
        beat=candidate.beat_at(max(F(0),self.project.time(frame)));row=max((i for i,b in enumerate(beats) if b<=beat),default=0)
        self.edit_map_section(row,candidate=candidate,section_beats=beats)
        if self.workbench:self.workbench.hide()

    def effect_changed(self,*args):
        if not self.loading_effects:self.cancel_audition()
        return super().effect_changed(*args)
