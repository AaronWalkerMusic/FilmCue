"""Original synthetic fixtures, no downloaded footage. Run from project root."""
from pathlib import Path
from fractions import Fraction as F
import os,sys,math,wave,struct,subprocess
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import av
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage,QPainter,QColor,QFont,QFontDatabase
from PySide6.QtCore import QRect
from filmcue.model import Project,Marker
from filmcue.storage import save_project
from filmcue.timing import Rate

root=Path(__file__).resolve().parents[1];out=root/(sys.argv[2] if len(sys.argv)>2 and sys.argv[1]=='--output' else 'demo');out.mkdir(exist_ok=True)
app=QApplication.instance() or QApplication([])
# Qt's offscreen platform does not discover Windows fonts automatically.
# Load installed fonts for rendering only; no font files are redistributed.
for name in ('segoeui.ttf','segoeuib.ttf','consola.ttf'):
    if QFontDatabase.addApplicationFont(str(Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'/name))<0:
        raise RuntimeError('Required installed Windows font unavailable: '+name)

def make(name,rate,count,variable=False):
    path=out/name
    if path.exists():return
    with av.open(str(path),'w') as container:
        stream=container.add_stream('libx264',rate=rate)
        stream.width=640;stream.height=360;stream.pix_fmt='yuv420p';stream.thread_count=1
        stream.options={'crf':'24','preset':'fast','g':'24'}
        for n in range(count):
            image=QImage(640,360,QImage.Format.Format_RGB888);image.fill(QColor('#122230'))
            painter=QPainter(image);painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            # An abstract arrival: a lit corridor, moving figure, door and reveal.
            painter.setPen(QColor('#284757'))
            for i in range(9):painter.drawLine(320,160,i*80,360)
            painter.fillRect(420,70,110,200,QColor('#c49f58' if n>=389 else '#294858'))
            x=int(45+350*min(1,n/793));painter.setBrush(QColor('#6be0cd'));painter.setPen(QColor('#6be0cd'));painter.drawEllipse(x,155,26,26);painter.drawRoundedRect(x-4,182,34,66,5,5)
            painter.setPen(QColor('#e9f2f6'));painter.setFont(QFont('Segoe UI',20,QFont.Weight.DemiBold));painter.drawText(28,43,'THE ARRIVAL')
            painter.setFont(QFont('Consolas',14));painter.drawText(28,315,f'FRAME {n:05d}  |  {float(rate):.5f} fps')
            painter.setFont(QFont('Segoe UI',10));painter.drawText(28,340,'Original synthetic scene · Film Cue preview fixture')
            painter.end()
            frame=av.VideoFrame(640,360,'rgb24');frame.planes[0].update(bytes(image.constBits()));frame.pts=n+(n//12 if variable else 0);frame.time_base=1/rate
            for packet in stream.encode(frame):container.mux(packet)
        for packet in stream.encode():container.mux(packet)

make('arrival_24_silent.mp4',F(24),1440)
if not (out/'arrival_24.mp4').exists():
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-i',str(out/'arrival_24_silent.mp4'),'-f','lavfi','-i','sine=frequency=220:sample_rate=48000:duration=60','-filter:a','volume=0.03','-c:v','copy','-c:a','aac','-shortest',str(out/'arrival_24.mp4')],check=True)
make('fractional_2997.mov',F(30000,1001),90)
make('fractional_23976.mp4',F(24000,1001),72)
make('variable_rate.mp4',F(24),48,True)
if not (out/'offset_2997.mov').exists():
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-i',str(out/'fractional_2997.mov'),'-c','copy','-output_ts_offset','5','-timecode','01:00:00;00',str(out/'offset_2997.mov')],check=True)
with wave.open(str(out/'click.wav'),'wb') as w:
    w.setparams((1,2,48000,0,'NONE','not compressed'))
    w.writeframes(b''.join(struct.pack('<h',int(6000*math.sin(i*2*math.pi*1200/48000)*math.exp(-i/150))) for i in range(1440)))
p=Project(title='The Arrival · first spotting pass',frame_count=1440,rate=Rate(24),source_start=86400,cue_start=48,media_path=str(out/'arrival_24.mp4'))
for f,label,priority,target,mood,subtext in [(48,'Enter the corridor','critical','downbeat','Unease','Something withheld'),(127,'A glance back','high','beat','Fear','Being followed'),(251,'Footstep hesitation','medium','beat','Unease','Doubt'),(389,'The door opens','critical','downbeat','Wonder','A hidden truth'),(578,'Room to breathe','low','subdivision','Warmth','Hidden affection'),(793,'Recognition','high','beat','Joy','Relief'),(1103,'Leave it unresolved','medium','beat','Unease','Suspicion')]:
    p.markers.append(Marker(frame=f,label=label,priority=priority,target=target,locked=(f==48),mood=mood,subtext=subtext,notes='Synthetic scene: use this as a starting point for your own spotting.'))
save_project(p,out/'The Arrival.filmcue')
print('Synthetic scenes and demo project ready.')
