"""Project variations and independent spotting handoff actions."""
import copy
import re
from pathlib import Path
from datetime import datetime
from fractions import Fraction as F
from PySide6.QtCore import Qt
from PySide6.QtGui import QAction,QKeySequence
from PySide6.QtWidgets import QFileDialog,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QComboBox,QPushButton,QTextEdit,QSizePolicy
from .controls import VisibleComboBox as QComboBox
from .storage import save_project
from .exports import export_spotting_bundle
from .presentation import proposal_summary,conflict_targets,_global_context,_active_context
from .model import marker_timing_window


class WorkflowUi:
    def build_workflow_actions(self):
        menu=self.menuBar().addMenu('&File')
        menu.addAction('Save',self.save)
        self.save_as_action=QAction('Save As…',self);self.save_as_action.setShortcut(QKeySequence('Ctrl+Shift+S'));self.save_as_action.triggered.connect(self.save_as);menu.addAction(self.save_as_action)
        self.save_copy_action=QAction('Save Copy…',self);self.save_copy_action.setShortcut(QKeySequence('Ctrl+Alt+S'));self.save_copy_action.triggered.connect(self.save_copy);menu.addAction(self.save_copy_action)
        menu.addSeparator()
        self.daw_transfer_action=menu.addAction('DAW transfer…',self.open_daw_transfer)
        self.midi_import_action=menu.addAction('Import MIDI map…',self.open_midi_import)
        self.spotting_export_action=menu.addAction('Export spotting only…',self.export_spotting)
        self.midi_export_action=menu.addAction('Export MIDI package…',self.export)
        self.cubase_export_action=menu.addAction('Export Cubase MIDI package…',self.export_cubase)
        self.cubase_export_action.setToolTip('Tempo, meter and hit markers in one MIDI file, with a Cubase import guide.')
        self.inspection_context=QTextEdit(self);self.inspection_context.setReadOnly(True);self.inspection_context.setMaximumHeight(125);self.inspection_context.hide()

    def build_conflict_navigation(self,box):
        self.conflict_panel=QWidget();layout=QVBoxLayout(self.conflict_panel);layout.setContentsMargins(0,0,0,0)
        self.conflict_heading=QLabel();self.conflict_heading.setWordWrap(True);layout.addWidget(self.conflict_heading)
        row=QHBoxLayout();self.conflict_selector=QComboBox();self.conflict_selector.setMinimumContentsLength(12);self.conflict_selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);self.conflict_selector.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);row.addWidget(self.conflict_selector,1)
        self.conflict_go_button=QPushButton('Open editor');self.conflict_go_button.clicked.connect(self.navigate_conflict);row.addWidget(self.conflict_go_button);layout.addLayout(row)
        self.conflict_detail=QTextEdit();self.conflict_detail.setReadOnly(True);self.conflict_detail.setMaximumHeight(115);layout.addWidget(self.conflict_detail)
        self.conflict_selector.currentIndexChanged.connect(self.show_conflict_detail);box.addWidget(self.conflict_panel);self.conflict_panel.hide()

    @staticmethod
    def readable_context(text):
        return re.sub(r'\s*\[[0-9a-f]{32}\]','',text)

    def refresh_conflicts(self,c=None):
        self.conflict_selector.blockSignals(True);self.conflict_selector.clear()
        if c is not None:
            targets=conflict_targets(self.project,c);labels=[self.readable_context(t['label']) for t in targets]
            for index,target in enumerate(targets):
                label=labels[index]
                if labels.count(label)>1:label+=f' · choice {labels[:index+1].count(label)}'
                self.conflict_selector.addItem(label,target)
            proven=any(str(issue).startswith('No solution with these locks:') for issue in c.issues)
            self.conflict_heading.setText('Conflicting requirements — choose a named item to inspect.' if proven else 'Inspect a missed hit or related constraint. Search failure is not proof that no solution exists.')
        self.conflict_selector.blockSignals(False)
        self.conflict_panel.setVisible(self.conflict_selector.count()>0);self.show_conflict_detail()
        if hasattr(self,'inspection_context'):self.inspection_context.hide()

    def show_conflict_detail(self,*args):
        target=self.conflict_selector.currentData()
        self.conflict_detail.setPlainText(self.readable_context(target['detail']) if target else '')
        self.conflict_selector.setToolTip(self.conflict_selector.currentText())

    def navigate_conflict(self,*args):
        target=self.conflict_selector.currentData()
        if target:self.navigate_target(target['kind'],target['id'],target['detail'])

    def navigate_error_row(self,row,col=0):
        item=self.error_table.item(row,0)
        if item:self.navigate_target('hit',item.data(Qt.ItemDataRole.UserRole))

    def navigate_target(self,kind,identity,detail=''):
        candidate=self.candidates[self.candidate_index] if self.candidates else None
        if not detail and candidate:
            match=next((t for t in conflict_targets(self.project,candidate) if t['kind']==kind and t['id']==identity),None)
            if match:detail=match['detail']
        if not self.flush_editor() or not self.flush_settings():return False
        if kind=='hit':
            marker=next((m for m in self.project.markers if m.id==identity),None)
            if marker is None:return False
            self.select_id(identity);self.seek_selected();tab=0
            if not detail:
                early,late=marker_timing_window(self.project,marker)
                detail=f'{marker.label}: target {marker.target}; {"required" if marker.locked else "unlocked"}; timing tolerance early {early}, late {late} frames. '+_global_context(self.project)
                if candidate:detail+=' '+_active_context(self.project,candidate,self.project.time(marker.frame),self.project.time(marker.frame))
        elif kind=='manual':
            rule=next((r for r in self.project.manual_overrides if r.id==identity),None)
            if rule is None:return False
            self.load_manual(rule);tab=6
        elif kind=='effect':
            row=next((r for r in range(self.effect_table.rowCount()) if self.effect_table.item(r,0).data(Qt.ItemDataRole.UserRole)==identity),None)
            if row is None:return False
            self.select_effect(row,0);self.effect_table.selectRow(row);tab=5
        else:return False
        self.tabs.setCurrentIndex(tab)
        if detail:
            prefix='' if self.candidates else 'Previous diagnostic; regenerate after your edits.\n'
            self.inspection_context.setPlainText(prefix+self.readable_context(detail));self.tabs.widget(tab).widget().layout().insertWidget(0,self.inspection_context);self.inspection_context.show()
        self.tabs.widget(tab).verticalScrollBar().setValue(0)
        return True

    def update_proposal_buttons(self):
        for button,candidate in zip(self.map_buttons,self.candidates):
            summary=proposal_summary(self.project,candidate)
            worst=summary['worst_required_frames']
            required=f'Required hit ≤ {float(worst):.3f} fr' if worst is not None else 'No required hits scored'
            lo,hi=summary['min_bpm'],summary['max_bpm']
            bpm=f'{float(lo):.4g}–{float(hi):.4g} BPM' if lo is not None else 'No tempo'
            button.setText(f'{candidate.name} · {candidate.meter[0]}/{candidate.meter[1]}'+(' · BLOCKED' if not candidate.valid else '')+'\n'+required+' · '+bpm+'\n'+f'{summary["tempo_region_count"]} regions · {summary["effect_region_count"]} effects · {summary["meter_change_count"]} meter changes'+'\n'+f'Largest boundary jump: {float(summary["largest_boundary_jump_bpm"]):.3f} BPM')
            button.setToolTip('Timing proposal, not a judgement of musical quality. Internal ramp samples are grouped into effect regions.\n'+candidate.explanation);button.setEnabled(True)

    def refresh_workflow_actions(self):
        if not hasattr(self,'save_as_action'):return
        for action in (self.save_as_action,self.save_copy_action,self.spotting_export_action,self.midi_export_action,self.cubase_export_action,self.daw_transfer_action,self.midi_import_action):action.setEnabled(self.job is None)
        self.spotting_export_button.setEnabled(self.job is None)

    def choose_variation_path(self,copy_only=False):
        current=self.project_path
        base=current.parent if current and not any((parent/'SHA256SUMS.txt').is_file() for parent in current.resolve().parents) else Path.home()/'Documents'
        stem=current.stem if current else re.sub(r'[<>:"/\\|?*]','_',self.project.title)
        path,_=QFileDialog.getSaveFileName(self,'Save a project copy' if copy_only else 'Save project as',str(base/(stem+(' copy' if copy_only else ' variation')+'.filmcue')),'Film Cue project (*.filmcue)')
        if not path:return None
        destination=Path(path if path.lower().endswith('.filmcue') else path+'.filmcue')
        if any((parent/'SHA256SUMS.txt').is_file() for parent in destination.resolve().parents):
            self.notice('Choose a project folder outside the packaged release.',True);return None
        if copy_only and current and destination.resolve()==current.resolve():
            self.notice('Save Copy needs a different filename; your current project was not overwritten.',True);return None
        return destination

    def save_as(self):
        if self.job:return False
        path=self.choose_variation_path()
        return self.save_to(path) if path else False

    def save_copy(self):
        if self.job:return False
        path=self.choose_variation_path(copy_only=True)
        if not path or not self.flush_editor() or not self.flush_settings():return False
        try:
            save_project(self.project,path)
            self.notice('Copy saved: '+str(path)+'. Your current project filename is unchanged.');return True
        except (ValueError,OSError) as error:
            self.notice('Copy failed; current project and filename retained. '+str(error),True);return False

    def export_spotting(self):
        if self.job or not self.flush_editor() or not self.flush_settings():return
        parent=QFileDialog.getExistingDirectory(self,'Choose a parent folder for a NEW spotting-only package')
        if not parent:return
        folder=Path(parent)/('FilmCue-spotting-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
        project=copy.deepcopy(self.project)
        self.start_job('Writing spotting report',lambda cancel,progress:export_spotting_bundle(project,folder,cancel),lambda report:self.notice(f'Spotting exported: {folder}. Source frames, timecodes and notes; no MIDI or musical placements.'))
