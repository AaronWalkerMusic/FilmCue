# Film Cue architecture

Film Cue is a Python/PySide6 desktop application. Picture frames remain the
authority for spotting; musical maps and exports are derived from that frame-based
project state.

```text
run_filmcue.py
    -> filmcue.app.MainWindow
        -> project model and storage
        -> frame/media inspection and picture UI
        -> timing solver and musical constraints
        -> workbench, transport, click, overlays
        -> reports, MIDI, DAW transfer and return preview
```

## Entry and composition

- `run_filmcue.py` calls `filmcue.app.main`.
- `filmcue/app.py` composes the main window from focused UI mixins and owns
  background jobs.
- `filmcue/model.py` defines the project, markers, constraints, effects, musical
  positions, and click settings.
- `filmcue/storage.py` is the project serialization boundary. Schema changes need
  round-trip and older-project tests.

## Picture and frame authority

- `filmcue/timing.py` represents exact rational frame rates.
- `filmcue/media.py` indexes media timestamps and provides exact frame access.
- `filmcue/picture_ui.py`, `widgets.py`, and `transport.py` present picture and
  transport state.
- `filmcue/overlays.py` and `visual_timing.py` compute and render punches and
  streamers from source-frame timing.
- `filmcue/scrub.py` handles short source-audio scrubs.

Private or copyrighted media must never enter the repository. Tests use locally
generated synthetic fixtures.

## Musical map engine

- `filmcue/solver.py` represents candidates, evaluates hit error, and runs the
  base search.
- `filmcue/constrained.py` applies manual rules, hard positions, effects, and
  meter-aware search.
- `filmcue/alignment.py` searches bounded bridges for meter and tempo alignment.
- `filmcue/manual.py` validates authored overrides and describes conflicts.
- `filmcue/presentation.py` turns constraints and conflicts into composer-facing
  explanations.

Timing math should use exact rational values until a file format or UI requires a
bounded conversion. Never silently relax a hard musical requirement.

## Audition and visual feedback

- `filmcue/workbench.py` displays tempo, meter, and hit lanes and manages temporary
  map audition.
- `filmcue/clicks.py` identifies musical pulses.
- `filmcue/click_audio.py` renders sample-positioned guide-click PCM.
- `filmcue/mood.py` and `mood_ui.py` render deterministic narrative color state.

## Export and DAW boundaries

- `filmcue/exports.py` writes spotting and MIDI bundles atomically.
- `filmcue/midi_placement.py` places a quantized tempo map at the destination
  origin.
- `filmcue/daw_transfer.py` creates destination-specific plans and instructions.
- `filmcue/daw_handoff.py` contains Cubase-specific handoff copy.
- `filmcue/midi_import.py` validates, previews, and applies a returned MIDI map.
- `filmcue/reporting.py` renders composer-facing reports.

MIDI can carry tempo, meter, and markers, but it cannot prove the receiving DAW's
native time-reference settings. Keep file verification and real host acceptance
separate in code, tests, and documentation.

## Safety boundaries

- Export to a staging directory, validate, then publish the completed folder.
- Work on copies of saved projects and reject ambiguous origin transformations.
- Keep package/signing/release operations outside ordinary contributor changes.
- Preserve third-party notices and review any new dependency before merging.

