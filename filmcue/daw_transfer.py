"""Reviewable DAW handoff details, separate from verified SMF generation."""
import copy
import hashlib
from html import escape
import json
from fractions import Fraction as F
from .solver import evaluate,validate_map
from .storage import musical_signature

DAWS={'protools':'Pro Tools','cubase':'Cubase','logic':'Logic Pro','standard':'Standard MIDI'}
SOURCES={
    'protools':('Avid MIDI import help (documented First 12.3 workflow)',
        'https://apps.avid.com/proToolsFirstHelp/version12.3/enu/Pro%20Tools%20First%20Help/sess7.import.17.20.html'),
    'cubase':('Steinberg MIDI import options',
        'https://www.steinberg.help/r/cubase-pro/15.0/en/cubase_nuendo/topics/preferences/preferences_midi_midi_file_import_options_r.html?contentId=u1NHlJBAfqTrfj0eW_QNMQ'),
    'logic':('Apple Standard MIDI files',
        'https://support.apple.com/guide/logicpro/standard-midi-files-lgcpdf6a3851/mac')}


def transfer_plan(project,candidate,target='protools'):
    if target not in DAWS:raise ValueError('Unknown DAW target.')
    p=copy.deepcopy(project);c=copy.deepcopy(candidate);p.validate();validate_map(c)
    if c.signature and c.signature!=musical_signature(p):raise ValueError('Selected map is stale; regenerate or re-import before transfer.')
    evaluate(c,p,check_effects=True)
    if not c.valid:raise ValueError('Transfer blocked by current requirements: '+'; '.join(c.warnings))
    from .exports import quantized_map,PPQ
    from .midi_placement import place_midi_map
    q=evaluate(quantized_map(c),p,check_manual=False)
    if not q.valid:raise ValueError('MIDI rounding violates a required timing window: '+'; '.join(q.warnings))
    output,placement=place_midi_map(p,q,target,PPQ)
    markers=[{'id':m.id,'name':m.label,'file_frame':m.frame,'source_frame':m.frame+p.source_start,
              'source_timecode':p.timecode(m.frame)} for m in sorted(p.markers,key=lambda m:m.frame) if m.frame>=p.cue_start]
    return {'target':target,'target_name':DAWS[target],'project_title':p.title,
        'midi_file':'tempo_map.mid','midi_format':0,'cue_source_timecode':p.timecode(p.cue_start),
        'source_start_timecode':p.timecode(0),'frame_rate':f'{p.rate.numerator}/{p.rate.denominator}',
        'drop_frame':p.rate.drop,'tempo_event_count':len(output.segments),'meter_event_count':len(output.meters),
        'midi_placement':placement,'midi_start_timecode':placement['midi_start_timecode'],
        'markers':markers,'excluded_before_cue':sum(m.frame<p.cue_start for m in p.markers),
        'native_time_lock_applied':False,'host_import_verified':False,
        'file_validation':'Exact map and rounded MIDI grid satisfy the current requirements; exported bytes are checked separately.',
        'native_status':'No direct connection. MIDI cannot select a receiving DAW’s native marker timebase.',
        'origin':('MIDI starts at picture start; the lead-in to the cue is already included.' if target=='protools'
                  else 'MIDI beat zero belongs at the cue source timecode, not automatically at session start.')}


def instructions(target):
    if target=='cubase':return [
        'Use a saved project copy. Match frame rate and set the left locator to the cue source timecode shown above.',
        'Enable Import Markers and Import to Left Locator. Disable Ignore Master Track Events on Merge, so the incoming tempo map is used.',
        'Import tempo_map.mid into the existing project. Enable its tempo track.',
        'Set the marker track to Linear timebase before subsequent tempo edits. Check every marker against the table below.']
    if target=='logic':return [
        'Open tempo_map.mid as a new Logic project to include its global tempo, meter and marker data. Importing or dragging into an existing project can behave differently.',
        'Match frame rate and align MIDI beat zero to the cue source timecode. Check the first and last picture markers before moving data into an existing scoring project.',
        'Select the markers in the Marker List, then Options > Lock SMPTE Position. Confirm their absolute times remain fixed after a test tempo change in a saved copy.']
    if target=='protools':return [
        'Use a saved test session. Match the frame rate. Place the video first frame at the picture-start timecode shown above.',
        'Use File > Import > MIDI with tempo_map.mid and enable Import Tempo Map From MIDI File. Choose Session Start when session start matches picture start. This file already includes the picture lead-in; do not add the cue offset again.',
        'If session start differs from picture start, align the entire imported conductor map and its markers to picture start and check the cue and first/last hits. Moving a MIDI clip alone may not place the conductor rulers.',
        'Some documented Pro Tools versions import MIDI markers only into sessions with no existing markers. Check marker count and names; do not delete existing session markers to force an import.',
        'Set the intended picture markers to Absolute reference and verify their times. This package does not apply that native setting. Confirm with a test tempo change before relying on the transfer.']
    return ['Import tempo_map.mid with tempo, meter and markers enabled.',
        'Place MIDI beat zero at the cue source timecode and match the frame rate.',
        'Use the receiving application’s absolute-time marker setting and compare its marker times with this checklist.']


