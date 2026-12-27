"""Generate original, short PCM guide tones without replacing existing assets."""
from pathlib import Path
import hashlib,io,math,struct,wave

ROOT=Path(__file__).resolve().parents[1]
TONES={'downbeat':(1800,.032),'group':(1400,.026),'beat':(1000,.022),'subdivision':(700,.014)}

def tone(frequency,duration):
    rate=48000;count=round(rate*duration);pcm=[]
    for i in range(count):
        t=i/rate
        envelope=min(1,t/.0005)*math.exp(-8*t/duration)*(1-i/count)
        pcm.append(round(20000*envelope*math.sin(2*math.pi*frequency*t)))
    output=io.BytesIO()
    with wave.open(output,'wb') as audio:
        audio.setnchannels(1);audio.setsampwidth(2);audio.setframerate(rate)
        audio.writeframes(struct.pack('<'+'h'*count,*pcm))
    return output.getvalue()

if __name__=='__main__':
    for name,(frequency,duration) in TONES.items():
        path=ROOT/'demo'/f'click_{name}.wav';data=tone(frequency,duration)
        if path.exists() and path.read_bytes()!=data:raise SystemExit(f'Refusing to replace changed asset: {path}')
        if not path.exists():path.write_bytes(data)
        print(path.name,hashlib.sha256(data).hexdigest())
