"""Persistent manual musical rules and exact generated-section editing."""
import copy
from fractions import Fraction as F
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget,QLabel,QComboBox,QLineEdit,QSpinBox,QPushButton,
    QFormLayout,QVBoxLayout,QHBoxLayout,QStackedWidget,QTableWidget,QTableWidgetItem,
    QHeaderView,QAbstractItemView,QSizePolicy)
from .controls import VisibleComboBox as QComboBox
from .model import MusicPosition,ManualOverride,parse_meters
from .manual import describe_position


def choice(items):
    w=QComboBox()
    for label,value in items:w.addItem(label,value)
    w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    w.setMinimumContentsLength(10);return w


class PositionEditor(QWidget):
    def __init__(self,owner,changed):
        super().__init__();self.owner=owner;self.changed=changed
        box=QVBoxLayout(self);box.setContentsMargins(0,0,0,0);box.setSpacing(4)
        self.kind=choice([('Cue start','cue_start'),('Cue end','cue_end'),('Picture hit','hit'),('Picture timecode','frame'),('Musical bar / beat','bar')]);box.addWidget(self.kind)
        self.stack=QStackedWidget();box.addWidget(self.stack)
        self.empty=QLabel('');self.stack.addWidget(self.empty)
        self.hit=choice([]);self.stack.addWidget(self.hit)
        self.timecode=QLineEdit();self.timecode.setPlaceholderText('Source HH:MM:SS:FF');self.stack.addWidget(self.timecode)
        barrow=QWidget();row=QHBoxLayout(barrow);row.setContentsMargins(0,0,0,0)
        self.bar=QSpinBox();self.bar.setRange(1,1_000_000);self.bar.setPrefix('Bar ')
        self.beat=QLineEdit('1');self.beat.setPlaceholderText('Beat, e.g. 1 or 5/2')
        self.beat.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        row.addWidget(self.bar);row.addWidget(QLabel('Beat'));row.addWidget(self.beat,1);self.stack.addWidget(barrow)
        self.kind.currentIndexChanged.connect(self.kind_changed)
        self.hit.currentIndexChanged.connect(changed);self.timecode.textChanged.connect(changed)
        self.bar.valueChanged.connect(changed);self.beat.textChanged.connect(changed)
        self.kind_changed()

    def kind_changed(self,*args):
        kind=self.kind.currentData();index={'cue_start':0,'cue_end':0,'hit':1,'frame':2,'bar':3}[kind]
        self.stack.setCurrentIndex(index);self.stack.setVisible(index!=0);self.changed()

    def refresh(self):
        mid=self.hit.currentData();self.hit.blockSignals(True);self.hit.clear();self.hit.addItem('Choose a hit…',None)
        for m in sorted(self.owner.project.markers,key=lambda m:(m.frame,m.id)):
            self.hit.addItem(self.owner.project.timecode(m.frame)+' · '+m.label,m.id)
        self.hit.setCurrentIndex(max(0,self.hit.findData(mid)));self.hit.blockSignals(False)

    def value(self):
        kind=self.kind.currentData()
        if kind=='hit':
            if not self.hit.currentData():raise ValueError('Choose a picture hit for the override endpoint.')
            return MusicPosition(kind=kind,marker_id=self.hit.currentData())
        if kind=='frame':return MusicPosition(kind=kind,frame=self.owner.project.rate.parse(self.timecode.text())-self.owner.project.source_start)
        if kind=='bar':
            try:beat=F(self.beat.text().strip())
            except (ValueError,ZeroDivisionError):raise ValueError('Musical beat must be a number or fraction, such as 1 or 5/2.') from None
            return MusicPosition(kind=kind,bar=self.bar.value(),beat=beat)
        return MusicPosition(kind=kind)

    def set_value(self,p):
        self.refresh();self.kind.setCurrentIndex(self.kind.findData(p.kind))
        self.hit.setCurrentIndex(max(0,self.hit.findData(p.marker_id)))
        self.timecode.setText(self.owner.project.timecode(p.frame))
        self.bar.setValue(p.bar);self.beat.setText(str(p.beat))


