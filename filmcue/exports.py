"""Verified SMF placement and absolute source marker lists."""
from fractions import Fraction as F
from pathlib import Path
from dataclasses import asdict
import csv, json, shutil, tempfile, time
from .reporting import _musical_position, _boundary, _report_html
import mido
from .solver import Candidate, Segment, evaluate, Cancelled, validate_map
from .storage import project_data, musical_signature
from .model import marker_timing_window
from .midi_placement import place_midi_map,PICTURE_ORIGIN_TEXT

PPQ=9600

def quantized_map(c):
    validate_map(c)
    segments=[]
    for s in c.segments:
        beat=F(round(s.beat*PPQ),PPQ)
        tempo=round(F(60_000_000)/s.bpm)
        if not 1<=tempo<=16777215: raise ValueError('Tempo is outside the MIDI range.')
        if segments and beat<=segments[-1].beat:raise ValueError('Tempo events collide on a MIDI tick; increase the effect duration or reduce event density.')
        seconds=F(0) if not segments else segments[-1].seconds+(beat-segments[-1].beat)*60/segments[-1].bpm
        segments.append(Segment(beat,seconds,F(60_000_000,tempo)))
    # Supported denominator powers divide PPQ exactly: meter bar boundaries need
    # no tick rounding, unlike arbitrary rational tempo-step locations.
    for m in c.meters:
        if (m.beat*PPQ).denominator!=1:raise ValueError('Meter boundary cannot be represented by MIDI ticks.')
    return validate_map(Candidate(c.name,c.meter,segments,explanation=c.explanation,meters=list(c.meters),effects=list(c.effects),issues=list(c.issues),signature=c.signature))

def read_midi(path):
    """Independent integration of the serialized integer delta ticks and tempos."""
    mid=mido.MidiFile(path,charset='utf-8');tempo=500000;t=F(0);tick=0
    result={'markers':[],'tempos':[],'meters':[]}
    for event in mido.merge_tracks(mid.tracks):
        t+=F(event.time*tempo,mid.ticks_per_beat*1_000_000);tick+=event.time
        if event.type=='set_tempo':
            tempo=event.tempo;result['tempos'].append({'tick':tick,'seconds':t,'tempo':tempo})
        elif event.type=='time_signature':result['meters'].append([t,event.numerator,event.denominator])
        elif event.type=='marker':result['markers'].append({'seconds':t,'text':event.text,'tick':tick})
    return result

def _safe_csv(value):
    s=str(value)
    return "'"+s if s.startswith(('\t','\r','\n')) or s.lstrip().startswith(('=','+','-','@')) else s

def _publish_new_folder(staging,folder,cancel):
    """Retry only transient directory-access denial, without replacing output."""
    for attempt in range(6):
        if cancel():raise Cancelled()
        if folder.exists():raise FileExistsError('Export destination already exists; no output replaced.')
        try:
            staging.rename(folder)
            return
        except PermissionError:
            if attempt==5:raise
            time.sleep(.05*2**attempt)


def _marker_rows(p):
    rows=[]
    for m in sorted(p.markers,key=lambda m:m.frame):
        early,late=marker_timing_window(p,m)
        rows.append({**asdict(m),'timecode':p.timecode(m.frame),
                     'source_frame_exact':str(m.frame+p.source_start),
                     'cue_seconds_exact':str(p.time(m.frame)),
                     'timing_early_frames':str(m.timing_early_frames) if m.timing_early_frames is not None else None,
                     'timing_late_frames':str(m.timing_late_frames) if m.timing_late_frames is not None else None,
                     'effective_timing_early_frames':str(early),'effective_timing_late_frames':str(late)})
    return rows


