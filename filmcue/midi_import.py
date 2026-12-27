"""Bounded SMF conductor-map preview. Picture markers are never imported over hits."""
from dataclasses import dataclass
from fractions import Fraction as F
from pathlib import Path
import copy
import hashlib
import io
import json
import struct
import mido
from .solver import Candidate, Segment, MeterChange, evaluate, validate_map, _effect_incoming
from .storage import musical_signature, selected_candidate, set_selected_map, project_data
from .midi_placement import PICTURE_ORIGIN_TEXT

MAX_BYTES=8*1024*1024
MAX_EVENTS=300000


@dataclass
class MidiMapPreview:
    candidate: Candidate
    markers: list
    warnings: list
    ignored_events: int
    source_name: str
    source_hash: str
    project_signature: str
    matched_current_map: bool = False


def _check_smf(data):
    """Validate bounded chunk/message framing before mido allocates events.

    In particular, reject overlong VLQs before an unbounded integer read. This
    pass does not interpret timing; mido and rational integration do that below.
    """
    if len(data)<14 or data[:4]!=b'MThd':raise ValueError('Not a Standard MIDI File.')
    header=struct.unpack_from('>I',data,4)[0]
    if not 6<=header<=1024 or 8+header>len(data):raise ValueError('Invalid MIDI header.')
    kind,tracks,division=struct.unpack_from('>HHH',data,8)
    if kind not in (0,1):raise ValueError('Use a synchronous Type 0 or Type 1 MIDI file.')
    if division&0x8000:raise ValueError('SMPTE-divided MIDI is not supported; export a beat-based tempo map.')
    if not division or not 1<=tracks<=128 or kind==0 and tracks!=1:raise ValueError('Invalid MIDI track count or beat division.')
    offset=8+header;count=0
    for _ in range(tracks):
        if offset+8>len(data) or data[offset:offset+4]!=b'MTrk':raise ValueError('Invalid MIDI track chunk.')
        size=struct.unpack_from('>I',data,offset+4)[0];pos=offset+8;end=pos+size
        if end>len(data):raise ValueError('Truncated MIDI track.')
        running=None;ended=False;tick=0
        def vlq(cursor):
            value=0
            for _ in range(4):
                if cursor>=end:raise ValueError('Truncated MIDI variable-length value.')
                byte=data[cursor];cursor+=1;value=value*128+(byte&127)
                if not byte&128:return value,cursor
            raise ValueError('Invalid MIDI variable-length value (more than four bytes).')
        while pos<end:
            delta,pos=vlq(pos);tick+=delta
            if tick>division*10_000_000:raise ValueError('MIDI map exceeds ten million quarter-note beats.')
            if pos>=end:raise ValueError('Truncated MIDI event.')
            status=data[pos]
            if status<128:
                if running is None:raise ValueError('Invalid MIDI running status.')
                status=running
            else:pos+=1
            if status==255:
                if pos>=end:raise ValueError('Truncated MIDI meta event.')
                meta=data[pos];pos+=1;length,pos=vlq(pos)
                if meta==47:
                    if length or pos!=end:raise ValueError('Invalid MIDI end-of-track event.')
                    ended=True
                pos+=length
            elif status in (240,247):
                length,pos=vlq(pos);pos+=length;running=None
            elif 128<=status<=239:
                running=status;length=1 if status>>4 in (12,13) else 2
                if pos+length>end or any(v>=128 for v in data[pos:pos+length]):raise ValueError('Invalid MIDI channel message.')
                pos+=length
            else:raise ValueError('Unsupported system event in MIDI file.')
            if pos>end:raise ValueError('Truncated MIDI event payload.')
            count+=1
            if count>MAX_EVENTS:raise ValueError('MIDI file exceeds 300,000 events; export only the conductor map.')
        if not ended:raise ValueError('MIDI track has no end-of-track event.')
        offset=end
    if offset!=len(data):raise ValueError('Unexpected data after MIDI tracks.')


def _identity(c):
    # Redundant equal tempo/meter events do not change a map's meaning.
    tempos=[];meters=[]
    for s in c.segments:
        if not tempos or tempos[-1][1]!=s.bpm:tempos.append((s.beat,s.bpm))
    for m in c.meters:
        if not meters or meters[-1][1]!=m.meter:meters.append((m.beat,m.meter))
    return tempos,meters


