"""Spotting controls for per-project narrative colors and preview glow."""
import copy
from fractions import Fraction as F
from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QWidget,QHBoxLayout,QVBoxLayout,QFormLayout,
    QPushButton,QDoubleSpinBox,QLabel,QColorDialog,QSizePolicy)
from .controls import VisibleCheckBox
from .mood import color_for,palette_key


class MoodGlowMixin:
    def build_mood_controls(self,form,box):
        """Add mood/subtext rows and an independent, project-level glow panel."""
        self._loading_mood_controls=False
        self.mood_color_button=QPushButton('Color…');self.subtext_color_button=QPushButton('Color…')
        for label,editor,swatch,layer in (
            ('Surface emotion',self.mood_combo,self.mood_color_button,'mood'),
            ('Underlying subtext',self.subtext_edit,self.subtext_color_button,'subtext')):
            row=QWidget();layout=QHBoxLayout(row);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
            editor.setMinimumWidth(0);editor.setSizePolicy(QSizePolicy.Policy.Expanding,QSizePolicy.Policy.Fixed)
            swatch.setFixedWidth(78);swatch.setMinimumHeight(34)
            layout.addWidget(editor,1);layout.addWidget(swatch)
            form.addRow(label,row)
            swatch.clicked.connect(lambda checked=False,layer=layer:self.choose_narrative_color(layer))
        # Long custom terms should not force the Spotting column wider.
        self.mood_combo.setSizeAdjustPolicy(self.mood_combo.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.mood_combo.setMinimumContentsLength(1)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.mood_settings_panel=QWidget();layout=QVBoxLayout(self.mood_settings_panel);layout.setContentsMargins(0,0,0,0);layout.setSpacing(6)
        self.mood_glow_check=VisibleCheckBox('Mood glow');self.mood_glow_check.setToolTip('Show a diffuse narrative color surround around the picture preview.');layout.addWidget(self.mood_glow_check)
        row=QFormLayout();row.setContentsMargins(0,0,0,0);row.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        row.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.mood_transition_spin=QDoubleSpinBox();self.mood_transition_spin.setRange(0,10);self.mood_transition_spin.setDecimals(2)
        self.mood_transition_spin.setSingleStep(.25);self.mood_transition_spin.setSuffix(' s');self.mood_transition_spin.setKeyboardTracking(False)
        self.mood_transition_spin.setAccessibleName('Mood glow transition in seconds')
        self.mood_transition_spin.setToolTip('Start fading at each hit. Zero changes the colors instantly.')
        row.addRow('Color transition',self.mood_transition_spin);layout.addLayout(row)
        hint=QLabel('Emotion colors the surround; subtext adds a second color on the right. Color changes apply to this description throughout the project. Preview only.')
        hint.setWordWrap(True);hint.setObjectName('subtitle');hint.setMinimumWidth(0);layout.addWidget(hint);box.addWidget(self.mood_settings_panel)
        self.mood_combo.currentTextChanged.connect(self.update_mood_swatches)
        self.subtext_edit.textChanged.connect(self.update_mood_swatches)
        self.mood_glow_check.toggled.connect(self.apply_mood_settings)
        self.mood_transition_spin.valueChanged.connect(self.apply_mood_settings)
        self.load_mood_controls()

    def _narrative_text(self,layer):
        return self.mood_combo.currentText() if layer=='mood' else self.subtext_edit.text()

    def update_mood_swatches(self,*args):
        for layer,swatch,label in (('mood',self.mood_color_button,'Surface emotion'),('subtext',self.subtext_color_button,'Underlying subtext')):
            text=self._narrative_text(layer);color=color_for(self.project,layer,text)
            enabled=self.selected_marker() is not None and bool(palette_key(text))
            swatch.setEnabled(enabled);swatch.setAccessibleName(label+' color'+(': '+text.strip() if enabled else ' — enter a description first'))
            swatch.setToolTip(f'Change the color for “{text.strip()}” throughout this project.' if enabled else 'Enter a description to choose its color.')
            background=color or '#344f69';foreground='#10202b' if QColor(background).lightnessF()>.56 else '#ffffff'
            swatch.setStyleSheet(f'QPushButton{{background:{background};color:{foreground};border:2px solid #d4e2ee;border-radius:5px;padding:3px 5px;min-height:24px;}}'
                'QPushButton:focus{border:3px solid white;} QPushButton:disabled{background:#263a4c;color:#91a6b8;border-color:#61798e;}')

    def load_mood_controls(self):
        if not hasattr(self,'mood_glow_check'):return
        self._loading_mood_controls=True
        try:
            with QSignalBlocker(self.mood_glow_check),QSignalBlocker(self.mood_transition_spin):
                self.mood_glow_check.setChecked(self.project.mood_glow)
                self.mood_transition_spin.setValue(float(self.project.mood_transition_seconds))
            self.update_mood_swatches()
        finally:self._loading_mood_controls=False

    def choose_narrative_color(self,layer):
        text=self._narrative_text(layer)
        if not text.strip():return False
        selected=QColorDialog.getColor(QColor(color_for(self.project,layer,text)),self,
            'Color for “'+text.strip()[:80]+'”',QColorDialog.ColorDialogOption.DontUseNativeDialog)
        return self.set_narrative_color(layer,selected.name()) if selected.isValid() else False

    def set_narrative_color(self,layer,color):
        if layer not in ('mood','subtext') or not QColor(color).isValid():return False
        # A chosen swatch belongs to the newly entered description, not the
        # previously saved text. Failed edits remain visible and untouched.
        if not self.flush_editor():return False
        marker=self.selected_marker()
        if marker is None:return False
        key=palette_key(getattr(marker,layer))
        if not key:return False
        try:
            project=copy.deepcopy(self.project);palette=getattr(project,layer+'_colors')
            # Replace any differently spelled equivalent imported key.
            for existing in list(palette):
                if palette_key(existing)==key:del palette[existing]
            palette[key]=QColor(color).name();project.validate()
            if project!=self.project:
                self.snapshot();self.project=project;self.changed(False)
            self.load_mood_controls();self.notice('Color updated for this description throughout the project.');return True
        except ValueError as exc:self.notice(str(exc),True);return False

    def apply_mood_settings(self,*args):
        if self._loading_mood_controls:return
        enabled=self.mood_glow_check.isChecked();seconds=F(str(self.mood_transition_spin.value()))
        if not self.flush_editor():self.load_mood_controls();return False
        try:
            project=copy.deepcopy(self.project);project.mood_glow=enabled;project.mood_transition_seconds=seconds;project.validate()
            if project!=self.project:
                self.snapshot();self.project=project;self.changed(False)
            self.load_mood_controls();self.notice('Mood glow preview settings updated.');return True
        except ValueError as exc:self.load_mood_controls();self.notice(str(exc),True);return False
