"""One live picture surface that can move between workspace and displays."""
from PySide6.QtCore import Qt,QSignalBlocker,QTimer
from PySide6.QtGui import QShortcut,QKeySequence,QAction
from PySide6.QtWidgets import QApplication,QMainWindow,QWidget,QVBoxLayout,QHBoxLayout,QPushButton,QLabel,QSplitter,QSizePolicy,QScrollArea,QFrame
from .controls import VisibleComboBox
from .widgets import VideoView

class PictureWindow(QMainWindow):
    def __init__(self,owner):
        super().__init__(owner,Qt.WindowType.Window)
        self.owner=owner;self.placed=False
        # Associate the same actions with both top-level windows. Qt retains
        # native dialog/focus rules and never triggers duplicate Save callbacks.
        for action in owner.findChildren(QAction):
            if not action.shortcut().isEmpty() and action.shortcutContext()==Qt.ShortcutContext.WindowShortcut:self.addAction(action)
        self.setWindowTitle('Film Cue — Picture');self.resize(1100,750);self.setMinimumSize(500,350)
        central=QWidget();self.setCentralWidget(central);self.box=QVBoxLayout(central);self.box.setContentsMargins(6,6,6,6)
        bar=QHBoxLayout();self.box.addLayout(bar)
        dock=QPushButton('Return to workspace');dock.clicked.connect(owner.dock_picture);bar.addWidget(dock)
        self.play=QPushButton('Play / Pause');self.play.clicked.connect(owner.toggle_play);bar.addWidget(self.play)
        full=QPushButton('Full screen · F11');full.clicked.connect(self.toggle_fullscreen);bar.addWidget(full)
        self.colors=QPushButton('Colors');self.colors.setCheckable(True);self.colors.setToolTip('Show or hide all narrative color layers');self.colors.toggled.connect(owner.toggle_picture_colors);bar.addWidget(self.colors)
        display_bar=QHBoxLayout();self.box.addLayout(display_bar);display_bar.addWidget(QLabel('Display'));self.displays=VisibleComboBox();display_bar.addWidget(self.displays,1)
        self.displays.activated.connect(self.move_to_display)
        self.timecode=QLabel();self.timecode.setTextFormat(Qt.TextFormat.PlainText);self.timecode.setWordWrap(True);self.timecode.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred);self.timecode.setStyleSheet('font:10pt Consolas;color:#b8e9de;');self.box.addWidget(self.timecode)
        self.full_shortcut=QShortcut(QKeySequence('F11'),self);self.full_shortcut.activated.connect(self.toggle_fullscreen)
        self.escape_shortcut=QShortcut(QKeySequence('Escape'),self);self.escape_shortcut.activated.connect(self.leave_fullscreen)
        QApplication.instance().screenAdded.connect(self.refresh_displays);QApplication.instance().screenRemoved.connect(self.refresh_displays)
        self.refresh_displays()

    def refresh_displays(self,*args):
        current=self.screen();self.displays.blockSignals(True);self.displays.clear()
        for i,screen in enumerate(QApplication.screens()):
            size=screen.geometry().size();self.displays.addItem(f'{i+1}: {screen.name()} · {size.width()}×{size.height()}',screen)
            if screen==current:self.displays.setCurrentIndex(i)
        self.displays.blockSignals(False)

    def move_to_display(self,index):
        screen=self.displays.itemData(index)
        if screen not in QApplication.screens():self.refresh_displays();return
        was_full=self.isFullScreen()
        if was_full:self.showNormal()
        self.show();self.windowHandle().setScreen(screen)
        area=screen.availableGeometry();width=min(1100,max(500,area.width()-60));height=min(750,max(350,area.height()-60))
        self.setGeometry(area.x()+(area.width()-width)//2,area.y()+(area.height()-height)//2,width,height)
        if was_full:self.showFullScreen()
        self.refresh_displays()

    def toggle_fullscreen(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()
        self.owner.video.setFocus()

    def leave_fullscreen(self):
        if self.isFullScreen():self.showNormal()

    def keyPressEvent(self,event):
        if event.key()==Qt.Key.Key_Escape:self.leave_fullscreen();event.accept()
        elif event.key()==Qt.Key.Key_F11:self.toggle_fullscreen();event.accept()
        else:super().keyPressEvent(event)

    def closeEvent(self,event):
        event.ignore();self.owner.dock_picture()

class PictureUi:
    def build_picture(self,outer):
        self.picture_window=None;self.picture_expanded=False
        self.picture_splitter=QSplitter(Qt.Orientation.Vertical);self.picture_splitter.setHandleWidth(9);outer.addWidget(self.picture_splitter,1)
        host=QWidget();self.picture_layout=QVBoxLayout(host);self.picture_layout.setContentsMargins(0,0,0,0);self.picture_layout.setSpacing(4)
        toolbar=QHBoxLayout();self.picture_layout.addLayout(toolbar)
        self.expand_picture_button=QPushButton('Expand picture');self.expand_picture_button.clicked.connect(self.toggle_picture_expanded);toolbar.addWidget(self.expand_picture_button)
        self.popout_picture_button=QPushButton('Pop out picture');self.popout_picture_button.clicked.connect(self.toggle_picture_popout);toolbar.addWidget(self.popout_picture_button)
        full=QPushButton('Full screen');full.clicked.connect(self.picture_fullscreen);toolbar.addWidget(full);toolbar.addStretch()
        self.picture_colors_button=QPushButton('Colors');self.picture_colors_button.setCheckable(True);self.picture_colors_button.setToolTip('Show or hide all narrative color layers');self.picture_colors_button.toggled.connect(self.toggle_picture_colors);toolbar.addWidget(self.picture_colors_button)
        self.video=VideoView();self.video.setMinimumHeight(210);self.video.doubleClicked.connect(self.picture_fullscreen);self.picture_layout.addWidget(self.video,1)
        self.picture_placeholder=QLabel('Picture is open in its own window.\nUse Return to workspace to dock it here.');self.picture_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter);self.picture_placeholder.setMinimumHeight(90);self.picture_placeholder.hide();self.picture_layout.addWidget(self.picture_placeholder,1)
        self.picture_splitter.addWidget(host)
        self.picture_controls=QWidget();controls=QVBoxLayout(self.picture_controls);controls.setContentsMargins(0,0,0,0);controls.setSpacing(7)
        self.picture_controls_scroll=QScrollArea();self.picture_controls_scroll.setWidgetResizable(True);self.picture_controls_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.picture_controls_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.picture_controls_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.picture_controls_scroll.setWidget(self.picture_controls);self.picture_splitter.addWidget(self.picture_controls_scroll)
        self.picture_splitter.setCollapsible(0,False);self.picture_splitter.setCollapsible(1,False)
        self.picture_splitter.setStretchFactor(0,1);self.picture_splitter.setStretchFactor(1,1)
        # Preserve the normal initial picture/controls balance, but let short
        # windows scroll the controls instead of painting widgets over each other.
        def fit_initial_controls():
            available=self.picture_splitter.height()-self.picture_splitter.handleWidth()
            needed=self.picture_controls.minimumSizeHint().height()
            self.picture_controls_scroll.setMinimumWidth(self.picture_controls.minimumSizeHint().width()+self.picture_controls_scroll.verticalScrollBar().sizeHint().width())
            picture_min=host.minimumSizeHint().height()
            self.picture_splitter.setSizes([max(picture_min,available-needed),min(needed,max(90,available-picture_min))])
        QTimer.singleShot(0,fit_initial_controls)
        return controls

    def toggle_picture_expanded(self):
        self.picture_expanded=not self.picture_expanded
        self.picture_controls.setVisible(not self.picture_expanded);self.editor_side.setVisible(not self.picture_expanded)
        self.picture_controls_scroll.setVisible(not self.picture_expanded)
        self.expand_picture_button.setText('Restore controls' if self.picture_expanded else 'Expand picture')
        self.video.setFocus()

    def toggle_picture_popout(self):
        if self.picture_window and self.picture_window.isVisible():self.dock_picture()
        else:self.pop_out_picture()

    def pop_out_picture(self):
        if self.picture_expanded:self.toggle_picture_expanded()
        if self.picture_window is None:self.picture_window=PictureWindow(self)
        window=self.picture_window
        if self.video.window()!=window:
            self.picture_layout.removeWidget(self.video);window.box.insertWidget(2,self.video,1)
        self.picture_placeholder.show();self.video.show();window.show();window.raise_();window.activateWindow()
        self.popout_picture_button.setText('Return picture');self.expand_picture_button.setEnabled(False)
        if not window.placed:
            screens=QApplication.screens();index=next((i for i,s in enumerate(screens) if s!=self.screen()),0)
            window.move_to_display(index);window.placed=True
        window.refresh_displays();self.update_picture_status();self.sync_picture_colors();self.video.setFocus()

    def dock_picture(self):
        if not self.picture_window:return
        self.picture_window.leave_fullscreen();self.picture_window.box.removeWidget(self.video);self.picture_layout.addWidget(self.video,1)
        self.picture_window.hide();self.picture_placeholder.hide();self.video.show();self.expand_picture_button.setEnabled(True);self.popout_picture_button.setText('Pop out picture');self.video.setFocus()

    def picture_fullscreen(self):
        self.pop_out_picture();self.picture_window.toggle_fullscreen()

    def update_picture_status(self):
        if self.picture_window:self.picture_window.timecode.setText(self.project.timecode(self.current_frame)+f'  ·  Frame {self.current_frame:,}  ·  Space: Play/Pause  ·  ←/→: Frame')

    def picture_window_active(self):
        return self.isActiveWindow() or bool(self.picture_window and self.picture_window.isActiveWindow())

    def toggle_picture_colors(self,checked):
        self.mood_glow_check.setChecked(checked);self.sync_picture_colors()

    def sync_picture_colors(self):
        buttons=[self.picture_colors_button]
        if self.picture_window:buttons.append(self.picture_window.colors)
        for button in buttons:
            with QSignalBlocker(button):button.setChecked(self.project.mood_glow)
