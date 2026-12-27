"""Picture navigation and cancellable audio audition controls."""
from PySide6.QtCore import Qt,QTimer,QBuffer,QByteArray,QIODevice
from PySide6.QtMultimedia import QAudioFormat,QAudioSink,QMediaPlayer
from PySide6.QtWidgets import QHBoxLayout,QLabel,QPushButton,QLineEdit,QSlider
from .controls import VisibleCheckBox
from .scrub import ScrubDecoder,SAMPLE_RATE

class TransportUi:
    def build_transport(self,box):
        self.scrub_decoder=None;self.scrub_token=0;self.scrub_frame_pending=0;self.scrub_buffer=None
        self.scrub_timer=QTimer(self);self.scrub_timer.setSingleShot(True);self.scrub_timer.timeout.connect(self.dispatch_scrub)
        fmt=QAudioFormat();fmt.setSampleRate(SAMPLE_RATE);fmt.setChannelCount(2);fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self.scrub_sink=QAudioSink(fmt,self)
        row=QHBoxLayout();row.setSpacing(5)
        def add(text,action,tip):
            b=QPushButton(text);b.clicked.connect(action);b.setToolTip(tip);b.setAccessibleName(tip);row.addWidget(b);return b
        add('Start',lambda:self.seek_frame(0),'Go to scene start (Home)')
        add('‹ Hit',lambda:self.navigate_hit(-1),'Previous hit (Up)')
        self.back_button=add('− Frame',lambda:self.step_frame(-1),'Previous frame (Left)')
        self.play_button=add('Play',self.toggle_play,'Play / pause (Space)');self.play_button.setObjectName('primary')
        self.stop_button=add('■ Stop',self.stop_transport,'Stop at current frame (K)')
        self.forward_button=add('+ Frame',lambda:self.step_frame(1),'Next frame (Right)')
        add('Hit ›',lambda:self.navigate_hit(1),'Next hit (Down)')
        add('End',lambda:self.seek_frame(self.project.frame_count-1),'Go to scene end (End)')
        box.addLayout(row)
        row=QHBoxLayout();self.timecode_label=QLabel('00:00:00:00');self.timecode_label.setStyleSheet('font:18pt Consolas;color:#f1f7fb;')
        self.frame_label=QLabel('Frame 0');self.frame_label.setObjectName('subtitle')
        row.addWidget(self.timecode_label);row.addWidget(self.frame_label);row.addStretch()
        cue=QPushButton('Cue start');cue.clicked.connect(lambda:self.seek_frame(self.project.cue_start));row.addWidget(cue)
        self.jump_timecode=QLineEdit();self.jump_timecode.setPlaceholderText('HH:MM:SS:FF');self.jump_timecode.setMaximumWidth(140);self.jump_timecode.setAccessibleName('Jump to source timecode');self.jump_timecode.returnPressed.connect(self.jump_to_timecode)
        row.addWidget(self.jump_timecode);go=QPushButton('Go');go.clicked.connect(self.jump_to_timecode);row.addWidget(go);box.addLayout(row)
        self.scrub_audio=VisibleCheckBox('Scrub audio');self.scrub_audio.setChecked(True);self.scrub_audio.setToolTip('Audition 120 ms of source audio at each scrubbed or stepped frame.');self.scrub_audio.toggled.connect(lambda enabled:None if enabled else self.stop_scrub())
        self.scene_volume=QSlider(Qt.Orientation.Horizontal);self.scene_volume.setRange(0,100);self.scene_volume.setValue(35);self.scene_volume.setMaximumWidth(90);self.scene_volume.setAccessibleName('Scene audio volume');self.scene_volume.setToolTip('Scene audio volume');self.scene_volume.valueChanged.connect(self.set_scene_volume)

    def navigate_hit(self,direction):
        frames=sorted({m.frame for m in self.project.markers})
        matches=[f for f in frames if (f-self.current_frame)*direction>0]
        if matches:self.seek_frame(min(matches) if direction>0 else max(matches))

    def jump_to_timecode(self):
        try:
            frame=self.project.rate.parse(self.jump_timecode.text())-self.project.source_start
            if not 0<=frame<self.project.frame_count:raise ValueError('Timecode is outside this scene.')
            self.seek_frame(frame)
        except ValueError as exc:self.notice(str(exc),True)

    def stop_transport(self):self.seek_frame(self.current_frame)

    def set_scene_volume(self,value):
        self.audio.setVolume(value/100);self.scrub_sink.setVolume(value/100)

    def stop_scrub(self):
        if not hasattr(self,'scrub_timer'):return
        self.scrub_token+=1;self.scrub_timer.stop();self.scrub_sink.reset()
        if self.scrub_buffer:self.scrub_buffer.close();self.scrub_buffer.deleteLater();self.scrub_buffer=None

    def scrub_to_frame(self,frame):
        # seek_frame cancels all previous requests before the new token is queued.
        delay=max(1,self.scrub_timer.remainingTime()) if self.scrub_timer.isActive() else 20
        self.seek_frame(frame)
        if self.scrub_decoder and self.scrub_audio.isChecked() and not self.audio.isMuted():
            self.scrub_frame_pending=self.current_frame;self.scrub_timer.start(delay)

    def dispatch_scrub(self):
        if self.scrub_decoder:self.scrub_decoder.request(self.scrub_token,self.scrub_frame_pending)

    def receive_scrub(self,token,data):
        if token!=self.scrub_token or not data or not self.scrub_audio.isChecked() or self.audio.isMuted() or self.pending_play_frame is not None or self.player.playbackState()==QMediaPlayer.PlaybackState.PlayingState:return
        self.scrub_sink.reset()
        if self.scrub_buffer:self.scrub_buffer.close();self.scrub_buffer.deleteLater()
        self.scrub_buffer=QBuffer(self);self.scrub_buffer.setData(QByteArray(data));self.scrub_buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self.scrub_sink.setVolume(self.audio.volume());self.scrub_sink.start(self.scrub_buffer)

    def load_scrub_media(self,info):
        self.scrub_decoder=ScrubDecoder(info);self.scrub_decoder.ready.connect(self.receive_scrub)
        self.scrub_decoder.failed.connect(lambda text:self.notice('Scrub audio unavailable: '+text,True));self.scrub_decoder.start()

    def close_scrub_media(self):
        self.stop_scrub()
        if self.scrub_decoder:self.scrub_decoder.stop();self.scrub_decoder.wait();self.scrub_decoder.deleteLater();self.scrub_decoder=None

    def open_tempo_settings(self):
        self.tabs.setCurrentIndex(2);self.tabs.widget(2).verticalScrollBar().setValue(0)
