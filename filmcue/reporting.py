"""Readable handoff views; all displayed values are escaped at the HTML boundary."""
from fractions import Fraction as F
import html


def _esc(value):
    return html.escape(str(value))


def _musical_position(c, seconds):
    beat=c.beat_at(seconds)
    bar,_,offset=c.bar_beat(beat)
    meter=c.meter_at(beat)
    return {'actual_quarter_note':str(beat),'bar':bar,
            'denominator_beat':str(1+offset/F(4,meter[1])),'meter':list(meter)}


def _boundary(p, c, seconds):
    frame=F(p.cue_start)+seconds*p.rate.fps
    nearest=round(frame)
    return {'cue_seconds_exact':str(seconds),'file_frame_exact':str(frame),
            'source_frame_exact':str(frame+p.source_start),'source_timecode':p.timecode(nearest),
            'source_timecode_exact':frame.denominator==1,
            **_musical_position(c,seconds)}


def _music_label(position):
    if 'bar' not in position:return 'Before cue; musical placement omitted'
    n,d=position['meter']
    return f'Bar {position["bar"]}, beat {position["denominator_beat"]} ({n}/{d})'


def _boundary_label(position):
    suffix='exact frame boundary' if position['source_timecode_exact'] else 'nearest frame; approximate'
    return f'{position["source_timecode"]} ({suffix}); {_music_label(position)}'


def _table(headers, rows):
    return '<table><thead><tr>'+''.join('<th>'+_esc(h)+'</th>' for h in headers)+'</tr></thead><tbody>'+''.join(
        '<tr>'+''.join('<td>'+_esc(cell)+'</td>' for cell in row)+'</tr>' for row in rows)+'</tbody></table>'



def tempo_regions(p,c):
    """Exact meaningful clock regions for reports and proposal comparison.

    Caller supplies a validated candidate. Finite samples within an effect
    are represented by that one region; they remain in the candidate/MIDI.
    """
    result=[]
    for i,segment in enumerate(c.segments):
        if any(F(e['start_seconds'])<=segment.seconds<F(e['end_seconds']) for e in c.effects):continue
        end=c.segments[i+1].seconds if i+1<len(c.segments) else p.time(p.frame_count)
        end=min(end,p.time(p.frame_count))
        if end<=segment.seconds:continue
        row={'kind':'constant','start_seconds':str(segment.seconds),'end_seconds':str(end),
             'start_bpm':str(segment.bpm),'end_bpm':str(segment.bpm),'resume_bpm':'','sample_count':1}
        if result and result[-1]['kind']=='constant' and result[-1]['end_seconds']==row['start_seconds'] and result[-1]['end_bpm']==row['start_bpm']:
            result[-1]['end_seconds']=row['end_seconds'];result[-1]['sample_count']+=1
        else:result.append(row)
    for effect in c.effects:
        start=F(effect['start_seconds']);end=F(effect['end_seconds'])
        result.append({'kind':effect['kind'],'start_seconds':str(start),'end_seconds':str(end),
                       'start_bpm':str(c.tempo_at(start)),'end_bpm':str(effect['end_bpm']),
                       'resume_bpm':str(effect['resume_bpm']),
                       'sample_count':sum(start<=s.seconds<end for s in c.segments)})
    return sorted(result,key=lambda r:F(r['start_seconds']))