def _describe_verified_effects(c,p):
    """Attach report descriptors only after the actual returned clock passed QA.

    No tempo sample is inserted, moved or changed by this operation.
    """
    markers={m.id:m for m in p.markers};metadata=[]
    for effect in p.tempo_effects:
        start=p.time(markers[effect.start_id].frame);end=p.time(markers[effect.end_id].frame)
        incoming=_effect_incoming(((s.seconds,s.bpm) for s in c.segments),start,p)
        initial=effect.start_bpm if effect.start_bpm is not None else incoming
        resume=effect.resume_bpm if effect.resume_bpm is not None else incoming
        steps=1 if effect.kind=='fermata' else min(4096,max(2,((end-start)*96).__ceil__()))
        metadata.append({'id':effect.id,'kind':effect.kind,'start_id':effect.start_id,'end_id':effect.end_id,
            'start_seconds':str(start),'end_seconds':str(end),'start_bpm':str(initial),
            'end_bpm':str(c.tempo_at(start) if effect.kind=='fermata' else effect.end_bpm),
            'resume_bpm':str(resume),'hold_beats':str(effect.hold_beats),'steps':steps})
    c.effects=metadata


def _check_save_size(p):
    # Leave room for relative media paths and subsequent small narrative edits.
    if len(json.dumps(project_data(p),ensure_ascii=False,indent=2).encode('utf-8'))>4_900_000:
        raise ValueError('Returned map exceeds the 5 MB project save limit. Export a shorter cue or simplify dense tempo events in the DAW before importing.')


