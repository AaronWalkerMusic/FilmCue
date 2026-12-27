"""Film Cue native Windows preview. No network services or DAW control."""
import copy,json,sys,threading,time
from pathlib import Path
from fractions import Fraction as F
from datetime import datetime
from PySide6.QtCore import Qt,QThread,Signal,QUrl,QEvent,QTimer
from PySide6.QtGui import QColor,QFont,QAction,QKeySequence
from PySide6.QtWidgets import (QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QFormLayout,QGridLayout,QLabel,QPushButton,QLineEdit,QTextEdit,QComboBox,QSpinBox,QDoubleSpinBox,QCheckBox,QTableWidget,QTableWidgetItem,QHeaderView,QAbstractItemView,QAbstractButton,QAbstractSlider,QSplitter,QTabWidget,QScrollArea,QFileDialog,QMessageBox,QProgressBar,QButtonGroup,QSizePolicy)
from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput,QVideoSink
from .model import Project,Marker,Constraints,ClickSettings,PRIORITIES,TARGETS,CATEGORIES,parse_meters,parse_groups,marker_timing_window,hit_within_window
from .click_audio import GuideClickAudio
from .controls import VisibleCheckBox as QCheckBox,VisibleComboBox as QComboBox
from .transport import TransportUi
from .picture_ui import PictureUi
from .timing import Rate
from .solver import solve,Cancelled,tempo_jump_warnings
from .storage import load_project,save_project,project_data,set_selected_map,selected_candidate,musical_signature
from .exports import export_bundle
from .media import inspect_media,FrameReader,frame_image
from .overlays import cue_manifest,render_cue_video,lead_frames
from .widgets import VideoView,Timeline,TempoPlot,COLORS
from .musical_ui import MusicalUi
from .manual_ui import ManualUi
from .mood_ui import MoodGlowMixin
from .mood import DEFAULT_SUBTEXTS
from .visual_timing import earliest_cue_frame,validate_visual_timing
from .workflow_ui import WorkflowUi
from .workbench import WorkbenchUi
from .daw_ui import DawUi
from .daw_transfer import DAWS
from .paths import resource_root

VERSION='0.7.2'
ROOT=resource_root(__file__)

STYLE='''
QWidget{background:#142130;color:#dfebf5;font-family:"Segoe UI";font-size:10pt;}
QMainWindow{background:#101a26;} QLabel#brand{font-size:24pt;font-weight:700;letter-spacing:3px;color:#eff8ff;} QLabel#subtitle{color:#8ba6bb;font-size:9pt;}
QPushButton{background:#22364b;border:1px solid #344c63;border-radius:6px;padding:8px 12px;min-height:18px;} QPushButton:hover{background:#2c4861;} QPushButton:pressed{background:#385a73;} QPushButton:disabled{color:#687c8f;background:#1a2a3b;border-color:#25394c;}
QPushButton#primary{background:#6bdfc6;border-color:#6bdfc6;color:#102a2b;font-weight:650;} QPushButton#primary:hover{background:#8cedd8;} QPushButton:checked{border:2px solid #6bdfc6;background:#21443f;}
QLineEdit,QTextEdit,QComboBox,QSpinBox,QDoubleSpinBox{background:#0c1825;border:1px solid #344b60;border-radius:4px;padding:6px;selection-background-color:#307666;} QLineEdit:focus,QTextEdit:focus{border-color:#6bdfc6;}
QComboBox::drop-down{border:none;width:22px;} QTabWidget::pane{border:1px solid #2a4053;border-radius:5px;} QTabBar::tab{background:#1a2b3c;padding:10px 14px;color:#a8bfd0;} QTabBar::tab:selected{color:#73e5ce;background:#22394c;}
QTableWidget{background:#0e1a27;alternate-background-color:#152536;border:1px solid #2c4258;gridline-color:#263c50;selection-background-color:#29566a;} QHeaderView::section{background:#20354a;color:#afc5d8;padding:7px;border:none;font-size:9pt;} QTableWidget::item{padding:5px;} QSplitter::handle{background:#10202d;width:8px;}
QScrollArea{border:none;} QScrollBar:vertical{background:#122231;width:12px;} QScrollBar::handle:vertical{background:#3c566e;min-height:24px;} QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;} QProgressBar{border:1px solid #2d485e;border-radius:4px;text-align:center;} QProgressBar::chunk{background:#3a9b88;} QToolTip{background:#294155;color:#f4f8fb;border:1px solid #6bdfc6;}
'''

class Job(QThread):
    done=Signal(object);failed=Signal(str);cancelled=Signal();progress=Signal(int)
    def __init__(self,func):super().__init__();self.func=func;self.stop_event=threading.Event()
    def run(self):
        try:
            value=self.func(self.stop_event.is_set,self.progress.emit)
            self.done.emit(value) # Functions check cancellation before committing their result.
        except Cancelled:self.cancelled.emit()
        except Exception as e:self.failed.emit(str(e))

class Decoder(QThread):
    ready=Signal(int,object);failed=Signal(str)
    def __init__(self,info):super().__init__();self.info=info;self.condition=threading.Condition();self.requested=None;self.stopping=False
    def request(self,index):
        with self.condition:self.requested=index;self.condition.notify()
    def stop(self):
        with self.condition:self.stopping=True;self.condition.notify()
    def run(self):
        reader=None
        try:
            reader=FrameReader(self.info)
            while True:
                with self.condition:
                    while self.requested is None and not self.stopping:self.condition.wait()
                    if self.stopping:break
                    index=self.requested;self.requested=None
                image=frame_image(reader.read(index))
                with self.condition:
                    if self.stopping:break
                    if self.requested is not None:continue
                self.ready.emit(index,image)
        except Exception as e:self.failed.emit(str(e))
        finally:
            if reader:reader.close()

def button(text,callback,primary=False):
    b=QPushButton(text);b.clicked.connect(callback)
    if primary:b.setObjectName('primary')
    return b

def combo(values):
    c=QComboBox();c.addItems(values);return c

NARRATIVE_DEFAULTS={
    'subtext':['']+list(DEFAULT_SUBTEXTS),
    'mood':['','Warmth','Fear','Grief','Joy','Wonder','Unease','Hope','Tenderness','Love','Longing','Nostalgia','Melancholy','Loneliness','Despair','Anger','Rage','Resentment','Shame','Guilt','Pride','Triumph','Relief','Calm','Curiosity','Confusion','Suspicion','Dread','Awe','Playfulness','Irony','Defiance','Vulnerability','Determination','Resignation'],
    'intention':['Support','Contrast','Intensify','Understate','Silence','Foreshadow','Conceal','Reveal','Misdirect','Build suspense','Release tension','Humanize','Distance the audience','Connect characters','Isolate a character','Suggest memory','Suggest danger','Create momentum','Suspend time','Mark a turning point','Bridge a transition','Leave room for dialogue','Establish place','Establish a motif','Transform a motif','Create ambiguity','Undercut certainty','Celebrate','Mourn','Withhold resolution'],
    'tension':['Still','Restrained','Building','Peak','Release','Weightless','Settled','Low simmer','Fragile calm','Held breath','Anticipation','Restless','Pulsing','Urgent','Driving','Escalating','Unstable','Volatile','Overwhelming','Explosive','Sustained pressure','Sudden drop','Decaying','Exhausted','Aftershock','Recovering','Unresolved','Suspended','Renewed energy']}