def transfer_html(plan):
    target=plan['target'];esc=lambda value:escape(str(value))
    placement=plan['midi_placement']
    rate=f"{float(F(plan['frame_rate'])):.3f}".rstrip('0').rstrip('.')
    lead_note=(f"<br><b>Included picture lead-in:</b> {float(F(placement['lead_in_seconds_exact'])):.6f} seconds · "
              f"cue starts at {esc(plan['cue_source_timecode'])}, MIDI bar {placement['cue_bar']}. "
              'Lead-in bars affect receiving bar numbers; Film Cue cue bar 1 starts there.' if target=='protools' else '')
    steps=''.join('<li>'+esc(step)+'</li>' for step in instructions(target))
    rows=''.join(f'<tr><td>{esc(m["name"])}</td><td>{esc(m["source_timecode"])}</td><td>{m["source_frame"]}</td></tr>' for m in plan['markers'])
    sources=[]
    if target in SOURCES:
        title,url=SOURCES[target];sources.append(f'<a href="{escape(url,quote=True)}">{esc(title)}</a>')
    if target=='logic':sources.append('<a href="https://support.apple.com/en-bh/guide/logicpro/lgcp09f1e34f/mac">Apple marker time locking</a>')
    if target=='cubase':sources.append('<a href="https://www.steinberg.help/r/cubase-pro/cubasescore/15.0/en/cubase_nuendo_score_editor/topics/inputting_notes/inputting_markers_t.html">Steinberg Linear marker timebase</a>')
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Film Cue — {esc(plan['target_name'])} transfer</title><style>
body{{font:16px/1.5 system-ui,sans-serif;max-width:940px;padding:24px;margin:auto;color:#183344}}h1{{font-size:29px}}
.note{{padding:16px;background:#eef5f7;border-left:4px solid #337d82}}table{{border-collapse:collapse;width:100%}}td,th{{padding:9px;border:1px solid #c4d3da;text-align:left}}li{{margin:12px 0}}code{{overflow-wrap:anywhere}}
</style><h1>{esc(plan['target_name'])} transfer</h1><p>{esc(plan['project_title'])}</p>
<div class="note"><b>One file:</b> tempo_map.mid contains tempo, meter and hit markers together.<br>
<b>MIDI beat zero / import position:</b> {esc(plan['midi_start_timecode'])}{lead_note}<br><b>Picture rate:</b> {rate} fps · {'drop-frame' if plan['drop_frame'] else 'non-drop-frame'}<br>
{plan['tempo_event_count']} tempo events · {plan['meter_event_count']} meter events · {len(plan['markers'])} exported markers.</div>
<ol>{steps}</ol><p><b>Verification status:</b> File generation is checked in Film Cue. Import into your installed DAW and native marker time locking have not been verified. A successful MIDI-file check does not establish host acceptance.</p>
<p>{plan['excluded_before_cue']} hits before cue start are omitted from MIDI and this checklist; they remain in the spotting sidecars.</p>
<h2>Expected picture times</h2><table><thead><tr><th>Hit</th><th>Source timecode</th><th>Source frame</th></tr></thead><tbody>{rows}</tbody></table>
<h2>Check the return</h2><p>Export the cue’s tempo/meter map from your DAW starting at its cue beat zero. In Film Cue choose <b>Import MIDI map…</b>, inspect the preview, then apply it. This imports the musical clock only; it cannot replace or move the original picture hits. Existing requirements remain enforced.</p>
<p>MIDI SHA-256: <code>{esc(plan.get('midi_sha256','File has not yet been exported.'))}</code></p>
<p>{' · '.join(sources)}</p><p>Guidance checked November 15, 2026. Receiving-app behavior varies by version; Pro Tools reference above documents an older version.</p></html>'''


def write_transfer_files(project,candidate,folder,report,target):
    plan=transfer_plan(project,candidate,target)
    plan['midi_sha256']=hashlib.sha256((folder/'tempo_map.mid').read_bytes()).hexdigest()
    plan['file_validation']='Exported MIDI bytes were read back and checked by Film Cue.'
    (folder/'DAW_TRANSFER.json').write_text(json.dumps(plan,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'DAW_TRANSFER.html').write_text(transfer_html(plan),encoding='utf-8')
    report['transfer_guide']='DAW_TRANSFER.html';report['transfer_manifest']='DAW_TRANSFER.json'