def preview_midi_map(path,project):
    """Return an inspected proposal without mutating the project or its hits."""
    path=Path(path)
    with path.open('rb') as f:data=f.read(MAX_BYTES+1)
    if len(data)>MAX_BYTES:raise ValueError('MIDI file exceeds the 8 MB import limit; export only the conductor map.')
    _check_smf(data);warnings=[]
    try:
        try:mid=mido.MidiFile(file=io.BytesIO(data),charset='utf-8')
        except UnicodeDecodeError:
            mid=mido.MidiFile(file=io.BytesIO(data),charset='latin1')
            warnings.append('MIDI text was not UTF-8; preview labels use Latin-1. Picture hit names stay unchanged.')
    except (EOFError,OSError,ValueError,KeyError,IndexError,TypeError) as exc:
        raise ValueError(f'Cannot read MIDI map: {exc}') from exc
    tempos={};meters={};markers=[];ignored=0;smpte=False;picture_origin=False
    def add(events,tick,value,label):
        if tick in events and events[tick]!=value:raise ValueError(f'Conflicting {label} events at MIDI tick {tick}. Export one authoritative conductor track.')
        events[tick]=value
    for track in mid.tracks:
        tick=0
        for msg in track:
            tick+=msg.time
            if msg.type=='set_tempo':add(tempos,tick,msg.tempo,'tempo')
            elif msg.type=='time_signature':add(meters,tick,(msg.numerator,msg.denominator),'meter')
            elif msg.type in ('marker','cue_marker'):
                markers.append({'text':msg.text,'tick':tick})
                if len(markers)>10000:raise ValueError('Use at most 10,000 MIDI markers in the return preview.')
            elif msg.type=='smpte_offset':smpte=True
            elif msg.type=='text' and msg.text==PICTURE_ORIGIN_TEXT:picture_origin=True
            elif not msg.is_meta:ignored+=1
    if 0 not in tempos:tempos[0]=500000;warnings.append('No initial tempo: MIDI default quarter-note = 120 BPM is used.')
    if 0 not in meters:meters[0]=(4,4);warnings.append('No initial meter: MIDI default 4/4 is used.')
    segments=[]
    for tick,tempo in sorted(tempos.items()):
        if not 1<=tempo<=16777215:raise ValueError('MIDI tempo must be a positive finite value.')
        beat=F(tick,mid.ticks_per_beat)
        seconds=F(0) if not segments else segments[-1].seconds+(beat-segments[-1].beat)*60/segments[-1].bpm
        segments.append(Segment(beat,seconds,F(60_000_000,tempo)))
    changes=[MeterChange(F(tick,mid.ticks_per_beat),meter) for tick,meter in sorted(meters.items())]
    c=validate_map(Candidate('Imported · '+path.stem,meters[0],segments,meters=changes,
        explanation='Imported MIDI tempo/meter map. MIDI beat zero is the current cue start; picture hits stay fixed.'))
    file_map=c
    p=copy.deepcopy(project);p.validate();signature=musical_signature(p);matched=False
    existing=selected_candidate(p)
    if picture_origin:
        # A DAW can retain free text after removing the leading bars. Recognize
        # only an unchanged explicit cue or padded conductor clock; never use a
        # stale origin label alone to shift a modified return. Do not normalize
        # redundant events here: those distinguish a constant padded clock.
        from .exports import quantized_map,PPQ
        from .midi_placement import place_midi_map
        recognized=False
        if existing is not None:
            current=quantized_map(existing)
            padded,_=place_midi_map(p,current,'protools',PPQ)
            if c.segments==current.segments and c.meters==current.meters:
                picture_origin=False;recognized=True
                warnings.append('Retained picture-origin label ignored: the explicit conductor clock already starts at the current cue.')
            elif c.segments==padded.segments and c.meters==padded.meters:recognized=True
        if not recognized:
            raise ValueError('Ambiguous MIDI origin: the picture-origin label remains but the conductor map changed or does not match this cue. Export a cue-only return from the DAW without the retained Film Cue origin text before previewing it.')
    lead=p.rate.seconds(p.cue_start) if picture_origin else F(0)
    if lead:
        cut=c.beat_at(lead)
        if c.bar_start(cut)!=cut:
            raise ValueError('Picture-origin MIDI no longer has a complete bar at the current cue start. Export only the cue from the DAW, beginning at its cue downbeat.')
        segments=[Segment(F(0),F(0),c.tempo_at(lead))]+[
            Segment(s.beat-cut,s.seconds-lead,s.bpm) for s in c.segments if s.beat>cut]
        changes=[MeterChange(F(0),c.meter_at(cut))]+[
            MeterChange(m.beat-cut,m.meter) for m in c.meters if m.beat>cut]
        c=validate_map(Candidate(c.name,changes[0].meter,segments,meters=changes,
            explanation='Picture-origin Film Cue MIDI: included lead-in removed once; picture hits stay fixed.'))
        warnings.append('Recognized Film Cue picture-origin MIDI. Its lead-in is removed once before applying the cue map.')
    if len(c.meters)>1000:raise ValueError('Use at most 1,000 meter changes so the returned map can be saved and reopened.')
    if existing is not None:
        from .exports import quantized_map
        try:matched=_identity(c)==_identity(quantized_map(existing))
        except ValueError:matched=False
        if matched:
            c=copy.deepcopy(existing);c.name='Returned · '+path.stem
            warnings.append('Map matches the current map’s MIDI representation; original exact timing and manual/effect rules are retained.')
    evaluate(c,p,check_effects=True);c.signature=signature
    if c.valid:
        _describe_verified_effects(c,p);set_selected_map(p,c);_check_save_size(p)
    warnings.append('MIDI tempo uses whole microseconds per quarter note and positions use ticks. A DAW export may round the original clock; exact Film Cue requirements are still enforced.')
    warnings.append(('MIDI file begins at picture start '+p.timecode(0)+'. The cue is at '+p.timecode(p.cue_start)+'.' if picture_origin
                     else 'MIDI beat zero is placed at cue start '+p.timecode(p.cue_start)+'.')+' Original picture hits are never moved or replaced.')
    if smpte:warnings.append('Embedded SMPTE offset is not applied; confirm the cue-start alignment shown above.')
    if ignored:warnings.append(f'{ignored:,} note/controller/SysEx events are ignored; only the tempo and meter map can be applied.')
    if not c.valid:warnings.append('Existing required hits/manual rules/effects conflict with this map. Applying is blocked; MIDI rounding does not silently relax a rule.')
    for marker in markers:
        seconds=file_map.time_at(F(marker['tick'],mid.ticks_per_beat))-lead
        frame=F(p.cue_start)+seconds*p.rate.fps
        marker.update(cue_seconds=seconds,file_frame=frame,timecode=p.timecode(round(frame))+(' ≈' if frame.denominator!=1 else ''))
    return MidiMapPreview(c,markers,warnings,ignored,path.name,hashlib.sha256(data).hexdigest(),signature,matched)


def project_with_imported_map(project,preview):
    """Return a new project for one undoable apply; reject stale or invalid plans."""
    if preview.project_signature!=musical_signature(project):raise ValueError('Project timing changed after preview; inspect the MIDI file again.')
    p=copy.deepcopy(project);c=copy.deepcopy(preview.candidate)
    validate_map(c);evaluate(c,p,check_effects=True)
    if not c.valid:raise ValueError('Imported map conflicts with current requirements: '+'; '.join(c.warnings))
    _describe_verified_effects(c,p);set_selected_map(p,c);_check_save_size(p)
    return p
