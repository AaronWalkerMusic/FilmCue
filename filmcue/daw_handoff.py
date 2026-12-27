"""Receiving-DAW guidance; never pretend an SMF event applies native time locks."""
from html import escape


def cubase_handoff(p, rows):
    active = [row for row in rows if row['frame'] >= p.cue_start]
    return {'guide': 'IMPORT_INTO_CUBASE.html', 'marker_count': len(active),
        'import_timecode': p.timecode(p.cue_start), 'marker_track_timebase': 'Linear',
        'native_time_lock_applied': False, 'host_import_tested': False,
        'preferences': {'Import Markers': True, 'Import to Left Locator': True,
                        'Ignore Master Track Events on Merge': False, 'Destination': 'MIDI Tracks'}}


def write_cubase_guide(p, rows, folder, report):
    info = report['daw_handoff']
    origin = escape(info['import_timecode'])
    rate = f'{p.rate.numerator / p.rate.denominator:g}'
    frame_format = 'drop-frame' if p.rate.drop else 'non-drop-frame'
    table = ''.join(f'<tr><td>{escape(str(row["label"]))}</td><td>{escape(row["timecode"])}</td></tr>'
        for row in rows if row['frame'] >= p.cue_start)
    page = f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>Film Cue — import into Cubase</title><style>
body{{font:16px system-ui,sans-serif;line-height:1.5;max-width:850px;margin:36px;color:#182d38}}
h1{{font-size:28px}}li{{margin:12px 0}}table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #b8c9d3;padding:8px;text-align:left;overflow-wrap:anywhere}}
.note{{background:#fff1d9;padding:16px;border-left:4px solid #b66d00}}
</style></head><body><h1>Import this cue into Cubase</h1>
<p><b>{escape(p.title)}</b> · {info['marker_count']} markers · {rate} fps, {frame_format}.</p>
<p>Use <b>tempo_map.mid</b>. It already contains the tempo map, meter changes and
hit markers together. No conversion or separate marker MIDI is needed.</p>
<ol><li>Open the receiving Cubase project. Match its frame rate to <b>{rate} fps</b>
and its timecode display to <b>{frame_format}</b>. Set the left locator to
<b>{origin}</b>, the start of this cue. Use a timecode ruler to enter the position.</li>
<li>In Preferences → MIDI → MIDI File, set <b>Import Markers ON</b>,
<b>Import to Left Locator ON</b>, <b>Ignore Master Track Events on Merge OFF</b>,
and Destination to <b>MIDI Tracks</b>. Importing the map can change the project's
existing tempo/meter events; use a saved project copy if it already has music.</li>
<li>Choose File → Import → MIDI File and select <b>tempo_map.mid</b>.
If asked to create a new project, choose <b>No</b> to use the project and locator
you just set. Enable the project's tempo track to follow the imported map.</li>
<li>Set the imported <b>marker track to Linear timebase</b> using its timebase
control. If that control is hidden, expose Toggle time base in Track Controls
Settings. Check the marker timecodes below before changing any tempo.</li></ol>
<p class="note">Film Cue preserves picture-frame times. MIDI cannot set Cubase's
native marker-track timebase, so this file does not automatically lock the
imported markers. Set Linear before later tempo edits. This package has been
checked as a MIDI file; actual Cubase import remains to be verified.</p>
<h2>Check the imported picture times</h2><table><thead><tr><th>Marker</th>
<th>Source timecode</th></tr></thead><tbody>{table}</tbody></table>
<p>Markers before the cue start are excluded from MIDI and this checklist, but
remain in markers.csv, markers.json and the spotting report.</p>
<p>After setting Linear, a test tempo change in a saved project copy should move
the bars/beats while leaving these marker timecodes unchanged.</p>
<p>Reference: <a href="https://www.steinberg.help/r/cubase-pro/15.0/en/cubase_nuendo/topics/preferences/preferences_midi_midi_file_import_options_r.html">Cubase MIDI import options</a>;
<a href="https://www.steinberg.help/r/cubase-pro/cubasescore/15.0/en/cubase_nuendo_score_editor/topics/inputting_notes/inputting_markers_t.html">linear marker tracks</a>.</p>
</body></html>'''
    (folder / info['guide']).write_text(page, encoding='utf-8')