class ManualUi:
    def build_manual(self):
        self.manual_dirty=False;self.loading_manual=True;self.manual_id=None
        box=self.scroll_tab('Required / sections');self.manual_tab=self.tabs.widget(self.tabs.count()-1)
        hint=QLabel('Required tempo and meter: choose Required / lock and enter a value. From Cue start until Cue end applies it to the whole cue. Choose hit boundaries for one section. Conflicting requirements produce no solution.');hint.setWordWrap(True);box.addWidget(hint)
        self.manual_apply=QPushButton('Add override');self.manual_apply.setObjectName('primary');self.manual_apply.clicked.connect(self.apply_manual);box.addWidget(self.manual_apply)
        actions=QHBoxLayout()
        for label,callback in [('New',self.new_manual),('Selected hit',self.manual_from_hit)]:
            b=QPushButton(label);b.clicked.connect(callback);actions.addWidget(b)
        box.addLayout(actions)
        form=QFormLayout();form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.manual_name=QLineEdit('Manual section');form.addRow('Name',self.manual_name)
        self.manual_tempo_mode=choice([('Auto / none','auto'),('Desired / prefer','prefer'),('Required / lock','lock')]);self.manual_tempo_mode.setCurrentIndex(2)
        self.manual_bpm=QLineEdit('120');self.manual_bpm.setPlaceholderText('Quarter-note BPM; decimals or fractions')
        self.manual_meter_mode=choice([('Auto / none','auto'),('Desired / prefer','prefer'),('Required / lock','lock')])
        self.manual_meter=choice([(s,s) for s in ('4/4','3/4','5/4','5/8','6/8','7/8','9/8','12/8')]);self.manual_meter.setEditable(True)
        for label,w in [('Tempo rule',self.manual_tempo_mode),('BPM',self.manual_bpm),('Meter rule',self.manual_meter_mode),('Meter',self.manual_meter)]:form.addRow(label,w)
        self.manual_start=PositionEditor(self,self.manual_changed);self.manual_end=PositionEditor(self,self.manual_changed)
        form.addRow('From',self.manual_start);form.addRow('Until',self.manual_end);box.addLayout(form)
        note=QLabel('Lock holds the value throughout this section; the end belongs to the following section. Bar/beat positions follow the final map. Meter changes must start a bar. Locks override general search preferences, but cannot conflict with another lock, a tempo effect, or Mixed meter off.');note.setWordWrap(True);note.setObjectName('subtitle');box.addWidget(note)
        self.manual_table=QTableWidget(0,3);self.manual_table.setHorizontalHeaderLabels(['Override / section','Rules','Remove']);self.manual_table.verticalHeader().hide();self.manual_table.setMinimumHeight(180)
        self.manual_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.manual_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection);self.manual_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.manual_table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.manual_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);self.manual_table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.ResizeToContents)
        self.manual_table.cellClicked.connect(self.select_manual);box.addWidget(self.manual_table)
        generate=QPushButton('Generate maps');generate.setObjectName('primary');generate.clicked.connect(self.generate_maps);box.addWidget(generate);box.addStretch()
        for w in (self.manual_name,self.manual_bpm):w.textChanged.connect(self.manual_changed)
        self.manual_meter.currentTextChanged.connect(self.manual_changed)
        for w in (self.manual_tempo_mode,self.manual_meter_mode):w.currentIndexChanged.connect(self.manual_changed)
        self._reset_manual()

    def open_manual(self,*args):self.tabs.setCurrentWidget(self.manual_tab)

    def update_manual_controls(self):
        if not hasattr(self,'manual_bpm'):return
        self.manual_bpm.setEnabled(self.manual_tempo_mode.currentData()!='auto')
        self.manual_meter.setEnabled(self.manual_meter_mode.currentData()!='auto')

    def manual_changed(self,*args):
        if not self.loading_manual:self.cancel_audition()
        self.update_manual_controls()
        if not self.loading_manual:
            self.manual_dirty=True;self.refresh_output_status()
            self.notice('Override pending — Add/Update, Save or Generate will apply it.')

    def _reset_manual(self):
        self.loading_manual=True;self.manual_id=None;self.manual_name.setText('Manual section')
        self.manual_tempo_mode.setCurrentIndex(2);self.manual_bpm.setText('120');self.manual_meter_mode.setCurrentIndex(0);self.manual_meter.setCurrentText('4/4')
        self.manual_start.set_value(MusicPosition());self.manual_end.set_value(MusicPosition(kind='cue_end'))
        self.manual_apply.setText('Add override');self.manual_table.clearSelection();self.loading_manual=False;self.manual_dirty=False;self.update_manual_controls()

    def new_manual(self,*args):
        if not self.flush_manual():return False
        self._reset_manual();return True

    def manual_from_hit(self,*args):
        if not self.flush_editor() or not self.new_manual():return
        marker=self.selected_marker()
        if marker is None:self.notice('Select a hit beneath the timeline first.');return
        following=next((m for m in sorted(self.project.markers,key=lambda m:m.frame) if m.frame>marker.frame),None)
        self.loading_manual=True;self.manual_name.setText(marker.label)
        self.manual_start.set_value(MusicPosition(kind='hit',marker_id=marker.id))
        self.manual_end.set_value(MusicPosition(kind='hit',marker_id=following.id) if following else MusicPosition(kind='cue_end'))
        self.loading_manual=False;self.manual_dirty=True;self.open_manual();self.notice('Choose tempo and/or meter, then Add override.')

    def refresh_manual(self):
        if not hasattr(self,'manual_table'):return
        was_loading=self.loading_manual;self.loading_manual=True;self.manual_start.refresh();self.manual_end.refresh()
        self.manual_table.setRowCount(len(self.project.manual_overrides))
        for row,r in enumerate(self.project.manual_overrides):
            positions=describe_position(r.start,self.project)+' → '+describe_position(r.end,self.project)
            settings=[]
            if r.tempo_mode!='auto':settings.append(f'{r.tempo_mode.title()} {r.bpm} BPM')
            if r.meter_mode!='auto':settings.append(f'{r.meter_mode.title()} {r.meter[0]}/{r.meter[1]}')
            if not settings:settings.append('Auto (inactive)')
            for col,text in enumerate((r.name+'\n'+positions,'\n'.join(settings))):
                item=QTableWidgetItem(text);item.setToolTip(text);item.setData(Qt.ItemDataRole.UserRole,r.id);self.manual_table.setItem(row,col,item)
            remove=QPushButton('Remove');remove.clicked.connect(lambda checked=False,rid=r.id:self.remove_manual(rid));self.manual_table.setCellWidget(row,2,remove)
        self.manual_table.resizeRowsToContents();self.loading_manual=was_loading
        if self.manual_id and not any(r.id==self.manual_id for r in self.project.manual_overrides):self._reset_manual()
        elif self.manual_id and not self.manual_dirty:
            self.load_manual(next(r for r in self.project.manual_overrides if r.id==self.manual_id))

    def load_manual(self,r):
        self.loading_manual=True;self.manual_id=r.id;self.manual_name.setText(r.name)
        self.manual_tempo_mode.setCurrentIndex(self.manual_tempo_mode.findData(r.tempo_mode));self.manual_bpm.setText(str(r.bpm))
        self.manual_meter_mode.setCurrentIndex(self.manual_meter_mode.findData(r.meter_mode));self.manual_meter.setCurrentText(f'{r.meter[0]}/{r.meter[1]}')
        self.manual_start.set_value(r.start);self.manual_end.set_value(r.end);self.manual_apply.setText('Update override')
        self.loading_manual=False;self.manual_dirty=False;self.update_manual_controls()

    def select_manual(self,row,col):
        if col==2:return
        item=self.manual_table.item(row,0)
        if item is None:return
        rid=item.data(Qt.ItemDataRole.UserRole)
        if self.manual_dirty:
            if rid==self.manual_id:return
            if not self.flush_manual():return
        rule=next((r for r in self.project.manual_overrides if r.id==rid),None)
        if rule:self.load_manual(rule)

    def apply_manual(self,*args):
        if not self.flush_editor():return False
        try:
            tempo_mode=self.manual_tempo_mode.currentData();meter_mode=self.manual_meter_mode.currentData()
            try:bpm=F(self.manual_bpm.text().strip()) if tempo_mode!='auto' else F(120)
            except (ValueError,ZeroDivisionError):raise ValueError('Override BPM must be a finite number or fraction.') from None
            meters=parse_meters(self.manual_meter.currentText()) if meter_mode!='auto' else [(4,4)]
            if len(meters)!=1:raise ValueError('Choose one meter for this section.')
            rule=ManualOverride(name=self.manual_name.text().strip() or 'Manual section',start=self.manual_start.value(),end=self.manual_end.value(),tempo_mode=tempo_mode,bpm=bpm,meter_mode=meter_mode,meter=meters[0])
            if self.manual_id:rule.id=self.manual_id
            p=copy.deepcopy(self.project)
            if any(r.id==rule.id for r in p.manual_overrides):p.manual_overrides=[rule if r.id==rule.id else r for r in p.manual_overrides]
            else:p.manual_overrides.append(rule)
            p.validate()
            self.snapshot();self.project=p;self.manual_dirty=False;self.manual_id=rule.id;self.changed();self.load_manual(rule)
            self.notice('Override saved. Generate maps to check every lock and hit.');return True
        except ValueError as e:self.notice(str(e),True);return False

    def flush_manual(self):return self.apply_manual() if self.manual_dirty else True

    def discard_manual_edits(self):
        rule=next((r for r in self.project.manual_overrides if r.id==self.manual_id),None)
        if rule:self.load_manual(rule)
        else:self._reset_manual()

    def remove_manual(self,rid):
        if not self.flush_editor():return
        if self.manual_dirty and rid!=self.manual_id and not self.flush_manual():return
        self.snapshot();self.project.manual_overrides=[r for r in self.project.manual_overrides if r.id!=rid]
        self.manual_dirty=False;self.changed()
        if rid==self.manual_id:self._reset_manual()
        self.notice('Override removed. Undo restores it.')

    def build_map_sections(self,box):
        self.map_equivalence=QLabel();self.map_equivalence.setWordWrap(True);self.map_equivalence.setStyleSheet('color:#ffcf8b;');box.addWidget(self.map_equivalence)
        row=QVBoxLayout()
        for label,callback in [('Override at playhead',self.edit_playhead_section)]:
            b=QPushButton(label);b.clicked.connect(callback);row.addWidget(b)
        box.addLayout(row)
        self.section_table=QTableWidget(0,4);self.section_table.setHorizontalHeaderLabels(['Start bar / beat','BPM','Meter','Edit']);self.section_table.verticalHeader().hide();self.section_table.setMinimumHeight(150)
        self.section_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        for col in (0,1):self.section_table.horizontalHeader().setSectionResizeMode(col,QHeaderView.ResizeMode.Stretch)
        for col in (2,3):self.section_table.horizontalHeader().setSectionResizeMode(col,QHeaderView.ResizeMode.ResizeToContents)
        box.addWidget(self.section_table)
        self.section_hint=QLabel('Edit a section to create a persistent override. Musical positions keep exact boundaries.');self.section_hint.setWordWrap(True);self.section_hint.setObjectName('subtitle');box.addWidget(self.section_hint)

    def refresh_map_sections(self,c=None):
        self.section_table.setRowCount(0);self.section_beats=[]
        if c is None:self.map_equivalence.clear();return
        from .reporting import tempo_regions
        end=c.beat_at(self.project.time(self.project.frame_count))
        regions=tempo_regions(self.project,c)
        self.section_beats=sorted({c.beat_at(F(r['start_seconds'])) for r in regions if c.beat_at(F(r['start_seconds']))<end}|{m.beat for m in c.meters if m.beat<end})
        shown=self.section_beats[:250];self.section_table.setRowCount(len(shown))
        for row,beat in enumerate(shown):
            bar,_,offset=c.bar_beat(beat);meter=c.meter_at(beat);number=1+offset/F(4,meter[1])
            seconds=c.time_at(beat);frame=F(self.project.cue_start)+seconds*self.project.rate.fps
            number_label=str(number) if len(str(number))<12 else f'≈{float(number):.4f}'
            tc=self.project.timecode(round(frame))+(' ≈' if frame.denominator!=1 else '')
            region=next((r for r in regions if F(r['start_seconds'])<=seconds<F(r['end_seconds'])),None)
            bpm=f'{float(c.tempo_at(seconds)):.4g}'
            if region and region['kind']!='constant':bpm=f'{region["kind"]}\n{float(F(region["start_bpm"])):.4g} → {float(F(region["end_bpm"])):.4g}'
            texts=[f'{bar} / {number_label}\n{tc}',bpm,f'{meter[0]}/{meter[1]}']
            for col,text in enumerate(texts):
                item=QTableWidgetItem(text);item.setToolTip(text+f'\nExact cue seconds: {seconds}; bar {bar}, beat {number}.');self.section_table.setItem(row,col,item)
            self.section_table.setRowHeight(row,54)
            edit=QPushButton('Edit');edit.clicked.connect(lambda checked=False,row=row:self.edit_map_section(row));self.section_table.setCellWidget(row,3,edit)
        self.section_hint.setText(('First 250 regions shown; use Override at playhead for later sections. ' if len(self.section_beats)>250 else '')+'Effects are grouped; exact tempo samples remain in MIDI/JSON. Edit opens an effect or creates an exact-boundary tempo override. ≈ marks an approximate display only.')
        def identity(map):return (tuple((s.seconds,s.bpm) for s in map.segments),tuple((m.beat,m.meter) for m in map.meters))
        same=len(self.candidates)>1 and len({identity(map) for map in self.candidates})==1
        self.map_equivalence.setText('All three strategies produce the same map under the current settings.' if same else '')

    def edit_playhead_section(self,*args):
        if not self.candidates:self.notice('Generate a map before editing its sections.');return
        c=self.candidates[self.candidate_index];beat=c.beat_at(max(F(0),self.project.time(self.current_frame)))
        row=max((i for i,b in enumerate(self.section_beats) if b<=beat),default=0);self.edit_map_section(row)

    def edit_map_section(self,row,candidate=None,section_beats=None):
        beats=self.section_beats if section_beats is None else section_beats
        if not self.candidates or not 0<=row<len(beats):return
        c=candidate if candidate is not None else self.candidates[self.candidate_index];start=beats[row];end=beats[row+1] if row+1<len(beats) else None
        seconds=c.time_at(start)
        markers={m.id:m for m in self.project.markers}
        effect=next((e for e in self.project.tempo_effects if e.start_id in markers and e.end_id in markers and self.project.time(markers[e.start_id].frame)<=seconds<self.project.time(markers[e.end_id].frame)),None)
        if effect:
            self.navigate_target('effect',effect.id);return
        def pos(beat):
            bar,_,offset=c.bar_beat(beat);return MusicPosition(kind='bar',bar=bar,beat=1+offset/F(4,c.meter_at(beat)[1]))
        if not self.new_manual():return
        self.loading_manual=True;self.manual_name.setText('Edited map section');self.manual_bpm.setText(str(c.tempo_at(c.time_at(start))))
        meter=c.meter_at(start);self.manual_meter.setCurrentText(f'{meter[0]}/{meter[1]}')
        self.manual_start.set_value(pos(start));self.manual_end.set_value(pos(end) if end is not None else MusicPosition(kind='cue_end'))
        # Merely inspecting a section must not turn a later Save/Generate into
        # an accidental hard lock. Add override is explicit; a deliberate field
        # edit still marks the draft pending through manual_changed as usual.
        self.loading_manual=False;self.manual_dirty=False;self.open_manual();self.notice('Inspecting this section. Choose Add override to lock it, or edit its values. Saving an unchanged inspection does not add a rule.')