class MainWindow(PictureUi,TransportUi,WorkflowUi,MoodGlowMixin,ManualUi,WorkbenchUi,DawUi,MusicalUi,QMainWindow):
    def __init__(self):
        super().__init__();self.project=Project();self.project_path=None;self.dirty=False;self.revision=0;self.undo_stack=[];self.redo_stack=[];self.saved_data=project_data(self.project)
        self.current_frame=0;self.displayed_frame=-1;self.selected_id=None;self.editor_dirty=False;self.settings_dirty=False;self.loading_settings=False;self.loading_editor=False;self.candidates=[];self.candidate_index=0;self.media=None;self.decoder=None;self.job=None;self._job_result=None;self._job_error=None;self._close_after_job=False
        self.preview_end=None;self.pending_play_frame=None;self.click_dirty=False;self.loading_click=False;self._click_start_frame=None;self._click_stalled=False
        self.init_workbench()
        self.setWindowTitle('Film Cue • Windows preview');self.resize(1440,950);self.setMinimumSize(1120,760);self.setStyleSheet(STYLE)
        self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.audio.setVolume(.35);self.player.setAudioOutput(self.audio);self.sink=QVideoSink(self);self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self.video_frame);self.player.errorOccurred.connect(lambda error,text:self.notice('Playback error: '+text,True));self.player.playbackStateChanged.connect(self.playback_changed)
        self.player.mediaStatusChanged.connect(self.media_status_changed)
        self.click_audio=GuideClickAudio(ROOT/'demo',self);self.click_audio.failed.connect(lambda text:self.notice(text,True))
        self.build_ui();QApplication.instance().installEventFilter(self);self.refresh();self.load_settings_controls()

    def build_ui(self):
        central=QWidget();self.setCentralWidget(central);layout=QVBoxLayout(central);layout.setContentsMargins(18,10,18,10);layout.setSpacing(7)
        header=QHBoxLayout();brand=QVBoxLayout();title=QLabel('FILM CUE');title.setObjectName('brand');sub=QLabel('PICTURE  /  STORY  /  MUSICAL TIME');sub.setObjectName('subtitle');brand.addWidget(title);brand.addWidget(sub);header.addLayout(brand);header.addStretch()
        self.open_video_button=button('Open video',self.open_video);self.open_button=button('Open project',self.open_project);self.demo_button=button('Try the demo',self.open_demo);self.save_button=button('Save',self.save);self.spotting_export_button=button('Export spotting',self.export_spotting);self.export_button=button('DAW transfer…',self.open_daw_transfer,True)
        for b in (self.open_video_button,self.open_button,self.demo_button,self.save_button,self.spotting_export_button,self.export_button):header.addWidget(b)
        layout.addLayout(header)
        self.title_label=QLabel();self.title_label.setStyleSheet('font-size:13pt;font-weight:600;color:#c9dce9;');layout.addWidget(self.title_label)
        availability=QHBoxLayout();self.output_status=QLabel();self.output_status.setWordWrap(True);self.output_status.setTextFormat(Qt.TextFormat.PlainText);self.output_status.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);self.output_status.setStyleSheet('color:#ffbd86;');availability.addWidget(self.output_status,1)
        self.review_map_button=button('Review tempo maps',self.review_tempo_maps);availability.addWidget(self.review_map_button);layout.addLayout(availability)
        split=QSplitter(Qt.Orientation.Horizontal);layout.addWidget(split,1);left=QWidget();lv=QVBoxLayout(left);lv.setContentsMargins(0,0,0,0);lv.setSpacing(8);split.addWidget(left)
        lv=self.build_picture(lv)
        self.build_transport(lv)
        row=QHBoxLayout();row.addWidget(button('+ Hit   M',self.add_marker,True));row.addWidget(button('Cue starts here',self.cue_here));self.mute=QCheckBox('Mute scene');self.mute.toggled.connect(self.audio.setMuted);self.mute.toggled.connect(lambda muted:self.stop_scrub() if muted else None);row.addWidget(self.mute);self.click_check=QCheckBox('Guide click');self.click_check.setToolTip('Audition the selected tempo map. Use Options for accents, subdivisions and volume.');self.click_check.toggled.connect(self.guide_toggled);row.addWidget(self.click_check);row.addWidget(button('Options…',lambda:self.tabs.setCurrentIndex(4)));row.addWidget(self.scrub_audio);row.addStretch();row.addWidget(self.scene_volume);lv.addLayout(row)
        ruler_row=QHBoxLayout();ruler_row.addWidget(QLabel('Timeline ruler'));self.ruler_mode=combo(['Timecode / frames','Bars / beats · meter / tempo']);self.ruler_mode.setToolTip('Musical ruler uses the currently selected valid tempo map.');self.ruler_mode.currentIndexChanged.connect(self.ruler_changed);self.ruler_mode.setMinimumContentsLength(21);ruler_row.addWidget(self.ruler_mode);ruler_row.addStretch();ruler_row.addWidget(QLabel('Zoom'));self.zoom=combo(['1×','2×','4×','8×','16×']);self.zoom.setMinimumContentsLength(2);self.zoom.currentIndexChanged.connect(lambda i:self.timeline.set_zoom(2**i));ruler_row.addWidget(self.zoom);ruler_row.addWidget(button('Tempo & meter…',self.open_tempo_settings));lv.addLayout(ruler_row)
        self.timeline=Timeline();self.timeline.seek.connect(self.scrub_to_frame);self.timeline.selected.connect(self.select_id);self.timeline.moved.connect(self.move_marker);lv.addWidget(self.timeline)
        from PySide6.QtWidgets import QScrollBar
        self.timeline_scroll=QScrollBar(Qt.Orientation.Horizontal);self.timeline_scroll.setAccessibleName('Timeline horizontal position')
        self.timeline_scroll.setToolTip('Move through the zoomed timeline. The mouse wheel over the ruler zooms around the pointer.')
        self.timeline_scroll.setStyleSheet('QScrollBar:horizontal{background:#0c1825;height:18px;border:1px solid #344b60;} QScrollBar::handle:horizontal{background:#527c91;min-width:28px;} QScrollBar::add-line:horizontal,QScrollBar::sub-line:horizontal{width:0;}')
        self.timeline_scroll.valueChanged.connect(self.timeline.set_start);lv.addWidget(self.timeline_scroll)
        def sync_timeline_view():
            t=self.timeline;count=t.project.frame_count if t.project else 1440
            self.timeline_scroll.blockSignals(True);self.timeline_scroll.setRange(0,max(0,count-t.span));self.timeline_scroll.setPageStep(t.span)
            self.timeline_scroll.setSingleStep(max(1,t.span//20));self.timeline_scroll.setValue(t.start);self.timeline_scroll.setEnabled(count>t.span);self.timeline_scroll.blockSignals(False)
            self.zoom.blockSignals(True);self.zoom.setCurrentIndex((1,2,4,8,16).index(t.zoom));self.zoom.blockSignals(False)
        self.timeline.viewChanged.connect(sync_timeline_view);sync_timeline_view()
        tools=QHBoxLayout();self.search=QLineEdit();self.search.setPlaceholderText('Find hits or narrative notes…');self.search.textChanged.connect(self.refresh_table);tools.addWidget(self.search,1);tools.addWidget(button('Undo',self.undo));tools.addWidget(button('Redo',self.redo));tools.addWidget(button('Duplicate',self.duplicate_marker));self.delete_button=button('Delete selected · Del',self.delete_marker);tools.addWidget(self.delete_button);lv.addLayout(tools)
        self.marker_table=QTableWidget(0,7);self.marker_table.setHorizontalHeaderLabels(['Source timecode','Hit','Priority','Grid','Story / subtext','Remove','Position']);self.marker_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows);self.marker_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection);self.marker_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);self.marker_table.setAlternatingRowColors(True);self.marker_table.verticalHeader().hide();self.marker_table.verticalHeader().setDefaultSectionSize(40);self.marker_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents);self.marker_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.Stretch);self.marker_table.horizontalHeader().setSectionResizeMode(4,QHeaderView.ResizeMode.Stretch);self.marker_table.itemSelectionChanged.connect(self.table_selection);self.marker_table.cellDoubleClicked.connect(lambda r,c:self.seek_selected());lv.addWidget(self.marker_table,2)
        side=QWidget();self.editor_side=side;side_layout=QVBoxLayout(side);side_layout.setContentsMargins(0,0,0,0)
        self.section_selector=combo([]);self.section_selector.setAccessibleName('Workspace section');side_layout.addWidget(self.section_selector)
        self.tabs=QTabWidget();self.tabs.setMinimumWidth(395);self.tabs.tabBar().hide();side_layout.addWidget(self.tabs);split.addWidget(side);split.setSizes([900,450])
        self.build_editor();self.build_maps();self.build_settings();self.build_cues();self.build_click_options();self.build_effects();self.build_manual()
        self.section_selector.addItems([self.tabs.tabText(i) for i in range(self.tabs.count())]);self.section_selector.currentIndexChanged.connect(self.tabs.setCurrentIndex);self.tabs.currentChanged.connect(self.section_selector.setCurrentIndex)
        footer=QHBoxLayout();self.status=QLabel('Open a scene, spot the story, then compare maps.');self.status.setWordWrap(True);footer.addWidget(self.status,1);self.progress=QProgressBar();self.progress.setRange(0,0);self.progress.setMaximumWidth(180);self.progress.hide();footer.addWidget(self.progress);self.cancel_button=button('Cancel',self.cancel_job);self.cancel_button.hide();footer.addWidget(self.cancel_button);layout.addLayout(footer)
        for keys,func in [('Ctrl+S',self.save),('Ctrl+O',self.open_project),('Ctrl+M',self.add_marker),('Ctrl+Z',self.undo),('Ctrl+Y',self.redo)]:
            action=QAction(self);action.setShortcut(QKeySequence(keys));action.triggered.connect(func);self.addAction(action)
        self.build_workflow_actions()

    def scroll_tab(self,label):
        page=QWidget();box=QVBoxLayout(page);box.setContentsMargins(15,15,15,15);box.setSpacing(12);scroll=QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(page);self.tabs.addTab(scroll,label);return box

    def build_editor(self):
        box=self.scroll_tab('Spotting');hint=QLabel('Give each moment a musical purpose.\nM adds a hit without interrupting playback.');hint.setWordWrap(True);hint.setObjectName('subtitle');box.addWidget(hint)
        self.editor_panel=QWidget();form=QFormLayout(self.editor_panel);form.setContentsMargins(0,0,0,0);form.setSpacing(10)
        self.label_edit=QLineEdit();self.position_edit=QSpinBox();self.position_edit.setMaximum(20_000_000);self.marker_tc=QLineEdit();self.priority_combo=combo(list(PRIORITIES));self.target_combo=combo(TARGETS);self.category_combo=combo(CATEGORIES);self.position_lock_check=QCheckBox('Lock hit position');self.position_lock_check.setToolTip('Prevent dragging or changing this hit’s picture time.');self.lock_check=QCheckBox('Require alignment');self.lock_check.setToolTip('Require the chosen grid to fall within this hit’s early/late frame allowance. Scene default uses Default hit allowance in Tempo & scene.')
        for label,w in [('Hit name',self.label_edit),('File frame',self.position_edit),('Source timecode',self.marker_tc),('',self.position_lock_check),('Priority',self.priority_combo),('Alignment',self.target_combo),('Category',self.category_combo),('',self.lock_check)]:form.addRow(label,w)
        self.downbeat_check=QCheckBox('Must land on a downbeat');self.downbeat_check.setToolTip('Require beat 1 of a bar at this hit. The selected meter policy controls whether meters can change.');form.addRow(self.downbeat_check);self.downbeat_check.toggled.connect(self.downbeat_changed)
        self.hit_window_mode=combo(['Scene default','Exact','Custom']);form.addRow('Hit allowance',self.hit_window_mode)
        allowance=QWidget();aw=QHBoxLayout(allowance);aw.setContentsMargins(0,0,0,0);aw.setSpacing(6)
        self.hit_early=QLineEdit('0');self.hit_late=QLineEdit('0')
        for label,w in [('Early (frames)',self.hit_early),('Late (frames)',self.hit_late)]:
            caption=QLabel(label);caption.setWordWrap(True);caption.setMaximumWidth(85)
            aw.addWidget(caption);aw.addWidget(w,1);w.setToolTip('Allowed grid displacement in frames, 0–120. Enter a decimal or exact fraction, such as 1/3.');w.textEdited.connect(self.editor_changed);w.textChanged.connect(lambda:self.editor_changed() if not self.loading_editor else None)
        form.addRow(allowance);self.hit_window_hint=QLabel();self.hit_window_hint.setWordWrap(True);self.hit_window_hint.setObjectName('subtitle');form.addRow(self.hit_window_hint)
        self.hit_default_button=button('Edit scene default…',self.open_hit_default);form.addRow(self.hit_default_button)
        self.hit_window_mode.currentIndexChanged.connect(self.hit_window_changed)
        self.mood_combo=combo(NARRATIVE_DEFAULTS['mood'])
        self.subtext_edit=combo(NARRATIVE_DEFAULTS['subtext']);self.intention_combo=combo(NARRATIVE_DEFAULTS['intention']);self.tension_combo=combo(NARRATIVE_DEFAULTS['tension'])
        for w in (self.mood_combo,self.subtext_edit,self.intention_combo,self.tension_combo):
            w.setEditable(True);w.setInsertPolicy(QComboBox.InsertPolicy.NoInsert);w.setToolTip('Choose a suggestion or type your own. Saved project descriptions become suggestions for other hits.')
        self.build_mood_controls(form,box);box.removeWidget(self.mood_settings_panel)
        self.notes_edit=QTextEdit();self.notes_edit.setMaximumHeight(100);self.notes_edit.setPlaceholderText('Perspective, dramatic function, orchestration, or things to leave unsaid…');form.addRow('Story notes',self.notes_edit)
        box.addWidget(self.editor_panel);self.apply_button=button('Apply marker edits',self.apply_marker,True);box.addWidget(self.apply_button);self.move_here_button=button('Move hit to playhead',self.marker_here);box.addWidget(self.move_here_button);box.addWidget(self.mood_settings_panel);box.addStretch()
        for w in [self.label_edit,self.marker_tc]:w.textEdited.connect(self.editor_changed)
        self.position_edit.valueChanged.connect(self.position_changed)
        for w in [self.priority_combo,self.target_combo,self.category_combo,self.mood_combo,self.subtext_edit,self.intention_combo,self.tension_combo]:w.currentTextChanged.connect(self.editor_changed)
        self.notes_edit.textChanged.connect(self.editor_changed);self.lock_check.toggled.connect(self.editor_changed);self.position_lock_check.toggled.connect(self.position_lock_changed)

    def build_maps(self):
        box=self.scroll_tab('Tempo maps');self.generate_button=button('Generate three maps',self.generate_maps,True);box.addWidget(self.generate_button)
        proposal_hint=QLabel('Timing proposals for your review. Scores describe alignment and tempo changes; they do not establish narrative understanding or musical quality.');proposal_hint.setWordWrap(True);proposal_hint.setObjectName('subtitle');box.addWidget(proposal_hint)
        box.addWidget(button('Desired tempo & meter…',self.open_tempo_settings));self.manual_entry_button=button('Required tempo / meter…',self.open_manual);box.addWidget(self.manual_entry_button)
        self.workbench_button=button('Tempo workbench…',self.open_workbench);self.workbench_button.setToolTip('Open a wide tempo / meter editor with A/B comparison and audition loops.');box.addWidget(self.workbench_button)
        self.map_buttons=[];self.map_group=QButtonGroup(self)
        for i,name in enumerate(['Sync-first','Musical-first','Balanced']):
            b=button(name,lambda checked=False,i=i:self.select_candidate(i));b.setCheckable(True);b.setEnabled(False);self.map_group.addButton(b,i);self.map_buttons.append(b);box.addWidget(b)
        self.build_conflict_navigation(box)
        self.map_summary=QLabel('Set your tempo limits in Scene, then generate alternatives.');self.map_summary.setWordWrap(True);box.addWidget(self.map_summary)
        self.plot=TempoPlot();box.addWidget(self.plot)
        self.beat_label=QLabel('BAR —  /  BEAT —');self.beat_label.setStyleSheet('font:15pt Consolas;color:#6bdfc6;');box.addWidget(self.beat_label)
        self.error_table=QTableWidget(0,3);self.error_table.setHorizontalHeaderLabels(['Hit','± frames','± ms']);self.error_table.verticalHeader().hide();self.error_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers);self.error_table.horizontalHeader().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch);self.error_table.horizontalHeader().setSectionResizeMode(1,QHeaderView.ResizeMode.ResizeToContents);self.error_table.horizontalHeader().setSectionResizeMode(2,QHeaderView.ResizeMode.ResizeToContents);self.error_table.setMinimumHeight(180);box.addWidget(self.error_table)
        self.error_table.cellDoubleClicked.connect(self.navigate_error_row);self.error_table.setToolTip('Double-click a hit to open its editor at the source frame, with its requirements visible.');self.error_table.verticalHeader().setDefaultSectionSize(54)
        self.warning_label=QLabel();self.warning_label.setWordWrap(True);self.warning_label.setStyleSheet('color:#ffbd86;');box.addWidget(self.warning_label)
        self.build_map_sections(box)
        footer=QLabel('Positive error = musical grid later than picture.\nMixed meters and hit-anchored effects use the same map for preview and MIDI. Guide click uses an independent audio sample clock. DAW import is untested.');footer.setWordWrap(True);footer.setObjectName('subtitle');box.addWidget(footer);box.addStretch()

    def build_settings(self):
        box=self.scroll_tab('Tempo & scene');heading=QLabel('Desired tempo & meter — search preferences');heading.setWordWrap(True);box.addWidget(heading);box.addWidget(button('Required tempo / meter…',self.open_manual));form=QFormLayout();form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows);self.project_title=QLineEdit();form.addRow('Cue title',self.project_title);self.source_tc=QLineEdit();form.addRow('Source frame 0',self.source_tc);self.cue_frame=QSpinBox();self.cue_frame.setMaximum(20_000_000);form.addRow('Cue start frame',self.cue_frame);self.drop_check=QCheckBox('Drop-frame numbering');form.addRow('',self.drop_check)
        self.bpm_controls={}
        for name,label,value in [('min_bpm','Minimum BPM',60),('initial_bpm','Desired BPM',110),('max_bpm','Maximum BPM',180),('max_jump','Max automatic jump (BPM)',45),('tolerance_frames','Default hit allowance (frames)',.5)]:
            caption=QLabel(label);caption.setWordWrap(True);caption.setMaximumWidth(190)
            s=QDoubleSpinBox();s.setDecimals(3);s.setRange(0,300);s.setValue(value);form.addRow(caption,s);self.bpm_controls[name]=s
        self.bpm_controls['max_jump'].setToolTip('Largest change between automatically chosen quarter-note tempos. An explicitly locked tempo or authored effect can require a larger change; map warnings identify those exceptions.')
        self.bpm_controls['tolerance_frames'].setToolTip('Default allowance on each side of a required picture hit. 0.5 means half a video frame, not half a second. Individual hit settings can override it.')
        self.build_preferences(form)
        self.meters_edit=QLineEdit('4/4, 3/4, 6/8');self.meters_edit.setPlaceholderText('5/4, 5/8, 7/8, 13/16…');form.addRow('Allowed meters',self.meters_edit)
        meter_row=QWidget();ml=QHBoxLayout(meter_row);ml.setContentsMargins(0,0,0,0);self.meter_preset=combo(['2/4','3/4','4/4','5/4','6/4','7/4','3/8','5/8','6/8','7/8','9/8','11/8','12/8','13/8','15/8','5/16','7/16','13/16']);ml.addWidget(self.meter_preset,1);ml.addWidget(button('Add',self.add_meter_preset));form.addRow('Quick add',meter_row)
        meter_help=QLabel('Type any numerator 1–255 over 1, 2, 4, 8, 16, 32, 64 or 128. Separate meters with commas. Up to 32 choices. Desired meter must be in this list. Enable meter changes to let maps combine them at bar boundaries.');meter_help.setWordWrap(True);form.addRow(meter_help)
        box.addLayout(form);box.addWidget(button('Apply scene settings',self.apply_settings,True))
        self.media_label=QLabel('No video linked. You can still build a map from markers.');self.media_label.setWordWrap(True);self.media_label.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);self.media_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse);box.addWidget(self.media_label)
        box.addWidget(button('Relink project video',self.relink));note=QLabel('Frame rate is detected from the video. Source timecode and cue start are separate. MIDI beat 0 begins at cue start.\n\nPicture limits: constant-frame-rate, square-pixel MOV/MP4. Add accelerando, ritardando or fermata in Tempo effects. Ramps export as finite MIDI tempo steps. Full roadmap is retained in OWNER_SPEC.md.');note.setWordWrap(True);note.setObjectName('subtitle');box.addWidget(note);box.addStretch()
        for w in (self.project_title,self.source_tc):w.textEdited.connect(self.settings_changed)
        self.cue_frame.valueChanged.connect(self.settings_changed);self.drop_check.toggled.connect(self.settings_changed)
        for w in self.bpm_controls.values():w.valueChanged.connect(self.settings_changed)
        self.meters_edit.textChanged.connect(self.settings_changed)

    def add_meter_preset(self):
        text=self.meters_edit.text().strip();addition=self.meter_preset.currentText()
        try:meters=parse_meters(text) if text else []
        except ValueError as e:self.notice(str(e),True);return
        meter=tuple(map(int,addition.split('/')))
        if meter not in meters:meters.append(meter)
        self.meters_edit.setText(', '.join(f'{n}/{d}' for n,d in meters))

    def build_cues(self):
        box=self.scroll_tab('Visual cues');box.addWidget(QLabel('Visual cues for this hit'))
        self.cue_selector=QComboBox();self.cue_selector.setMinimumContentsLength(18);self.cue_selector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon);self.cue_selector.currentIndexChanged.connect(self.cue_selected);box.addWidget(self.cue_selector)
        self.cue_heading=QLabel('Select a hit to attach a streamer or punch.');self.cue_heading.setWordWrap(True);box.addWidget(self.cue_heading)
        self.cue_panel=QWidget();form=QFormLayout(self.cue_panel);form.setContentsMargins(0,0,0,0);form.setSpacing(12);form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.streamer_check=QCheckBox('Enable streamer');self.punch_check=QCheckBox('Punch / visual click')
        self.lead_seconds=QDoubleSpinBox();self.lead_seconds.setRange(.001,60);self.lead_seconds.setDecimals(3);self.lead_seconds.setValue(2)
        self.streamer_width=QSpinBox();self.streamer_width.setRange(1,10);self.streamer_width.setValue(1);self.streamer_width.setSuffix('%')
        self.punch_frames=QSpinBox();self.punch_frames.setRange(1,120);self.punch_frames.setValue(1)
        self.punch_size=QSpinBox();self.punch_size.setRange(5,70);self.punch_size.setValue(14);self.punch_size.setSuffix('%')
        self.cue_color=combo(['#75e6ce','#ffffff','#ff0000','#ffcc00','#66aaff']);self.cue_color.setEditable(True)
        self.cue_opacity=QSpinBox();self.cue_opacity.setRange(10,100);self.cue_opacity.setValue(100);self.cue_opacity.setSuffix('%')
        for label,w in [('',self.streamer_check),('Lead (seconds)',self.lead_seconds),('Line width',self.streamer_width),('',self.punch_check),('Punch (frames)',self.punch_frames),('Punch diameter',self.punch_size),('Color #RRGGBB',self.cue_color),('Opacity',self.cue_opacity)]:form.addRow(label,w)
        self.build_pulse_controls(form)
        box.addWidget(self.cue_panel);self.cue_apply=button('Apply cues',self.apply_marker,True);box.addWidget(self.cue_apply)
        self.cue_details=QLabel();self.cue_details.setWordWrap(True);box.addWidget(self.cue_details)
        preview_row=QHBoxLayout();self.cue_jump_button=button('Show hit',self.seek_selected);self.cue_preview_button=button('Preview cue',self.preview_selected_cue,True);preview_row.addWidget(self.cue_jump_button);preview_row.addWidget(self.cue_preview_button);box.insertLayout(3,preview_row)
        self.render_button=button('Render cue video…',self.render_video,True);box.addWidget(self.render_button)
        hint=QLabel('A new MOV contains picture cues and copied original audio. Source files stay unchanged.\n\nLead rounds to the nearest frame (half upward). The line reaches the right edge on the hit; a one-frame punch appears only on that frame. Earlier cues paint first. Any clipped lead or punch is reported.');hint.setWordWrap(True);hint.setObjectName('subtitle');box.addWidget(hint);box.addStretch()
        for w in [self.streamer_check,self.punch_check]:w.toggled.connect(self.editor_changed)
        for w in [self.lead_seconds,self.streamer_width,self.punch_frames,self.punch_size,self.cue_opacity]:w.valueChanged.connect(self.editor_changed)
        self.cue_color.currentTextChanged.connect(self.editor_changed)

    def build_click_options(self):
        box=self.scroll_tab('Guide click');intro=QLabel('Audition the selected tempo map while picture plays. Each beat uses the meter denominator: in 7/8, a beat is an eighth note.');intro.setWordWrap(True);box.addWidget(intro)
        form=QFormLayout();self.click_accent=QCheckBox('Accent the first beat of each bar');self.click_accent.setChecked(True);form.addRow(self.click_accent)
        self.click_subdivision=combo(['Beats only','2 clicks per beat','3 clicks per beat','4 clicks per beat']);form.addRow('Subdivision',self.click_subdivision)
        self.click_groups=QLineEdit();self.click_groups.setPlaceholderText('Optional, e.g. 2+2+3 for 7/8');form.addRow('Accent groups',self.click_groups)
        self.click_volume=QSpinBox();self.click_volume.setRange(0,100);self.click_volume.setSuffix('%');self.click_volume.setValue(30);form.addRow('Click volume',self.click_volume);box.addLayout(form)
        box.addWidget(button('Apply click options',self.apply_click_settings,True));self.click_detail=QLabel();self.click_detail.setWordWrap(True);box.addWidget(self.click_detail)
        hint=QLabel('Turn Guide click on beneath the picture, then Play. Downbeats, group starts, beats and subdivisions have different tones and levels.\n\nClicks are placed at exact audio sample positions, independent of video refresh. Beat 1 receives the downbeat accent. Starting between beats waits for the next scheduled pulse. Hardware output latency can affect alignment with picture.');hint.setWordWrap(True);hint.setObjectName('subtitle');box.addWidget(hint);box.addStretch()
        self.click_accent.toggled.connect(self.click_options_changed);self.click_subdivision.currentIndexChanged.connect(self.click_options_changed);self.click_groups.textChanged.connect(self.click_options_changed);self.click_volume.valueChanged.connect(self.click_options_changed)

    def load_click_controls(self):
        self.loading_click=True;s=self.project.click_settings
        self.click_accent.setChecked(s.accent_downbeat);self.click_subdivision.setCurrentIndex(s.subdivisions-1);self.click_groups.setText(s.groups);self.click_volume.setValue(s.volume)
        self.loading_click=False;self.click_dirty=False;self.update_click_detail()
    def click_options_changed(self,*args):
        if not self.loading_click:self.click_dirty=True;self.notice('Click options pending — Apply, Save or Play will commit them.')
    def apply_click_settings(self):
        try:
            settings=ClickSettings(self.click_subdivision.currentIndex()+1,self.click_accent.isChecked(),self.click_groups.text().strip(),self.click_volume.value());settings.validate()
            if settings!=self.project.click_settings:self.snapshot();self.project.click_settings=settings;self.changed(False)
            self.load_click_controls();self.restart_click_audio();return True
        except ValueError as e:self.notice(str(e),True);return False
    def stop_clicks(self):
        self.click_audio.stop()

    def restart_click_audio(self,start_frame=None):
        self.stop_clicks()
        if not self.media or not self.click_check.isChecked() or self.playback_block_reason() or self._click_stalled:return
        if self.player.playbackState()!=QMediaPlayer.PlaybackState.PlayingState:return
        file_seconds=self.project.rate.seconds(start_frame) if start_frame is not None else F(self.player.position(),1000)
        cue_seconds=file_seconds-self.project.rate.seconds(self.project.cue_start)
        duration=self.project.rate.seconds(self.project.frame_count)-file_seconds
        if self._audition:duration=min(duration,self.project.rate.seconds(self._audition.end)-file_seconds)
        try:self.click_audio.start(self.playback_candidate(),self.project.click_settings,cue_seconds,duration)
        except (ValueError,OSError) as exc:self.notice('Guide click unavailable: '+str(exc),True)

    def guide_toggled(self,enabled):
        self.stop_clicks()
        if enabled and self.click_dirty and not self.apply_click_settings():self.click_check.setChecked(False)
        if enabled and (reason:=self.playback_block_reason()):self.notice('Guide click is silent: '+reason,True)
        self.restart_click_audio();self.update_click_detail()
    def update_click_detail(self):
        self.refresh_output_status()
        if reason:=self.playback_block_reason():self.click_detail.setText('Guide click is silent: '+reason);return
        c=self.playback_candidate();meter=c.meter_at(c.beat_at(max(F(0),self.project.time(self.current_frame))));groups=parse_groups(self.project.click_settings.groups)
        text=f'Current meter: {meter[0]}/{meter[1]}.'+(' Accents follow meter changes.' if len(c.meters)>1 else '')
        if groups and sum(groups)!=meter[0]:text+=f' Accent groups total {sum(groups)}, so this map uses ordinary beat accents. Change the groups to total {meter[0]}.'
        elif groups:text+=' Group accents: '+'+'.join(map(str,groups))+'.'
        self.click_detail.setText(text)

    def output_block_reason(self):
        if not self.candidates:return 'Generate a tempo map for the current hits and settings first.'
        candidate=self.candidates[self.candidate_index]
        if not candidate.valid:return '\n'.join(candidate.warnings) or 'The selected map does not satisfy the current requirements.'
        return ''

    def refresh_output_status(self):
        reason=self.output_block_reason()
        pending=any(getattr(self,name,False) for name in ('editor_dirty','settings_dirty','manual_dirty','effects_dirty'))
        summary=reason.splitlines()[0] if reason else ''
        if len(summary)>200:summary=summary[:197]+'…'
        count=len(self.candidates[self.candidate_index].warnings) if self.candidates else 0
        if count>1:summary+=f' (+{count-1} more issues; Review tempo maps.)'
        text=('MIDI export and guide click unavailable — '+summary+' Spotting can export without a tempo map.') if reason else ('Edits pending — Export will apply them and check the map again.' if pending else '')
        self.output_status.setText(text);self.output_status.setVisible(bool(text));self.output_status.setToolTip(text)
        self.output_status.setMaximumHeight(self.output_status.fontMetrics().lineSpacing()*3+6)
        self.review_map_button.setVisible(bool(reason));self.review_map_button.setEnabled(self.job is None)
        # An unavailable action remains clickable so it can explain how to recover.
        # The export handler checks the flushed map before even opening a chooser.
        self.export_button.setEnabled(self.job is None)
        self.export_button.setToolTip(('Unavailable: '+reason) if reason else 'Export the current validated tempo map and spotting package.')
        self.click_check.setToolTip(('Silent: '+reason) if reason else 'Audition the selected tempo map during playback. Options controls accents, subdivisions and volume.')
        self.refresh_workflow_actions()

    def review_tempo_maps(self):
        self.tabs.setCurrentIndex(1);self.tabs.widget(1).verticalScrollBar().setValue(0)

    def notice(self,text,error=False):
        self.refresh_output_status()
        self.status.setText(text);self.status.setStyleSheet('color:'+('#ffbd86' if error else '#a9c1d2')+';')

    def snapshot(self):
        self.undo_stack.append(copy.deepcopy(self.project));self.undo_stack=self.undo_stack[-80:];self.redo_stack.clear()

    def changed(self,invalidate_maps=True):
        self.cancel_audition()
        self.project.validate();self.revision+=1
        if invalidate_maps:self.candidates=[];self.project.selected_map=None;self.stop_clicks()
        self.dirty=project_data(self.project)!=self.saved_data;self.refresh()
        if invalidate_maps:self.clear_maps()

    def refresh(self):
        self.title_label.setText(self.project.title+('  • unsaved' if self.dirty else ''))
        self.setWindowTitle(f'{self.project.title} — Film Cue {VERSION}'+(' *' if self.dirty else ''))
        self.timeline.project=self.project;self.timeline.update();self.refresh_table();self.position_edit.setMaximum(self.project.frame_count-1);self.cue_frame.setMaximum(self.project.frame_count-1);self.update_position()
        self.editor_panel.setEnabled(self.selected_marker() is not None);self.apply_button.setEnabled(self.selected_marker() is not None)
        self.video.project=self.project;self.video.update();self.cue_panel.setEnabled(self.selected_marker() is not None);self.cue_apply.setEnabled(self.selected_marker() is not None)
        self.render_button.setEnabled(self.media is not None and self.job is None)
        self.delete_button.setEnabled(self.selected_marker() is not None);self.refresh_effects();self.refresh_manual()
        self.cue_preview_button.setEnabled(self.media is not None and self.selected_marker() is not None and self.job is None)
        self.cue_jump_button.setEnabled(self.selected_marker() is not None)
        self.load_mood_controls()
        self.update_position_lock_controls();self.update_ruler_map()
        self.refresh_output_status()
        self.sync_playback_map();self.refresh_workbench()

    def refresh_table(self):
        if not hasattr(self,'marker_table'):return
        scroll=self.marker_table.verticalScrollBar().value()
        self.marker_table.blockSignals(True);self.marker_table.setRowCount(0);query=self.search.text().casefold()
        for m in sorted(self.project.markers,key=lambda m:m.frame):
            if query and query not in (' '.join([m.label,m.notes,m.mood,m.subtext,m.category])).casefold():continue
            r=self.marker_table.rowCount();self.marker_table.insertRow(r)
            for col,text in enumerate([self.project.timecode(m.frame),('◆ ' if m.locked else '')+m.label,m.priority,m.target,' / '.join(x for x in [m.mood,m.subtext] if x)]):
                item=QTableWidgetItem(text);item.setData(Qt.ItemDataRole.UserRole,m.id)
                if col==2:item.setForeground(QColor(COLORS[m.priority]))
                self.marker_table.setItem(r,col,item)
            priority=combo(list(PRIORITIES));priority.setCurrentText(m.priority);priority.setAccessibleName('Priority for '+m.label);priority.setStyleSheet('QComboBox{padding:2px;min-width:74px;}');priority.currentTextChanged.connect(lambda value,mid=m.id:self.set_marker_priority(mid,value));self.marker_table.setCellWidget(r,2,priority)
            remove=button('Delete',lambda checked=False,mid=m.id:self.delete_marker(mid));remove.setAccessibleName('Delete hit '+m.label);remove.setToolTip('Remove this hit. Undo restores it.');remove.setStyleSheet('QPushButton{padding:2px 6px;min-height:20px;}');self.marker_table.setCellWidget(r,5,remove)
            lock=QCheckBox('Locked' if m.position_locked else 'Unlocked');lock.setChecked(m.position_locked);lock.setAccessibleName('Lock position of '+m.label);lock.toggled.connect(lambda value,mid=m.id:self.set_position_lock(mid,value));self.marker_table.setCellWidget(r,6,lock)
            if m.id==self.selected_id:self.marker_table.selectRow(r)
        self.marker_table.verticalScrollBar().setValue(scroll);self.marker_table.blockSignals(False)
        if hasattr(self,'cue_selector'):self.refresh_cue_selector()

    def refresh_cue_selector(self):
        self.cue_selector.blockSignals(True);self.cue_selector.clear();self.cue_selector.addItem('Choose a hit…',None)
        for m in sorted(self.project.markers,key=lambda m:(m.frame,m.id)):self.cue_selector.addItem(self.project.timecode(m.frame)+' · '+m.label,m.id)
        self.cue_selector.setCurrentIndex(max(0,self.cue_selector.findData(self.selected_id)));self.cue_selector.blockSignals(False)
    def cue_selected(self,index):
        mid=self.cue_selector.itemData(index)
        if mid:self.select_id(mid)
    def sync_selection(self):
        self.marker_table.blockSignals(True);self.marker_table.clearSelection()
        for r in range(self.marker_table.rowCount()):
            if self.marker_table.item(r,0).data(Qt.ItemDataRole.UserRole)==self.selected_id:self.marker_table.selectRow(r);break
        self.marker_table.blockSignals(False);self.refresh_cue_selector()
    def set_marker_priority(self,mid,value):
        if not self.flush_editor():self.refresh_table();return
        m=next((m for m in self.project.markers if m.id==mid),None)
        if m and value in PRIORITIES and m.priority!=value:
            self.snapshot();m.priority=value;self.select_id(mid);self.changed();self.load_editor();self.notice('Hit priority updated. Generate maps again to use it.')

    def position_lock_changed(self,locked):
        if not self.loading_editor and self.selected_id:self.set_position_lock(self.selected_id,locked)

    def set_position_lock(self,mid,locked):
        if not self.flush_editor():self.load_editor();return
        marker=next((m for m in self.project.markers if m.id==mid),None)
        if marker and marker.position_locked!=locked:
            self.snapshot();marker.position_locked=bool(locked);self.changed(False);self.load_editor()
            self.notice('Hit position locked.' if locked else 'Hit position unlocked.')

    def update_position_lock_controls(self):
        marker=self.selected_marker();enabled=marker is not None and not marker.position_locked
        self.position_edit.setEnabled(enabled);self.marker_tc.setEnabled(enabled);self.move_here_button.setEnabled(enabled)

    def ruler_changed(self,index):
        if not hasattr(self,'timeline'):return
        if index and self.timeline.candidate is None:
            self.ruler_mode.blockSignals(True);self.ruler_mode.setCurrentIndex(0);self.ruler_mode.blockSignals(False)
            self.notice('Select a valid tempo map to use the musical ruler.');return
        self.timeline.musical_ruler=bool(index);self.timeline.update()

    def update_ruler_map(self):
        self.timeline.candidate=self._audition.candidate if self._audition else selected_candidate(self.project)
        self.ruler_mode.model().item(1).setEnabled(self.timeline.candidate is not None)
        if self.timeline.candidate is None:self.ruler_mode.setCurrentIndex(0)
        self.timeline.update()

    def selected_marker(self):return next((m for m in self.project.markers if m.id==self.selected_id),None)
    def table_selection(self):
        row=self.marker_table.currentRow()
        if row>=0:self.select_id(self.marker_table.item(row,0).data(Qt.ItemDataRole.UserRole))
    def select_id(self,mid):
        if mid==self.selected_id:return
        if not self.flush_editor():self.sync_selection();return
        if self.preview_end is not None:self.seek_frame(self.current_frame)
        self.selected_id=mid;self.load_editor();self.sync_selection()
    def load_editor(self):
        self.loading_editor=True;m=self.selected_marker();self.editor_panel.setEnabled(m is not None);self.apply_button.setEnabled(m is not None)
        if m:
            for field,w in [('mood',self.mood_combo),('subtext',self.subtext_edit),('intention',self.intention_combo),('tension',self.tension_combo)]:
                values=list(dict.fromkeys(NARRATIVE_DEFAULTS[field]+[getattr(item,field) for item in self.project.markers]))
                w.clear();w.addItems(values)
            self.label_edit.setText(m.label);self.position_edit.setValue(m.frame);self.marker_tc.setText(self.project.timecode(m.frame));self.priority_combo.setCurrentText(m.priority);self.target_combo.setCurrentText(m.target);self.category_combo.setCurrentText(m.category);self.lock_check.setChecked(m.locked);self.position_lock_check.setChecked(m.position_locked);self.mood_combo.setCurrentText(m.mood);self.subtext_edit.setCurrentText(m.subtext);self.intention_combo.setCurrentText(m.intention);self.tension_combo.setCurrentText(m.tension);self.notes_edit.setPlainText(m.notes)
            self.streamer_check.setChecked(m.streamer);self.punch_check.setChecked(m.punch);self.lead_seconds.setValue(float(F(m.streamer_lead)));self.streamer_width.setValue(m.streamer_width);self.punch_frames.setValue(m.punch_frames);self.punch_size.setValue(m.punch_size);self.cue_color.setCurrentText(m.cue_color);self.cue_opacity.setValue(m.cue_opacity)
            self.downbeat_check.setChecked(m.locked and m.target=='downbeat')
            early,late=marker_timing_window(self.project,m)
            mode='Scene default' if m.timing_early_frames is None else ('Exact' if early==late==0 else 'Custom')
            self.hit_window_mode.setCurrentText(mode);self.hit_early.setText(str(early));self.hit_late.setText(str(late));self.hit_window_changed()
            self.punch_mode.setCurrentIndex(self.punch_mode.findData(m.punch_mode));self.punch_bars.setValue(m.punch_bars);self.punch_subdivisions.setValue(m.punch_subdivisions);self.punch_pattern.setText(m.punch_pattern);self.update_pulse_controls()
            self.cue_heading.setText(m.label+' · '+self.project.timecode(m.frame))
        else:self.cue_heading.setText('Select a hit to attach a streamer or punch.')
        self.cue_panel.setEnabled(m is not None);self.cue_apply.setEnabled(m is not None)
        self.delete_button.setEnabled(m is not None);self.cue_jump_button.setEnabled(m is not None);self.cue_preview_button.setEnabled(m is not None and self.media is not None and self.job is None)
        self.refresh_cue_selector()
        manifest=cue_manifest(self.project);row=next((r for r in manifest['markers'] if m and r['marker_id']==m.id),None)
        details=(f'Lead: {row["lead_frames"]} frames ({float(F(row["effective_lead_seconds"])):.6f} s). Hit stays at file frame {m.frame}.' if row else 'Both visual cues are off for the selected marker.')
        self.cue_details.setText(details+'\n'+'\n'.join(manifest['warnings']))
        self.loading_editor=False;self.editor_dirty=False;self.load_mood_controls();self.update_position_lock_controls()
    def editor_changed(self,*args):
        if not self.loading_editor:self.cancel_audition()
        if not self.loading_editor:
            self.downbeat_check.blockSignals(True);self.downbeat_check.setChecked(self.lock_check.isChecked() and self.target_combo.currentText()=='downbeat');self.downbeat_check.blockSignals(False)
        if not self.loading_editor:self.editor_dirty=True;self.refresh_output_status();self.notice('Marker edits pending — Apply, Save or Generate will commit them.')
    def downbeat_changed(self,required):
        if self.loading_editor:return
        self.lock_check.setChecked(required)
        if required:self.target_combo.setCurrentText('downbeat')
        self.editor_changed()
    def hit_window_changed(self,*args):
        custom=self.hit_window_mode.currentText()=='Custom';self.hit_early.setEnabled(custom);self.hit_late.setEnabled(custom)
        default=self.project.constraints.tolerance_frames;half_ms=float(F(500)/self.project.rate.fps)
        self.hit_window_hint.setText(f'Scene default: {float(default):g} frames early and late. 1/2 means half a frame (about {half_ms:.2f} ms here). Exact = zero displacement. Require alignment enforces these amounts; picture hits stay fixed.')
        if not self.loading_editor:self.editor_changed()
    def open_hit_default(self):
        self.open_tempo_settings();control=self.bpm_controls['tolerance_frames']
        self.tabs.widget(2).ensureWidgetVisible(control);control.setFocus()
    def position_changed(self,value):
        if not self.loading_editor:self.marker_tc.setText(self.project.timecode(value));self.editor_changed()
    def flush_editor(self):return self.apply_marker() if self.editor_dirty else True
    def apply_marker(self):
        m=self.selected_marker()
        if not m:return True
        try:
            frame=self.project.rate.parse(self.marker_tc.text())-self.project.source_start
            if m.position_locked and frame!=m.frame:raise ValueError("Unlock this hit’s position before moving it.")
            edited=copy.deepcopy(m)
            mode=self.hit_window_mode.currentText()
            if mode=='Scene default':edited.timing_early_frames=edited.timing_late_frames=None
            elif mode=='Exact':edited.timing_early_frames=edited.timing_late_frames=F(0)
            else:
                try:edited.timing_early_frames=F(self.hit_early.text().strip());edited.timing_late_frames=F(self.hit_late.text().strip())
                except (ValueError,ZeroDivisionError):raise ValueError('Early and late allowance must be finite numbers or fractions from 0 to 120 frames.') from None
            for key,value in dict(frame=frame,label=self.label_edit.text().strip() or 'Untitled hit',priority=self.priority_combo.currentText(),target=self.target_combo.currentText(),category=self.category_combo.currentText(),locked=self.lock_check.isChecked(),mood=self.mood_combo.currentText(),subtext=self.subtext_edit.currentText(),intention=self.intention_combo.currentText(),tension=self.tension_combo.currentText(),notes=self.notes_edit.toPlainText()).items():setattr(edited,key,value)
            for key,value in dict(streamer=self.streamer_check.isChecked(),punch=self.punch_check.isChecked(),streamer_lead=str(F(str(self.lead_seconds.value()))),streamer_width=self.streamer_width.value(),punch_frames=self.punch_frames.value(),punch_size=self.punch_size.value(),cue_color=self.cue_color.currentText(),cue_opacity=self.cue_opacity.value(),punch_mode=self.punch_mode.currentData(),punch_bars=self.punch_bars.value(),punch_subdivisions=self.punch_subdivisions.value(),punch_pattern=self.punch_pattern.text().strip()).items():setattr(edited,key,value)
            test=copy.deepcopy(self.project);test.markers[test.markers.index(next(x for x in test.markers if x.id==m.id))]=edited;test.validate()
            if edited!=m:
                musical_change=any(getattr(edited,key)!=getattr(m,key) for key in ('frame','priority','target','locked','timing_early_frames','timing_late_frames'))
                self.snapshot();self.project=test;self.changed(musical_change)
            self.editor_dirty=False;self.load_editor();self.notice('Marker updated.');return True
        except ValueError as e:self.notice(str(e),True);return False

    def add_marker(self):
        if not self.flush_editor():return
        if len(self.project.markers)>=250:self.notice('Preview supports 250 markers per scene.',True);return
        self.snapshot();m=Marker(frame=self.current_frame,label=f'Hit {len(self.project.markers)+1:02}');self.project.markers.append(m);self.selected_id=m.id;self.changed();self.load_editor();self.notice(f'Added hit at {self.project.timecode(m.frame)}.');self.tabs.setCurrentIndex(0)
    def move_marker(self,mid,frame):
        if not self.flush_editor():return
        m=next((m for m in self.project.markers if m.id==mid),None)
        if m and m.position_locked:
            self.notice("Hit position is locked. Unlock it before moving it.");self.timeline.update();return
        if m and m.frame!=frame:
            test=copy.deepcopy(self.project);next(item for item in test.markers if item.id==mid).frame=max(0,min(self.project.frame_count-1,frame))
            try:test.validate()
            except ValueError as e:self.notice(str(e),True);self.timeline.update();return
            self.snapshot();self.project=test;self.changed();self.load_editor()
    def marker_here(self):
        if self.selected_id:self.move_marker(self.selected_id,self.current_frame)
    def duplicate_marker(self):
        if not self.flush_editor():return
        m=self.selected_marker()
        if m and len(self.project.markers)<250:
            self.snapshot();new=copy.deepcopy(m);new.id=Marker().id;new.label+=' copy';new.position_locked=False;self.project.markers.append(new);self.selected_id=new.id;self.changed();self.load_editor()
    def delete_marker(self,mid=None):
        mid=mid if isinstance(mid,str) else self.selected_id
        if not self.flush_editor() or not self.flush_manual():return
        m=next((m for m in self.project.markers if m.id==mid),None)
        if m:
            ordered=sorted(self.project.markers,key=lambda m:m.frame);index=ordered.index(m);self.snapshot();self.project.markers.remove(m)
            removed_effects=sum(e.start_id==mid or e.end_id==mid for e in self.project.tempo_effects);self.project.tempo_effects=[e for e in self.project.tempo_effects if e.start_id!=mid and e.end_id!=mid]
            attached=lambda r:any(p.kind=='hit' and p.marker_id==mid for p in (r.start,r.end))
            removed_rules=sum(attached(r) for r in self.project.manual_overrides);self.project.manual_overrides=[r for r in self.project.manual_overrides if not attached(r)]
            remaining=[item for item in ordered if item.id!=mid];self.selected_id=remaining[min(index,len(remaining)-1)].id if remaining else None
            if self.preview_end is not None:self.seek_frame(self.current_frame)
            self.editor_dirty=False;self.changed();self.load_editor();self.notice(f'Deleted “{m.label}”.'+(f' Removed {removed_effects} attached tempo effect(s).' if removed_effects else '')+(f' Removed {removed_rules} attached override(s).' if removed_rules else '')+' Undo restores them together.')
    def undo(self):
        self.cancel_audition()
        if self.manual_dirty:self.discard_manual_edits();self.notice('Unapplied override edits discarded.');return
        if self.editor_dirty:self.load_editor();self.notice('Unapplied marker edits discarded.');return
        if self.undo_stack:self.redo_stack.append(copy.deepcopy(self.project));self.project=self.undo_stack.pop();self.effects_dirty=False;self._reset_manual();self.changed(False);self.restore_map();self.load_editor();self.load_settings_controls()
    def redo(self):
        self.cancel_audition()
        if not self.flush_editor() or not self.flush_manual():return
        if self.redo_stack:self.undo_stack.append(copy.deepcopy(self.project));self.project=self.redo_stack.pop();self.effects_dirty=False;self._reset_manual();self.changed(False);self.restore_map();self.load_editor();self.load_settings_controls()
    def cue_here(self):
        if not self.flush_editor():return
        test=copy.deepcopy(self.project)
        try:mid=self.sync_cue_start_marker(test,self.current_frame)
        except ValueError as e:self.notice(str(e),True);return
        test.cue_start=self.current_frame
        try:test.validate()
        except ValueError as e:self.notice(str(e),True);return
        self.snapshot();self.project=test;self.selected_id=mid;self.changed();self.load_editor();self.load_settings_controls();self.notice('Cue start and timeline marker updated.')

    def sync_cue_start_marker(self,project,frame):
        marker=next((m for m in project.markers if m.category=='Cue start' and m.frame==project.cue_start),None)
        if marker:
            if marker.position_locked and marker.frame!=frame:raise ValueError('Unlock the Cue start marker before changing the cue start.')
            marker.frame=frame
        else:
            if len(project.markers)>=250:raise ValueError('Remove a hit before adding the Cue start marker (250-hit limit).')
            marker=Marker(frame=frame,label='Cue start',category='Cue start',target='downbeat',priority='critical');project.markers.append(marker)
        return marker.id
    def seek_selected(self):
        if not self.flush_editor():return
        if m:=self.selected_marker():self.seek_frame(m.frame)

    def preview_selected_cue(self):
        if self.job or not self.media or not self.flush_editor() or not self.flush_settings():return
        m=self.selected_marker()
        if not m:return
        if not m.streamer and not m.punch:self.notice('Enable a streamer or punch for this hit before previewing.');return
        try:start=earliest_cue_frame(self.project,m)
        except ValueError as e:self.notice(str(e),True);return
        tail=(self.project.rate.fps/2).__ceil__();end=min(self.project.frame_count-1,m.frame+(m.punch_frames if m.punch else 1)+tail)
        self.seek_frame(start);self.preview_end=end;self.play_from_frame(start);self.notice(f'Previewing “{m.label}” from frame {start} through {end}. No video file is rendered.')

    def update_position(self):
        self.update_picture_status()
        self.timecode_label.setText(self.project.timecode(self.current_frame));self.frame_label.setText(f'FRAME {self.current_frame:,}');self.timeline.set_frame(self.current_frame)
        if self.candidates and self.current_frame>=self.project.cue_start:
            c=self.playback_candidate();beat=c.beat_at(self.project.time(self.current_frame));bar,number,within=c.bar_beat(beat);meter=c.meter_at(beat)
            self.beat_label.setText(f'BAR {bar:03} / BEAT {number} · {meter[0]}/{meter[1]}')
        else:self.beat_label.setText('BAR —  /  BEAT —')
        if self.workbench:self.workbench.canvas.update()
    def seek_frame(self,frame):
        self.cancel_audition()
        self.video.clear_glow_preview();self.stop_scrub();self._click_start_frame=None;self._click_stalled=False
        self.preview_end=None;self.pending_play_frame=None;self.player.pause();self.stop_clicks();self.current_frame=max(0,min(self.project.frame_count-1,int(frame)));self.update_position()
        if self.decoder:self.decoder.request(self.current_frame)
        self.player.setPosition(round(self.project.rate.seconds(self.current_frame)*1000))
    def step_frame(self,delta):self.scrub_to_frame(self.current_frame+delta)
    def decoded(self,index,image):
        if self.player.playbackState()!=QMediaPlayer.PlaybackState.PlayingState and index==self.current_frame:self.video.set_image(image,index);self.displayed_frame=index
    def video_frame(self,frame):
        if not self.media or self.player.playbackState()!=QMediaPlayer.PlaybackState.PlayingState or not frame.isValid():return
        index=self.project.rate.frame(F(max(0,frame.startTime()),1_000_000));index=max(0,min(self.project.frame_count-1,index))
        if self.audition_boundary(index):return
        if self.preview_end is not None and index>=self.preview_end:
            self.finish_preview();return
        image=frame.toImage()
        if not image.isNull():self.video.set_image(image,index);self.current_frame=index;self.displayed_frame=index;self.update_position()
    def toggle_play(self):
        if self._audition:self.seek_frame(self.current_frame);return
        if self.click_dirty and not self.apply_click_settings():return
        self.preview_end=None
        if not self.media:self.notice('Open a video to play the scene.',True);return
        if self.pending_play_frame is not None or self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:
            self.seek_frame(self.current_frame)
        else:
            if self.current_frame>=self.project.frame_count-1:self.seek_frame(0)
            self.play_from_frame(self.current_frame)
    def play_from_frame(self,frame):
        self.video.clear_glow_preview();self.stop_scrub();self.stop_clicks()
        # setSource loads asynchronously. A seek before LoadedMedia can be
        # discarded by Qt, so retain the requested frame until it is seekable.
        if self.player.mediaStatus() in (QMediaPlayer.MediaStatus.LoadingMedia,QMediaPlayer.MediaStatus.NoMedia):
            self.pending_play_frame=frame;return
        self.pending_play_frame=None;self._click_start_frame=frame;self._click_stalled=False;self.player.setPosition(round(self.project.rate.seconds(frame)*1000));self.player.play()
        # A loop seek may leave Qt in PlayingState, so no state-change signal
        # arrives to restart the sample-clock click for the next iteration.
        if self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState and self._click_start_frame is not None:
            self.restart_click_audio(frame);self._click_start_frame=None
    def playback_changed(self,state):
        if state!=QMediaPlayer.PlaybackState.PlayingState and self._audition and self.pending_play_frame is None:
            if self.player.mediaStatus()==QMediaPlayer.MediaStatus.EndOfMedia:self.audition_boundary(self._audition.end)
            else:self.cancel_audition()
        if hasattr(self,'play_button'):self.play_button.setText('Pause' if state==QMediaPlayer.PlaybackState.PlayingState else 'Play')
        if state!=QMediaPlayer.PlaybackState.PlayingState:self.stop_clicks()
        else:self.restart_click_audio(self._click_start_frame);self._click_start_frame=None
    def finish_preview(self):
        if self.preview_end is not None:
            end=self.preview_end;self.seek_frame(end);self.notice('Cue preview complete. Use Preview cue to replay it.')
    def media_status_changed(self,status):
        if status==QMediaPlayer.MediaStatus.StalledMedia:
            self._click_stalled=True;self.stop_clicks()
        elif status==QMediaPlayer.MediaStatus.BufferedMedia and self._click_stalled:
            self._click_stalled=False;self.restart_click_audio()
        # Some backends report EOF without delivering the final video frame.
        # Decode the exact endpoint independently, as for ordinary paused seeks.
        if status==QMediaPlayer.MediaStatus.EndOfMedia:
            if self._audition:self.audition_boundary(self._audition.end)
            else:self.finish_preview()
        elif status in (QMediaPlayer.MediaStatus.LoadedMedia,QMediaPlayer.MediaStatus.BufferedMedia) and self.pending_play_frame is not None:
            QTimer.singleShot(0,self.resume_pending_play)
        elif status==QMediaPlayer.MediaStatus.InvalidMedia:self.cancel_audition();self.pending_play_frame=None;self.preview_end=None
    def resume_pending_play(self):
        # Finish Qt's load-state transition before applying the queued transport.
        if self.pending_play_frame is not None:self.play_from_frame(self.pending_play_frame)
    def eventFilter(self,obj,event):
        if event.type()==QEvent.Type.KeyPress and self.picture_window_active() and QApplication.activeModalWidget() is None and QApplication.activePopupWidget() is None and event.modifiers()==Qt.KeyboardModifier.NoModifier:
            focus=QApplication.focusWidget()
            if isinstance(focus,(QLineEdit,QTextEdit,QComboBox,QSpinBox,QDoubleSpinBox)):return super().eventFilter(obj,event)
            if event.key()==Qt.Key.Key_Delete and (focus in (self.video,self.timeline,self.marker_table) or (focus and self.marker_table.isAncestorOf(focus))):self.delete_marker();return True
            if isinstance(focus,(QAbstractButton,QAbstractSlider,QAbstractItemView)) and event.key()!=Qt.Key.Key_M:return super().eventFilter(obj,event)
            action={Qt.Key.Key_Home:lambda:self.seek_frame(0),Qt.Key.Key_End:lambda:self.seek_frame(self.project.frame_count-1),Qt.Key.Key_Up:lambda:self.navigate_hit(-1),Qt.Key.Key_Down:lambda:self.navigate_hit(1),Qt.Key.Key_K:self.stop_transport,Qt.Key.Key_M:self.add_marker,Qt.Key.Key_Space:self.toggle_play,Qt.Key.Key_Left:lambda:self.step_frame(-1),Qt.Key.Key_Right:lambda:self.step_frame(1)}.get(event.key())
            if action:action();return True
        return super().eventFilter(obj,event)

    def clear_maps(self):
        self.cancel_audition()
        for i,b in enumerate(self.map_buttons):b.setText(['Sync-first','Musical-first','Balanced'][i]);b.setEnabled(False)
        self.map_summary.setText('Generate maps for the current markers and constraints.');self.warning_label.clear();self.error_table.setRowCount(0);self.plot.candidate=None;self.plot.update();self.update_position();self.update_click_detail()
        self.refresh_map_sections();self.refresh_conflicts()
        self.refresh_workbench()
    def generate_maps(self):
        if self.job or not self.flush_editor() or not self.flush_settings():return
        self.player.pause();snapshot=copy.deepcopy(self.project);revision=self.revision;self.tabs.setCurrentIndex(1)
        def apply(candidates):
            if self.revision!=revision:self.notice('Scene changed during calculation. Generate again for the current edits.',True);return
            self.candidates=candidates
            self.update_proposal_buttons()
            self.select_candidate(0)
            self.notice('No valid map found. Review the conflict details and adjust a rule or hit.' if not any(c.valid for c in candidates) else ('All three strategies produce the same map under these settings.' if self.map_equivalence.text() else 'Three maps ready. Compare their shape and hit errors before export.'))
        self.start_job('Generating tempo maps',lambda cancel,progress:solve(snapshot,cancel),apply)
    def select_candidate(self,index,persist=True):
        self.cancel_audition()
        if persist and (not self.flush_editor() or not self.flush_manual()):return
        if not self.candidates:return
        self.stop_clicks();self.candidate_index=index;c=self.candidates[index];self.map_buttons[index].setChecked(True);self.map_summary.setText(c.explanation);self.plot.candidate=c;self.plot.project=self.project;self.plot.update();self.error_table.setRowCount(len(c.errors))
        for r,e in enumerate(c.errors):
            marker=next((m for m in self.project.markers if m.id==e.marker_id),None)
            landmark=''
            if marker:
                beat=c.beat_at(self.project.time(marker.frame));bar,_,offset=c.bar_beat(beat);number=1+offset/F(4,c.meter_at(beat)[1])
                landmark=f'\n{self.project.timecode(marker.frame)} · bar {bar}, beat {float(number):.3f}'
            for col,text in enumerate([('◆ ' if e.locked else '')+e.label+landmark,f'{float(e.seconds*self.project.rate.fps):+.3f}',f'{float(e.seconds*1000):+.2f}']):
                item=QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole,e.marker_id)
                if marker and e.locked and not hit_within_window(self.project,marker,e.seconds):item.setForeground(QColor('#ffb56b'))
                self.error_table.setItem(r,col,item)
        if persist:
            set_selected_map(self.project,c if c.valid else None);self.dirty=project_data(self.project)!=self.saved_data;self.refresh()
        self.load_editor()
        self.warning_label.setText('\n'.join(c.warnings+tempo_jump_warnings(c,self.project)) or 'All required hits meet their frame allowances; automatic tempo changes respect the jump limit.');self.update_position();self.update_click_detail()
        self.refresh_map_sections(c);self.refresh_conflicts(c);self.update_proposal_buttons();self.update_ruler_map();self.restart_click_audio()
        self.sync_playback_map();self.refresh_workbench()

    def restore_map(self):
        self.candidates=[];self.clear_maps();c=selected_candidate(self.project)
        if c is not None:
            self.candidates=[c];self.map_buttons[0].setText(c.name+' · saved map');self.map_buttons[0].setEnabled(True);self.select_candidate(0,persist=False)

    def load_settings_controls(self):
        self.loading_settings=True
        p=self.project;self.project_title.setText(p.title);self.source_tc.setText(p.timecode(0));self.cue_frame.setValue(p.cue_start);self.drop_check.setChecked(p.rate.drop);self.drop_check.setEnabled(p.rate.fps in (F(30000,1001),F(60000,1001)))
        for name,w in self.bpm_controls.items():
            value=getattr(p.constraints,name)
            if value is not None:w.setValue(float(value))
        self.load_preferences()
        self.meters_edit.setText(', '.join(f'{n}/{d}' for n,d in p.constraints.meters))
        self.media_label.setText(f'{p.rate.numerator}/{p.rate.denominator} fps · {p.frame_count:,} frames\n{p.media_path or "No video linked"}'+(f'\n{self.media.width} × {self.media.height}\n{self.media.audio}' if self.media else '\nVideo not loaded. Use Relink if the file has moved.'))
        self.loading_settings=False;self.settings_dirty=False;self.load_click_controls()
    def settings_changed(self,*args):
        if not self.loading_settings:
            self.cancel_audition()
            self.settings_dirty=True;self.refresh_output_status();self.notice('Scene settings pending — Apply, Save or Generate will commit them.')
    def flush_settings(self):
        if not self.flush_effects():return False
        if not self.flush_manual():return False
        if self.click_dirty and not self.apply_click_settings():return False
        return self.apply_settings() if self.settings_dirty else True
    def apply_settings(self):
        # Resolve pending source-timecode endpoints against the current origin
        # before applying a new origin or cue start.
        if not self.flush_editor() or not self.flush_manual():return False
        if self.click_dirty and not self.apply_click_settings():return False
        try:
            p=copy.deepcopy(self.project);p.title=self.project_title.text().strip() or 'Untitled cue';p.rate=Rate(p.rate.numerator,p.rate.denominator,self.drop_check.isChecked());tc=self.source_tc.text()
            # Preserve the entered numeric labels while selecting the separator explicitly.
            tc=tc[:-3]+(';' if p.rate.drop else ':')+tc[-2:] if len(tc)>=3 else tc
            p.source_start=p.rate.parse(tc)
            if self.cue_frame.value()!=p.cue_start and any(m.category=='Cue start' and m.frame==p.cue_start for m in p.markers):self.sync_cue_start_marker(p,self.cue_frame.value())
            p.cue_start=self.cue_frame.value()
            p.constraints=Constraints(**self.preference_values(),meters=parse_meters(self.meters_edit.text()));p.validate()
            if p!=self.project:
                musical_change=musical_signature(p)!=musical_signature(self.project)
                self.snapshot();self.project=p;self.changed(musical_change);self.load_editor()
            self.load_settings_controls();self.notice('Scene settings applied. Generate maps to use these constraints.');return True
        except ValueError as e:self.notice(str(e),True);return False

    def start_job(self,label,func,callback):
        if self.job:return False
        if self.preview_end is not None:self.seek_frame(self.current_frame)
        self._job_result=None;self._job_error=None;self._job_cancelled=False;self._job_callback=callback;self.job=Job(func);self.progress.show();self.cancel_button.show();self.notice(label+'…')
        for b in (self.open_video_button,self.open_button,self.demo_button,self.generate_button,self.export_button,self.render_button,self.cue_preview_button):b.setEnabled(False)
        self.job.done.connect(self.job_done);self.job.failed.connect(self.job_failed);self.job.cancelled.connect(self.job_cancelled);self.job.progress.connect(lambda n:self.notice(f'{label}… {n:,} frames checked'));self.job.finished.connect(self.finish_job);self.job.start();return True
    def job_done(self,value):self._job_result=value
    def job_failed(self,error):self._job_error=error
    def job_cancelled(self):self._job_cancelled=True
    def finish_job(self):
        job=self.job;self.job=None;job.deleteLater();self.progress.hide();self.cancel_button.hide()
        for b in (self.open_video_button,self.open_button,self.demo_button,self.generate_button):b.setEnabled(True)
        if self._job_error:self.notice(self._job_error,True)
        elif self._job_cancelled:self.notice('Cancelled. Your current project is unchanged.')
        elif self._job_result is not None:
            try:self._job_callback(self._job_result)
            except Exception as e:self.notice(str(e),True)
        self.refresh_output_status()
        self.render_button.setEnabled(self.media is not None)
        self.cue_preview_button.setEnabled(self.media is not None and self.selected_marker() is not None)
        if self._close_after_job:self._close_after_job=False;self.close()
    def cancel_job(self):
        if self.job:self.job.stop_event.set();self.notice('Cancelling safely…')

    def maybe_discard(self):
        if not self.dirty and not self.editor_dirty and not self.settings_dirty and not self.click_dirty and not self.effects_dirty and not self.manual_dirty:return True
        answer=QMessageBox.question(self,'Unsaved spotting','Save your current project before continuing?',QMessageBox.StandardButton.Save|QMessageBox.StandardButton.Discard|QMessageBox.StandardButton.Cancel,QMessageBox.StandardButton.Save)
        if answer==QMessageBox.StandardButton.Cancel:return False
        if answer==QMessageBox.StandardButton.Save:return self.save()
        return True
    def open_project(self):
        if self.job or not self.maybe_discard():return
        path,_=QFileDialog.getOpenFileName(self,'Open Film Cue project',str(ROOT/'demo'),'Film Cue project (*.filmcue)')
        if path:self.load_from(path)
    def open_demo(self):
        if not self.job and self.maybe_discard():self.load_from(ROOT/'demo'/'The Arrival.filmcue')
    def reset_project(self,p,path=None):
        self.stop_media();self.preview_end=None;self.project=p;self.effects_dirty=False;self.new_effect();self._reset_manual();self.project_path=Path(path) if path else None;self.saved_data=project_data(p);self.dirty=False;self.editor_dirty=False;self.click_dirty=False;self.undo_stack.clear();self.redo_stack.clear();self.selected_id=None;self.current_frame=0;self.displayed_frame=-1;self.candidates=[];self.revision+=1;self.video.image=None;self.video.update();self.refresh();self.load_editor();self.load_settings_controls();self.restore_map()
    def load_from(self,path):
        try:p=load_project(path)
        except (ValueError,OSError) as e:self.notice(str(e),True);return False
        self.reset_project(p,path)
        if p.media_path and Path(p.media_path).is_file():self.index_video(p.media_path,True)
        else:self.notice('Project reopened. Video is missing; use Relink project video. Markers and notes are retained.',True)
        return True
    def open_video(self):
        if self.job or not self.maybe_discard():return
        path,_=QFileDialog.getOpenFileName(self,'Open local video','','Local scenes (*.mp4 *.mov *.m4v)')
        if path:self.index_video(path,False)
    def relink(self):
        if self.job:return
        path,_=QFileDialog.getOpenFileName(self,'Relink the same source video','','Local scenes (*.mp4 *.mov *.m4v)')
        if path:self.index_video(path,True)
    def index_video(self,path,preserve):
        revision=self.revision
        def apply(info):
            if revision!=self.revision:self.notice('Project changed during import. Video result was discarded; retry when ready.',True);return
            if preserve:
                if info.rate.fps!=self.project.rate.fps or len(info.pts)!=self.project.frame_count:raise ValueError('Relink refused: frame rate or frame count differs. Open as a new scene instead.')
                if self.project.media_fingerprint and info.fingerprint!=self.project.media_fingerprint:raise ValueError('Relink refused: source bytes differ from the saved video. Original markers have been retained.')
                self.project.media_path=info.path;self.project.media_fingerprint=info.fingerprint;self.dirty=project_data(self.project)!=self.saved_data
            else:
                p=Project(title=Path(info.path).stem,rate=info.rate,frame_count=len(info.pts),media_path=info.path,media_fingerprint=info.fingerprint)
                if info.timecode:
                    try:
                        p.rate=Rate(info.rate.numerator,info.rate.denominator,';' in info.timecode);p.source_start=p.rate.parse(info.timecode)
                    except ValueError:pass
                self.reset_project(p);self.dirty=True
            self.set_media(info);self.load_settings_controls();self.refresh();self.notice(f'Video indexed: {len(info.pts):,} exact frames. M adds a hit; arrows step; Space plays.')
        self.start_job('Indexing local video',lambda cancel,progress:inspect_media(path,cancel,progress),apply)
    def set_media(self,info):
        self.stop_media();self.media=info;self.decoder=Decoder(info);self.decoder.ready.connect(self.decoded);self.decoder.failed.connect(lambda e:self.notice(e,True));self.decoder.start();self.player.setSource(QUrl.fromLocalFile(info.path));self.load_scrub_media(info);self.seek_frame(0)
    def stop_media(self):
        self.cancel_audition()
        self.close_scrub_media()
        self.pending_play_frame=None;self.preview_end=None;self.stop_clicks()
        self.player.stop();self.player.setSource(QUrl());self.media=None
        if self.decoder:self.decoder.stop();self.decoder.wait();self.decoder.deleteLater();self.decoder=None
    def save_to(self,path):
        if not self.flush_editor() or not self.flush_settings():return False
        try:save_project(self.project,path);self.project_path=Path(path);self.saved_data=project_data(self.project);self.dirty=False;self.refresh();self.notice('Project saved: '+str(path));return True
        except (ValueError,OSError) as e:self.notice('Save failed; previous project retained. '+str(e),True);return False
    def save(self):
        path=self.project_path
        # Packaged demo is a starting point; Save never silently overwrites it.
        if path is None or ROOT/'demo' in path.resolve().parents:
            chosen,_=QFileDialog.getSaveFileName(self,'Save Film Cue project',str(Path.home()/'Documents'/(self.project.title.replace('/','-')+'.filmcue')),'Film Cue project (*.filmcue)')
            if not chosen:return False
            path=chosen if chosen.lower().endswith('.filmcue') else chosen+'.filmcue'
        return self.save_to(path)
    def export(self):
        self.export_midi('standard')

    def export_cubase(self):
        self.export_midi('cubase')

    def prepare_map_export(self):
        if self.job:return False
        if not self.flush_editor() or not self.flush_settings():
            QMessageBox.information(self,'Export unavailable',self.status.text());return False
        if reason:=self.output_block_reason():
            self.refresh_output_status();self.review_tempo_maps()
            self.notice('Export unavailable: '+reason,True)
            QMessageBox.information(self,'Export unavailable',reason+'\n\nReview the hits, tempo effects or manual overrides, then generate maps again. Your requirements have not been relaxed.');return False
        return True

    def export_midi(self,target):
        if not self.prepare_map_export():return
        parent=QFileDialog.getExistingDirectory(self,'Choose a parent folder for a NEW '+DAWS[target]+' package')
        if not parent:return
        prefix='FilmCue-'+('' if target=='standard' else target.capitalize()+'-')
        folder=Path(parent)/(prefix+datetime.now().strftime('%Y%m%d-%H%M%S-%f'));p=copy.deepcopy(self.project);c=copy.deepcopy(self.candidates[self.candidate_index])
        def completed(report):
            note=' Set the marker track to Linear in Cubase.' if target=='cubase' else ''
            self.notice(f'{DAWS[target]} package verified: {folder} · maximum marker drift {report["max_marker_drift_ms"]:.4f} ms. Read DAW_TRANSFER.html for placement and time locking.'+note)
        self.start_job('Writing and verifying '+DAWS[target]+' package',lambda cancel,progress:export_bundle(p,c,folder,cancel,target=target),completed)
    def render_video(self):
        if self.job or not self.media or not self.flush_editor() or not self.flush_settings():return
        try:validate_visual_timing(self.project)
        except ValueError as e:self.notice(str(e),True);return
        parent=QFileDialog.getExistingDirectory(self,'Choose a parent folder for a NEW cue-video package')
        if not parent:return
        folder=Path(parent)/('FilmCue-video-'+datetime.now().strftime('%Y%m%d-%H%M%S'));snapshot=copy.deepcopy(self.project);self.player.pause()
        self.start_job('Rendering and verifying cue video',lambda cancel,progress:render_cue_video(snapshot,folder,cancel,progress),lambda report:self.notice(f'Cue video verified: {folder / "cue_video.mov"} · {report["video_frames"]:,} frames · original audio verified.'))
    def closeEvent(self,event):
        self.cancel_audition()
        if self.job:self._close_after_job=True;self.cancel_job();event.ignore();return
        if not self.maybe_discard():event.ignore();return
        self.dock_picture();self.stop_media();QApplication.instance().removeEventFilter(self);event.accept()

def main():
    app=QApplication(sys.argv);app.setApplicationName('Film Cue');app.setOrganizationName('Film Cue local preview');app.setStyle('Fusion');w=MainWindow();w.show()
    if '--demo' in sys.argv:QTimer.singleShot(150,w.open_demo)
    elif len(sys.argv)>1 and Path(sys.argv[1]).suffix=='.filmcue':QTimer.singleShot(150,lambda:w.load_from(sys.argv[1]))
    return app.exec()

if __name__=='__main__':sys.exit(main())