def _write_sidecars(p, staging, report, rows, columns, c=None):
    (staging/'markers.json').write_text(json.dumps({**report,'markers':rows},ensure_ascii=False,indent=2),encoding='utf-8')
    with (staging/'markers.csv').open('w',encoding='utf-8-sig',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader()
        writer.writerows({k:_safe_csv(row.get(k,'')) for k in columns} for row in rows)
    if c is not None and report['manual_overrides']:
        fields=['name','tempo_mode','bpm','meter_mode','meter','id']
        endpoint_fields=['source_timecode','source_timecode_exact','file_frame_exact','source_frame_exact',
                         'cue_seconds_exact','actual_quarter_note','bar','denominator_beat','meter']
        fields+=[endpoint+'_'+key for endpoint in ('start','end') for key in endpoint_fields]
        with (staging/'manual_sections.csv').open('w',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=fields);writer.writeheader()
            for rule in report['manual_overrides']:
                row={key:rule[key] for key in ('name','tempo_mode','bpm','meter_mode','meter','id')}
                for endpoint in ('start','end'):
                    row.update({endpoint+'_'+key:value for key,value in rule.get(endpoint+'_position',{}).items()})
                writer.writerow({k:_safe_csv(row.get(k,'')) for k in fields})
    (staging/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (staging/'project_snapshot.json').write_text(json.dumps(project_data(p),ensure_ascii=False,indent=2),encoding='utf-8')
    (staging/'spotting_report.html').write_text(_report_html(p,report,rows,c),encoding='utf-8')


def export_spotting_bundle(p,folder,cancel=lambda:False):
    """Export validated picture facts/intent, independently of musical feasibility.

    A snapshot may retain an existing selected map as project data; no map is
    selected, resolved, evaluated, or claimed as a placement by this path.
    """
    if cancel():raise Cancelled()
    p.validate()
    folder=Path(folder).resolve()
    if folder.exists():raise FileExistsError('Choose a new export folder; existing exports are preserved.')
    folder.parent.mkdir(parents=True,exist_ok=True)
    staging=Path(tempfile.mkdtemp(prefix='.filmcue-export-',dir=folder.parent))
    try:
        report={'export_kind':'spotting_only','musical_placement_included':False,'midi_included':False,
                'status':'Picture facts and spotting intent only. Musical placement not included. No MIDI.',
                'cue_start_frame':p.cue_start,'cue_source_timecode':p.timecode(p.cue_start),
                'source_start_timecode':p.timecode(0),'frame_rate':f'{p.rate.numerator}/{p.rate.denominator}',
                'drop_frame':p.rate.drop,'source_frame_origin':p.source_start,
                'snapshot_status':'Project snapshot preserves requests and any saved map; musical feasibility is not assessed by this export.'}
        rows=_marker_rows(p)
        columns=['label','frame','source_frame_exact','timecode','cue_seconds_exact','category','priority','target','locked',
                 'timing_early_frames','timing_late_frames','effective_timing_early_frames','effective_timing_late_frames',
                 'mood','subtext','intention','tension','notes','id']
        _write_sidecars(p,staging,report,rows,columns)
        if cancel():raise Cancelled()
        _publish_new_folder(staging,folder,cancel)
        return report
    finally:
        if staging.exists():shutil.rmtree(staging)

def export_bundle(p,c,folder,cancel=lambda:False,*,target='standard'):
    if cancel():raise Cancelled()
    if target not in ('standard','cubase','protools','logic'):raise ValueError('Unknown MIDI export target.')
    p.validate();validate_map(c);evaluate(c,p,check_effects=True)
    if c.signature and c.signature!=musical_signature(p):raise ValueError('Project timing changed; this map is stale. Generate new candidates before exporting.')
    if p.tempo_effects and (not c.signature or {e['id'] for e in c.effects}!={e.id for e in p.tempo_effects}):raise ValueError('Export requires a generated map containing all requested tempo effects.')
    if not c.valid: raise ValueError('Export blocked: '+('; '.join(c.warnings) or 'resolve the locked-hit failures.'))
    # Rational manual rules have just been verified exactly. MIDI necessarily
    # uses integer microseconds and ticks; verify its hit tolerance separately
    # and disclose the measured representation changes without relaxing a rule.
    q=evaluate(quantized_map(c),p,check_manual=False)
    if not q.valid: raise ValueError('MIDI rounding violates a required hit timing window: '+'; '.join(q.warnings))
    output,placement=place_midi_map(p,q,target,PPQ)
    lead=F(placement['lead_in_seconds_exact']);cue_beat=F(placement['cue_quarter_note'])
    folder=Path(folder).resolve()
    if folder.exists(): raise FileExistsError('Choose a new export folder; existing exports are preserved.')
    folder.parent.mkdir(parents=True,exist_ok=True)
    staging=Path(tempfile.mkdtemp(prefix='.filmcue-export-',dir=folder.parent))
    try:
        mid=mido.MidiFile(type=0,ticks_per_beat=PPQ,charset='utf-8')
        tempo_track=mido.MidiTrack()
        tempo_track.append(mido.MetaMessage('track_name',name='Film Cue — '+c.name))
        if target=='protools':tempo_track.append(mido.MetaMessage('text',text=PICTURE_ORIGIN_TEXT))
        tempo_track.append(mido.MetaMessage('text',text=f'Import at {placement["origin"]} timecode {placement["midi_start_timecode"]}; cue source timecode {p.timecode(p.cue_start)}; frame rate {p.rate.numerator}/{p.rate.denominator}; DF={p.rate.drop}.'))
        events=[]
        for meter in output.meters:
            events.append((round(meter.beat*PPQ),0,mido.MetaMessage('time_signature',numerator=meter.meter[0],denominator=meter.meter[1])))
        for s in output.segments:
            events.append((round(s.beat*PPQ),1,mido.MetaMessage('set_tempo',tempo=round(F(60_000_000)/s.bpm))))
        last=0
        for tick,order,event in sorted(events,key=lambda e:(e[0],e[1])):
            tempo_track.append(event.copy(time=tick-last));last=tick
        markers=mido.MidiTrack();last=0
        active=sorted((m for m in p.markers if m.frame>=p.cue_start),key=lambda m:m.frame)
        for m in active:
            tick=round((cue_beat+q.beat_at(p.time(m.frame)))*PPQ)
            markers.append(mido.MetaMessage('marker',text=m.label,time=tick-last));last=tick
        # Keep conductor events and hits together for marker-import compatibility.
        # Merge absolute tick positions, never concatenate the delta-timed lists.
        # Same-tick meter/tempo events remain before markers; picture frames stay
        # authoritative when a different map is exported.
        mid.tracks.append(mido.merge_tracks([tempo_track,markers]))
        if cancel():raise Cancelled()
        mid.save(staging/'tempo_map.mid')
        parsed=read_midi(staging/'tempo_map.mid')
        if len(parsed['markers'])!=len(active) or len(parsed['tempos'])!=len(output.segments) or len(parsed['meters'])!=len(output.meters): raise ValueError('MIDI verification failed: event count mismatch.')
        drift=[abs(got['seconds']-(lead+p.time(m.frame))) for got,m in zip(parsed['markers'],active)]
        for got,s in zip(parsed['tempos'],output.segments):
            if got['seconds']!=s.seconds or got['tick']!=round(s.beat*PPQ) or got['tempo']!=round(F(60_000_000)/s.bpm): raise ValueError('MIDI tempo roundtrip failed.')
        for got,meter in zip(parsed['meters'],output.meters):
            if got!=[output.time_at(meter.beat),*meter.meter]:raise ValueError('MIDI meter roundtrip failed.')
        max_drift=max(drift,default=F(0))
        precision_bound=max((F(30,PPQ)/s.bpm for s in q.segments),default=F(0))
        if max_drift>precision_bound: raise ValueError('MIDI marker roundtrip exceeded half a tick at the slowest exported tempo.')
        end_beat=c.beat_at(p.time(p.frame_count-1))
        report={'candidate':c.name,'meter':list(c.meter),'ppq':PPQ,'max_marker_drift_ms':float(max_drift*1000),'end_tempo_drift_ms':float(abs(q.time_at(end_beat)-c.time_at(end_beat))*1000),'cue_start_frame':p.cue_start,'cue_source_timecode':p.timecode(p.cue_start),'source_start_timecode':p.timecode(0),'frame_rate':f'{p.rate.numerator}/{p.rate.denominator}','drop_frame':p.rate.drop,'host_interoperability':'Not tested in Pro Tools, Logic or Cubase. Standard MIDI generation and re-import verified. Native marker import is host dependent.','text_encoding':'UTF-8; host text handling is unverified.','origin':'MIDI beat 0 = cue start. Place MIDI at the stated cue source timecode in the DAW; no automatic absolute-position claim.','rounding':'Tempo rounded to integer microseconds per quarter; marker ticks mapped using the rounded map. CSV/JSON retain source frames.','warnings':['Fixed meter, step tempos. Markers before cue start are excluded from MIDI but retained in CSV/JSON.']}
        report.update(midi_format=0,midi_track_count=1,
            marker_time_reference='Hits are fixed to picture frames in Film Cue. MIDI stores marker positions in ticks and does not set a DAW marker to Absolute time reference. A later tempo edit in the DAW may move imported MIDI markers.',
            meters=[{'beat':str(m.beat),'seconds':str(output.time_at(m.beat)),'meter':list(m.meter)} for m in output.meters],
            effects=list(c.effects),marker_precision_bound_ms=float(precision_bound*1000),
            max_effect_boundary_drift_ms=max((float(abs(q.time_at(F(round(c.beat_at(F(e[key]))*PPQ),PPQ))-F(e[key]))*1000) for e in c.effects for key in ('start_seconds','end_seconds')),default=0),
            warnings=['Meter events occur at complete bar boundaries. All ramps and fermatas use positive finite step tempos; no host pause. Markers before cue start are excluded from MIDI but retained in CSV/JSON.'])
        from .manual import position_time
        manual_rows=[];tempo_rounding=[];boundary_rounding=[]
        for rule in p.manual_overrides:
            row=asdict(rule);row['bpm']=str(rule.bpm)
            for endpoint in ('start','end'):row[endpoint]['beat']=str(row[endpoint]['beat'])
            if rule.tempo_mode!='auto' or rule.meter_mode!='auto':
                start=position_time(rule.start,p,c);end=position_time(rule.end,p,c)
                row.update(start_seconds=str(start),end_seconds=str(end),
                           start_position=_boundary(p,c,start),end_position=_boundary(p,c,end))
                if rule.tempo_mode=='lock':tempo_rounding.append(abs(F(60_000_000,round(F(60_000_000)/rule.bpm))-rule.bpm))
                boundary_rounding.extend(abs(q.time_at(F(round(c.beat_at(t)*PPQ),PPQ))-t) for t in (start,end))
            manual_rows.append(row)
        report.update(manual_overrides=manual_rows,max_manual_tempo_rounding_bpm=float(max(tempo_rounding,default=F(0))),
                      max_manual_boundary_rounding_ms=float(max(boundary_rounding,default=F(0))*1000),
                      manual_verification='All manual locks verified exactly on the rational map before MIDI conversion. MIDI tempo uses the nearest integer microseconds per quarter; endpoint beat positions use the nearest tick. Reported rounding is representation error, not a relaxed manual lock.')
        report.update(export_kind='midi_bundle',musical_placement_included=True,midi_included=True,
                      source_frame_origin=p.source_start,
                      tempo_events=[{key:str(getattr(s,key)) for key in ('beat','seconds','bpm')} for s in output.segments],
                      rational_tempo_events=[{key:str(getattr(s,key)) for key in ('beat','seconds','bpm')} for s in c.segments])
        report['midi_placement']=placement
        if target=='protools':
            report['origin']=('MIDI beat 0 = picture start at '+placement['midi_start_timecode']+
                '. The picture lead-in is included. Cue start is '+p.timecode(p.cue_start)+
                ' at MIDI bar '+str(placement['cue_bar'])+'. Import at picture start; do not add the cue offset again.')
        rows=_marker_rows(p);error_by_id={e.marker_id:e for e in c.errors};quant_by_id={e.marker_id:e for e in q.errors}
        for row in rows:
            e=error_by_id.get(row['id']);qe=quant_by_id.get(row['id'])
            if row['frame']>=p.cue_start:
                row.update(_musical_position(c,p.time(row['frame'])))
                midi_beat=F(round((cue_beat+q.beat_at(p.time(row['frame'])))*PPQ),PPQ)
                row.update(midi_quarter_note=str(midi_beat),midi_bar=output.bar_beat(midi_beat)[0])
            row.update(aligned_quarter_note=str(e.beat) if e else '',error_frames=float(e.seconds*p.rate.fps) if e else '',
                       error_frames_exact=str(e.seconds*p.rate.fps) if e else '',
                       midi_grid_error_frames=float(qe.seconds*p.rate.fps) if qe else '',
                       midi_grid_error_frames_exact=str(qe.seconds*p.rate.fps) if qe else '')
        columns=['label','frame','source_frame_exact','timecode','cue_seconds_exact','category','priority','target','locked',
                 'timing_early_frames','timing_late_frames','effective_timing_early_frames','effective_timing_late_frames',
                 'mood','subtext','intention','tension','notes','actual_quarter_note','bar','denominator_beat','meter',
                 'aligned_quarter_note','error_frames','midi_grid_error_frames','midi_quarter_note','midi_bar','id']
        report['target_daw']=target
        if target=='cubase':
            from .daw_handoff import cubase_handoff,write_cubase_guide
            report['daw_handoff']=cubase_handoff(p,rows)
            write_cubase_guide(p,rows,staging,report)
        from .daw_transfer import write_transfer_files
        write_transfer_files(p,c,staging,report,target)
        _write_sidecars(p,staging,report,rows,columns,c)
        if cancel():raise Cancelled()
        _publish_new_folder(staging,folder,cancel)
        return report
    finally:
        # Only the fresh staging directory owned by this export is cleaned up.
        if staging.exists(): shutil.rmtree(staging)
