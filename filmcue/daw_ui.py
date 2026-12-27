"""Reviewable file handoff and undoable conductor-map return."""
import copy
from pathlib import Path
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
    QTextBrowser,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QFileDialog)
from .controls import VisibleComboBox
from .daw_transfer import DAWS,transfer_plan,transfer_html
from .midi_import import preview_midi_map,project_with_imported_map
from .storage import selected_candidate


def label(text):
    widget=QLabel(text);widget.setWordWrap(True);widget.setTextFormat(Qt.TextFormat.PlainText)
    return widget


def table(headers,rows):
    widget=QTableWidget(len(rows),len(headers));widget.setHorizontalHeaderLabels(headers)
    widget.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);widget.setAlternatingRowColors(True)
    widget.verticalHeader().hide();widget.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
    for row,values in enumerate(rows):
        for col,value in enumerate(values):widget.setItem(row,col,QTableWidgetItem(str(value)))
    return widget


class DawTransferDialog(QDialog):
    def __init__(self,owner):
        super().__init__(owner);self.owner=owner;self.project=copy.deepcopy(owner.project)
        self.candidate=selected_candidate(self.project)
        if self.candidate is None:raise ValueError('Select a valid tempo map before opening DAW transfer.')
        self.setWindowTitle('Film Cue · DAW transfer');self.resize(940,760)
        layout=QVBoxLayout(self);layout.addWidget(label('DAW TRANSFER · selected map: '+self.candidate.name))
        row=QHBoxLayout();row.addWidget(label('Destination'));self.target=VisibleComboBox()
        for key,name in DAWS.items():self.target.addItem(name,key)
        row.addWidget(self.target,1);layout.addLayout(row)
        self.summary=label('');layout.addWidget(self.summary)
        self.guide=QTextBrowser();self.guide.setOpenExternalLinks(True)
        self.guide.setStyleSheet('QTextBrowser{background:#ffffff;color:#183344;border:1px solid #344b60;padding:8px;}')
        layout.addWidget(self.guide,1)
        layout.addWidget(label('File transfer only. Native marker time locking must be checked in the receiving DAW.'))
        buttons=QHBoxLayout();self.export_button=QPushButton('Export package…');self.export_button.setObjectName('primary')
        self.export_button.clicked.connect(self.export_selected);buttons.addWidget(self.export_button)
        returned=QPushButton('Import a returned MIDI map…');returned.clicked.connect(self.import_return);buttons.addWidget(returned)
        buttons.addStretch();close=QPushButton('Close');close.clicked.connect(self.reject);buttons.addWidget(close);layout.addLayout(buttons)
        self.target.currentIndexChanged.connect(self.refresh_target);self.refresh_target()

    def refresh_target(self):
        self.plan=transfer_plan(self.project,self.candidate,self.target.currentData())
        placement=self.plan['midi_placement']
        where='picture start' if placement['origin']=='picture_start' else 'cue start'
        rate=f'{float(self.project.rate.fps):.3f}'.rstrip('0').rstrip('.')
        self.summary.setText(f"Import MIDI at {where} {self.plan['midi_start_timecode']} · {rate} fps · "
            f"{len(self.plan['markers'])} picture markers. Tempo, meter and markers share one MIDI file.")
        if placement['origin']=='picture_start':
            self.summary.setText(self.summary.text()+f" Lead-in included: cue starts at {self.plan['cue_source_timecode']} (MIDI bar {placement['cue_bar']}).")
        self.guide.setHtml(transfer_html(self.plan))

    def export_selected(self):
        target=self.target.currentData();self.accept();self.owner.export_midi(target)

    def import_return(self):
        self.accept();self.owner.open_midi_import()


class MidiImportDialog(QDialog):
    def __init__(self,owner,preview):
        super().__init__(owner);self.owner=owner;self.preview=preview;c=preview.candidate
        self.setWindowTitle('Film Cue · Preview returned MIDI map');self.resize(980,760)
        layout=QVBoxLayout(self);layout.addWidget(label('RETURNED MIDI MAP · '+preview.source_name))
        layout.addWidget(label(f'{len(c.segments):,} tempo events · {len(c.meters):,} meter events · '
            f'{len(preview.markers):,} file markers for comparison only. Applying changes the musical clock; picture hits keep their times.'))
        notes=QTextBrowser();notes.setPlainText('\n\n'.join(preview.warnings+c.warnings));notes.setMaximumHeight(210);layout.addWidget(notes)
        rows=[]
        # A bounded preview keeps dense DAW ramps responsive; the full map is applied.
        for seg in c.segments[:250]:
            meter=c.meter_at(seg.beat)
            rows.append((f'{float(seg.beat):.6g}',f'{float(seg.seconds):.6f}',f'{float(seg.bpm):.6g}',f'{meter[0]}/{meter[1]}'))
        layout.addWidget(label('Tempo changes · first 250 shown' if len(c.segments)>250 else 'Tempo changes'))
        layout.addWidget(table(['Quarter-note position','Cue seconds','BPM','Meter'],rows),1)
        meter_rows=[(f'{float(m.beat):.6g}',f'{m.meter[0]}/{m.meter[1]}') for m in c.meters[:250]]
        layout.addWidget(label('Meter changes · first 250 shown' if len(c.meters)>250 else 'Meter changes'))
        meter_table=table(['Quarter-note position','Meter'],meter_rows);meter_table.setMaximumHeight(130);layout.addWidget(meter_table)
        if preview.markers:
            layout.addWidget(label('File markers · comparison only · first 250 shown'))
            markers=table(['Incoming marker','Source timecode'],[(m['text'],m['timecode']) for m in preview.markers[:250]])
            markers.setMaximumHeight(135);layout.addWidget(markers)
        buttons=QHBoxLayout();self.apply_button=QPushButton('Apply map · keep picture hits');self.apply_button.setObjectName('primary')
        self.apply_button.setEnabled(c.valid);self.apply_button.clicked.connect(self.apply_map);buttons.addWidget(self.apply_button)
        buttons.addStretch();cancel=QPushButton('Cancel');cancel.clicked.connect(self.reject);buttons.addWidget(cancel);layout.addLayout(buttons)

    def apply_map(self):
        if self.owner.apply_returned_map(self.preview):self.accept()


class DawUi:
    def open_daw_transfer(self):
        if not self.prepare_map_export():return
        self.cancel_audition()
        try:dialog=DawTransferDialog(self)
        except ValueError as error:
            self.notice(str(error),True);self.review_tempo_maps();return
        dialog.exec()

    def open_midi_import(self):
        if self.job or not self.flush_editor() or not self.flush_settings():return
        self.cancel_audition()
        path,_=QFileDialog.getOpenFileName(self,'Preview a returned MIDI tempo/meter map',str(Path.home()/'Documents'),'MIDI map (*.mid *.midi)')
        if not path:return
        try:preview=preview_midi_map(path,self.project)
        except (ValueError,OSError) as error:
            self.notice('MIDI map was not applied: '+str(error),True);return
        MidiImportDialog(self,preview).exec()

    def apply_returned_map(self,preview):
        if self.job or not self.flush_editor() or not self.flush_settings():return False
        try:project=project_with_imported_map(self.project,preview)
        except ValueError as error:
            self.notice('MIDI map was not applied: '+str(error),True);return False
        self.cancel_audition();self.snapshot();self.project=project
        self.changed(False);self.restore_map();self.load_editor()
        self.notice('Returned map applied. Picture hit times are unchanged. Undo restores the previous map.')
        return True
