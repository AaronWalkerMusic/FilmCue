"""Musical preferences and hit-anchored effect editor for the main window."""
import copy
from fractions import Fraction as F
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QLabel,QComboBox,QDoubleSpinBox,QSpinBox,QLineEdit,
    QFormLayout,QHBoxLayout,QPushButton,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView)
from .controls import VisibleComboBox as QComboBox
from .controls import VisibleCheckBox
from .model import TempoEffect,parse_meters


def spin(low,high,value,decimals=3):
    w=QDoubleSpinBox();w.setDecimals(decimals);w.setRange(low,high);w.setValue(value);return w


class MusicalUi:
    def build_preferences(self,form):
        self.no_desired_tempo=VisibleCheckBox('No desired tempo')
        form.insertRow(5,'',self.no_desired_tempo)
        self.desired_meter=QComboBox();self.desired_meter.setEditable(True)
        self.desired_meter.addItems(['None','4/4','3/4','5/4','5/8','6/8','7/8','9/8','12/8'])
        form.addRow('Desired meter',self.desired_meter)
        self.mixed_meter_check=VisibleCheckBox('Allow mixed meter')
        self.mixed_meter_check.hide()
        self.meter_policy_combo=QComboBox()
        for label,value in [('Strict — one meter','strict'),('Adaptive — required downbeats','adaptive'),('Flexible — seek downbeats','flexible')]:self.meter_policy_combo.addItem(label,value)
        form.addRow('Meter flexibility',self.meter_policy_combo)
        self.odd_meter_check=VisibleCheckBox('Prefer odd meters');self.odd_meter_check.setToolTip('Favor odd meters such as 5/8 and 7/8 when they fit; adds both to the allowed meters.');form.addRow(self.odd_meter_check)
        hint=QLabel('Strict holds one meter. Adaptive favors continuity and can change meter for required downbeats. Flexible seeks downbeats for all non-free hits. Odd-meter preference adds 5/8 and 7/8 to allowed choices.');hint.setWordWrap(True);form.addRow(hint)
        self.meter_policy_combo.currentIndexChanged.connect(self.meter_policy_changed)
        self.meter_policy_combo.activated.connect(self.meter_policy_changed)
        self.odd_meter_check.toggled.connect(self.odd_meter_changed)
        self.no_desired_tempo.toggled.connect(self.preference_changed)
        self.desired_meter.currentTextChanged.connect(self.settings_changed)
        self.mixed_meter_check.toggled.connect(self.mixed_meter_changed)

    def meter_policy_changed(self,*args):
        if self.loading_settings:return
        self._meter_policy_edited=True
        self.mixed_meter_check.blockSignals(True);self.mixed_meter_check.setChecked(self.meter_policy_combo.currentData()!='strict');self.mixed_meter_check.blockSignals(False)
        self.settings_changed()

    def mixed_meter_changed(self,enabled):
        if self.loading_settings:return
        self.meter_policy_combo.setCurrentIndex(1 if enabled else 0);self.settings_changed()

    def odd_meter_changed(self,enabled):
        if self.loading_settings:return
        if enabled:
            try:meters=parse_meters(self.meters_edit.text())
            except ValueError as exc:self.notice(str(exc),True);return
            for meter in ((5,8),(7,8)):
                if meter not in meters:meters.append(meter)
            self.meters_edit.setText(', '.join(f'{n}/{d}' for n,d in meters))
        self.settings_changed()

    def preference_changed(self,*args):
        self.bpm_controls['initial_bpm'].setEnabled(not self.no_desired_tempo.isChecked())
        self.settings_changed()

    def preference_values(self):
        text=self.desired_meter.currentText().strip()
        meter=None if text.lower() in ('','none') else parse_meters(text)
        if meter is not None and len(meter)!=1:raise ValueError('Choose one desired meter, or None.')
        values={name:F(str(w.value())) for name,w in self.bpm_controls.items()}
        if self.no_desired_tempo.isChecked():values['initial_bpm']=None
        values.update(desired_meter=meter[0] if meter else None,allow_mixed_meter=self.mixed_meter_check.isChecked())
        policy=self.meter_policy_combo.currentData()
        if self.project.constraints.meter_policy=='legacy' and not getattr(self,'_meter_policy_edited',False):policy='legacy'
        values.update(meter_policy=policy,prefer_odd_meters=self.odd_meter_check.isChecked())
        return values

    def load_preferences(self):
        c=self.project.constraints
        self.no_desired_tempo.setChecked(c.initial_bpm is None)
        self.bpm_controls['initial_bpm'].setEnabled(c.initial_bpm is not None)
        self.desired_meter.setCurrentText(f'{c.desired_meter[0]}/{c.desired_meter[1]}' if c.desired_meter else 'None')
        self.mixed_meter_check.setChecked(c.allow_mixed_meter)
        legacy=self.meter_policy_combo.findData('legacy')
        if c.meter_policy=='legacy' and c.allow_mixed_meter:
            if legacy<0:self.meter_policy_combo.addItem('Existing mixed-meter search','legacy')
            policy='legacy'
        else:
            if legacy>=0:self.meter_policy_combo.removeItem(legacy)
            policy=c.meter_policy if c.meter_policy!='legacy' else 'strict'
        self.meter_policy_combo.setCurrentIndex(self.meter_policy_combo.findData(policy));self.odd_meter_check.setChecked(c.prefer_odd_meters)
        self._meter_policy_edited=False

    def build_pulse_controls(self,form):
        self.punch_mode=QComboBox()
        for label,value in [('Hit only','hit'),('Meter pulses (6/8: two dotted quarters)','meter'),('Every denominator beat','beats'),('Beat subdivisions','subdivision'),('Custom beat positions','custom')]:self.punch_mode.addItem(label,value)
        self.punch_mode.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);self.punch_mode.setMinimumContentsLength(12)
        self.punch_bars=QSpinBox();self.punch_bars.setRange(1,8);self.punch_bars.setSuffix(' bar(s)')
        self.punch_subdivisions=QSpinBox();self.punch_subdivisions.setRange(2,4);self.punch_subdivisions.setValue(2)
        self.punch_pattern=QLineEdit('1');self.punch_pattern.setPlaceholderText('e.g. 1, 2, 3, 4 or 1, 4 in 6/8')
        for label,w in [('Flash pattern',self.punch_mode),('Count-in length',self.punch_bars),('Flashes per beat',self.punch_subdivisions),('Custom positions',self.punch_pattern)]:form.addRow(label,w)
        hint=QLabel('Beat patterns follow the selected map. 4/4 pulses: 1, 2, 3, 4; 6/8 pulses: eighths 1 and 4. Custom positions count denominator beats from 1; fractions such as 5/2 are allowed. A hit inside a bar uses that partial bar. The hit itself also flashes.');hint.setWordWrap(True);hint.setObjectName('subtitle');form.addRow(hint)
        self.punch_mode.currentIndexChanged.connect(self.pulse_controls_changed)
        self.punch_bars.valueChanged.connect(self.editor_changed);self.punch_subdivisions.valueChanged.connect(self.editor_changed);self.punch_pattern.textEdited.connect(self.editor_changed)
        self.punch_check.toggled.connect(self.pulse_controls_changed)
        self.update_pulse_controls()

    def update_pulse_controls(self):
        mode=self.punch_mode.currentData();enabled=self.punch_check.isChecked()
        self.punch_mode.setEnabled(enabled);self.punch_bars.setEnabled(enabled and mode!='hit')
        self.punch_subdivisions.setEnabled(enabled and mode=='subdivision');self.punch_pattern.setEnabled(enabled and mode=='custom')

    def pulse_controls_changed(self,*args):
        self.update_pulse_controls();self.editor_changed()

    def build_effects(self):
        self.effects_dirty=False;self.loading_effects=True;self.effect_id=None
        box=self.scroll_tab('Tempo effects')
        intro=QLabel('Shape musical time between two hits. The end hit resumes the incoming tempo unless you choose a return BPM. Generate maps after adding or changing an effect.');intro.setWordWrap(True);box.addWidget(intro)
        form=QFormLayout();form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.effect_kind=QComboBox();self.effect_kind.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);self.effect_kind.setMinimumContentsLength(12)
        for label,value in [('Ritardando — slow down','ritardando'),('Accelerando — speed up','accelerando'),('Fermata — stretch held beats','fermata')]:self.effect_kind.addItem(label,value)
        self.effect_start=QComboBox();self.effect_end=QComboBox()
        for w in (self.effect_start,self.effect_end):w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);w.setMinimumContentsLength(12)
        self.effect_start_auto=VisibleCheckBox('Use incoming tempo');self.effect_start_auto.setChecked(True)
        self.effect_start_bpm=spin(1,300,110);self.effect_end_bpm=spin(1,300,60)
        self.effect_resume_auto=VisibleCheckBox('Return to prior tempo');self.effect_resume_auto.setChecked(True)
        self.effect_resume_bpm=spin(1,300,110);self.effect_hold=spin(.001,128,1)
        for label,w in [('Effect',self.effect_kind),('Starts at hit',self.effect_start),('Resumes at hit',self.effect_end),('',self.effect_start_auto),('Starting BPM',self.effect_start_bpm),('BPM before resume',self.effect_end_bpm),('Held quarter-note beats',self.effect_hold),('',self.effect_resume_auto),('Resume BPM',self.effect_resume_bpm)]:form.addRow(label,w)
        box.addLayout(form);row=QHBoxLayout();self.effect_apply=QPushButton('Add effect');self.effect_apply.setObjectName('primary');self.effect_apply.clicked.connect(self.apply_effect);row.addWidget(self.effect_apply)
        new=QPushButton('New');new.clicked.connect(self.new_effect);row.addWidget(new);box.addLayout(row)
        self.effect_table=QTableWidget(0,4);self.effect_table.setHorizontalHeaderLabels(['Effect','Start → resume','Setting','Remove']);self.effect_table.verticalHeader().hide();self.effect_table.setMinimumHeight(170);self.effect_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);self.effect_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);self.effect_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);self.effect_table.cellClicked.connect(self.select_effect);box.addWidget(self.effect_table)
        hint=QLabel('Select an existing row to edit it. Fermata fits the entered number of quarter-note beats between its two hits using a finite tempo. Ramps become many MIDI tempo events. Effects cannot overlap. Explicit effects override the search tempo range and jump limit; invalid tempos or locked-hit alignments block export. BPM always means quarter notes per minute.');hint.setWordWrap(True);hint.setObjectName('subtitle');box.addWidget(hint);box.addStretch()
        for w in (self.effect_kind,self.effect_start,self.effect_end):w.currentIndexChanged.connect(self.effect_changed)
        for w in (self.effect_start_auto,self.effect_resume_auto):w.toggled.connect(self.effect_changed)
        for w in (self.effect_start_bpm,self.effect_end_bpm,self.effect_resume_bpm,self.effect_hold):w.valueChanged.connect(self.effect_changed)
        self.loading_effects=False;self.update_effect_controls()

    def update_effect_controls(self):
        hold=self.effect_kind.currentData()=='fermata'
        self.effect_start_auto.setEnabled(not hold);self.effect_start_bpm.setEnabled(not hold and not self.effect_start_auto.isChecked());self.effect_end_bpm.setEnabled(not hold);self.effect_hold.setEnabled(hold);self.effect_resume_bpm.setEnabled(not self.effect_resume_auto.isChecked())

    def effect_changed(self,*args):
        self.update_effect_controls()
        if not self.loading_effects:self.effects_dirty=True;self.refresh_output_status();self.notice('Tempo effect pending — Add/Update, Save or Generate will apply it.')

    def refresh_effects(self):
        if not hasattr(self,'effect_table'):return
        self.loading_effects=True
        for w in (self.effect_start,self.effect_end):
            selected=w.currentData();w.blockSignals(True);w.clear();w.addItem('Choose a hit…',None)
            for m in sorted(self.project.markers,key=lambda m:(m.frame,m.id)):w.addItem(self.project.timecode(m.frame)+' · '+m.label,m.id)
            w.setCurrentIndex(max(0,w.findData(selected)));w.blockSignals(False)
        self.effect_table.setRowCount(len(self.project.tempo_effects));markers={m.id:m for m in self.project.markers}
        for r,e in enumerate(self.project.tempo_effects):
            start=markers.get(e.start_id);end=markers.get(e.end_id)
            text=f'{start.label if start else "Missing"} → {end.label if end else "Missing"}'
            setting=f'{float(e.hold_beats):g} qn held' if e.kind=='fermata' else f'→ {float(e.end_bpm):g} BPM'
            for col,value in enumerate([e.kind.title(),text,setting]):
                item=QTableWidgetItem(value);item.setData(Qt.ItemDataRole.UserRole,e.id);self.effect_table.setItem(r,col,item)
            remove=QPushButton('Remove');remove.clicked.connect(lambda checked=False,eid=e.id:self.remove_effect(eid));self.effect_table.setCellWidget(r,3,remove)
        self.loading_effects=False
        if self.effect_id and not any(e.id==self.effect_id for e in self.project.tempo_effects):self.new_effect()

    def new_effect(self,*args):
        self.loading_effects=True;self.effect_id=None;self.effect_apply.setText('Add effect');self.effect_start.setCurrentIndex(0);self.effect_end.setCurrentIndex(0);self.effect_start_auto.setChecked(True);self.effect_resume_auto.setChecked(True);self.loading_effects=False;self.effects_dirty=False;self.update_effect_controls();self.effect_table.clearSelection()

    def select_effect(self,row,col):
        if col==3:return
        item=self.effect_table.item(row,0)
        if item is None:return
        eid=item.data(Qt.ItemDataRole.UserRole)
        if self.effects_dirty:
            # Clicking the current row must not replace the pending form with
            # its old stored values. A different row commits valid edits first.
            if eid==self.effect_id:return
            if not self.flush_effects():
                self.effect_table.clearSelection()
                for r in range(self.effect_table.rowCount()):
                    if self.effect_table.item(r,0).data(Qt.ItemDataRole.UserRole)==self.effect_id:self.effect_table.selectRow(r);break
                return
        e=next((e for e in self.project.tempo_effects if e.id==eid),None)
        if e is None:return
        self.loading_effects=True;self.effect_id=e.id;self.effect_kind.setCurrentIndex(self.effect_kind.findData(e.kind));self.effect_start.setCurrentIndex(self.effect_start.findData(e.start_id));self.effect_end.setCurrentIndex(self.effect_end.findData(e.end_id));self.effect_start_auto.setChecked(e.start_bpm is None);self.effect_start_bpm.setValue(float(e.start_bpm or 110));self.effect_end_bpm.setValue(float(e.end_bpm));self.effect_resume_auto.setChecked(e.resume_bpm is None);self.effect_resume_bpm.setValue(float(e.resume_bpm or 110));self.effect_hold.setValue(float(e.hold_beats));self.effect_apply.setText('Update effect');self.loading_effects=False;self.effects_dirty=False;self.update_effect_controls()

    def apply_effect(self,*args):
        if not self.flush_editor():return False
        try:
            e=TempoEffect(kind=self.effect_kind.currentData(),start_id=self.effect_start.currentData(),end_id=self.effect_end.currentData(),start_bpm=None if self.effect_start_auto.isChecked() else F(str(self.effect_start_bpm.value())),end_bpm=F(str(self.effect_end_bpm.value())),resume_bpm=None if self.effect_resume_auto.isChecked() else F(str(self.effect_resume_bpm.value())),hold_beats=F(str(self.effect_hold.value())))
            if not e.start_id or not e.end_id:raise ValueError('Choose a start hit and a later resume hit for this effect.')
            if self.effect_id:e.id=self.effect_id
            p=copy.deepcopy(self.project);p.tempo_effects=[x for x in p.tempo_effects if x.id!=e.id]+[e];p.validate()
            self.snapshot();self.effects_dirty=False;self.project=p;self.changed();self.new_effect();self.notice('Tempo effect applied. Generate maps to hear and export it.');return True
        except ValueError as error:self.notice(str(error),True);return False

    def remove_effect(self,eid):
        if not self.flush_editor():return
        if self.effects_dirty and eid!=self.effect_id and not self.flush_effects():return
        self.snapshot();self.project.tempo_effects=[e for e in self.project.tempo_effects if e.id!=eid];self.effects_dirty=False;self.changed();self.new_effect();self.notice('Tempo effect removed. Undo restores it.')

    def flush_effects(self):
        return self.apply_effect() if self.effects_dirty else True