def _report_html(p, report, rows, c=None):
    musical=c is not None
    page='''<!doctype html><html lang="en"><head><meta charset="utf-8"><title>'''+_esc(p.title)+''' — spotting report</title><style>
body{font:15px Segoe UI,sans-serif;color:#172633;margin:36px;line-height:1.45;max-width:1100px}h1{font-size:30px}h2{margin-top:28px}h3{margin-bottom:8px}table{border-collapse:collapse;width:100%;font-size:12px}th,td{padding:8px;border:1px solid #cbd5df;text-align:left;vertical-align:top;overflow-wrap:anywhere}th{background:#e6edf3}p{overflow-wrap:anywhere}.marker{margin-bottom:24px}.notes{white-space:pre-wrap}summary{cursor:pointer}@media print{body{margin:12px}thead{display:table-header-group}tr{break-inside:avoid}.marker{break-inside:avoid}}
</style></head><body><h1>'''+_esc(p.title)+'</h1>'
    page+=f'<p>{_esc(report["frame_rate"])} fps {"DF" if p.rate.drop else "NDF"}. Cue begins at <b>{_esc(p.timecode(p.cue_start))}</b> (file frame {p.cue_start}); source frame zero: {_esc(p.timecode(0))}.</p>'
    if musical:
        page+='<p>'+_esc(c.name)+' · '+_esc(c.explanation)+'</p><p>'+_esc(report['origin'])+'</p>'
        if report.get('marker_time_reference'):
            page+='<p>'+_esc(report['marker_time_reference'])+'</p>'
        if report.get('target_daw')=='cubase':
            page+='<p><a href="IMPORT_INTO_CUBASE.html">Cubase import guide and exact marker timecodes</a>. Set the imported marker track to Linear timebase before editing tempo.</p>'
        page+='<p>Musical positions below describe the exact rational map at each picture hit, using one-based bars and denominator beats. Grid alignment errors are separate; positive means musical grid later than picture. MIDI uses the disclosed rounded representation.</p>'
    else:
        page+='<p><b>Spotting-only handoff. Musical placement not included. No MIDI is included.</b> Musical requests and lock flags describe intent only; they have not been resolved or verified by this export.</p>'
    page+='<h2>Spotting and narrative</h2>'
    if not rows:page+='<p>No spotting markers.</p>'
    for row in rows:
        page+='<section class="marker"><h3>'+_esc(row['timecode'])+' · '+_esc(row['label'])+'</h3>'
        values=[('Category',row['category']),('Priority',row['priority']),('Target grid',row['target']),
                ('Required lock','Required' if row['locked'] else 'Preference / unlocked')]
        page+=_table([v[0] for v in values],[[v[1] for v in values]])
        page+='<p>File frame '+_esc(row['frame'])+'; exact cue seconds '+_esc(row['cue_seconds_exact'])+'.</p>'
        page+='<p>Timing allowance: early '+_esc(row['effective_timing_early_frames'])+' frames; late '+_esc(row['effective_timing_late_frames'])+' frames'+(' (scene default)' if row['timing_early_frames'] is None else ' (individual hit)')+'. Positive grid error means musical grid later than picture.</p>'
        if musical:
            page+='<p>'+_esc(_music_label(row))
            if row.get('aligned_quarter_note','')!='':
                page+='; aligned quarter note '+_esc(row['aligned_quarter_note'])+'; rational grid error '+_esc(row['error_frames'])+' frames; MIDI grid error '+_esc(row['midi_grid_error_frames'])+' frames'
            page+='.</p>'
        page+=_table(['Surface / mood','Subtext','Intention','Tension / energy'],[[row[k] for k in ('mood','subtext','intention','tension')]])
        page+='<p class="notes"><b>Notes:</b> '+_esc(row['notes'])+'</p></section>'
    if musical:
        regions=[]
        for r in tempo_regions(p,c):
            bpm=r['start_bpm'] if r['kind']=='constant' else f'{r["start_bpm"]} → {r["end_bpm"]}; resume {r["resume_bpm"]}'
            regions.append([r['kind'],_boundary_label(_boundary(p,c,F(r['start_seconds']))),
                            _boundary_label(_boundary(p,c,F(r['end_seconds']))),bpm])
        page+='<h2>Tempo roadmap</h2>'+_table(['Region','Start source TC / musical position','End source TC / musical position','Quarter-note BPM'],regions)
        page+=f'<p>{len(report["tempo_events"])} exported tempo events; exact events in MIDI/JSON. Each requested effect is shown as one region above.</p>'
        page+='<h2>Meter changes</h2>'+_table(['Source TC / musical position','Meter'],[
            [_boundary_label(_boundary(p,c,c.time_at(m.beat))),f'{m.meter[0]}/{m.meter[1]}'] for m in c.meters])
        if report['manual_overrides']:
            manual=[]
            for r in report['manual_overrides']:
                manual.append([r['name'],_boundary_label(r['start_position']) if 'start_position' in r else 'Inactive (Auto)',
                    _boundary_label(r['end_position']) if 'end_position' in r else 'Inactive (Auto)',
                    f'{r["tempo_mode"]}: {r["bpm"]} BPM',f'{r["meter_mode"]}: {r["meter"][0]}/{r["meter"][1]}'])
            page+='<h2>Manual sections</h2>'+_table(['Section','Start source TC / musical position','End source TC / musical position','Tempo','Meter'],manual)
            page+='<p>'+_esc(report['manual_verification'])+'</p>'
            page+=f'<p>Maximum manual tempo rounding: {report["max_manual_tempo_rounding_bpm"]:.9f} BPM. Maximum boundary representation drift: {report["max_manual_boundary_rounding_ms"]:.6f} ms.</p>'
        page+='<h2>Verification and handoff</h2>'
        page+=f'<p>Maximum MIDI marker drift after re-import: {report["max_marker_drift_ms"]:.6f} ms. Tempo-grid drift at scene end: {report["end_tempo_drift_ms"]:.6f} ms. Marker precision bound: {report["marker_precision_bound_ms"]:.6f} ms. Maximum effect-boundary rounding drift: {report["max_effect_boundary_drift_ms"]:.6f} ms.</p>'
        page+='<p>'+_esc(report['rounding'])+'</p><p>'+_esc(report['host_interoperability'])+'</p><p>'+_esc(report['text_encoding'])+'</p><p>Markers before cue start are excluded from MIDI but retained in CSV/JSON. Fractional picture boundaries use the nearest frame only for the labeled timecode display; JSON retains exact frame/time/beat fractions.</p>'
    page+='<p>Print this page from a browser for a paper/PDF copy.</p></body></html>'
    return page
