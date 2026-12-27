# Film Cue

Film Cue is a desktop tool for composers who need to spot events against picture,
fit musical time to those events, audition tempo ideas, and hand a tempo map to a
DAW without losing the relationship to picture.

This repository contains the GPL-3.0-only Film Cue source. The current development
source is **0.7.2**. Windows installer downloads and their exact corresponding
source bundles are listed under [GitHub Releases](https://github.com/AaronWalkerMusic/FilmCue/releases).
Check the application version on the release before installing.

## What it does

- indexes constant-frame-rate picture and navigates by exact source frames
- records hits, streamers, punches, narrative notes, and timing tolerances
- proposes tempo and meter maps under hard musical constraints
- auditions and compares maps in a visual workbench
- exports spotting reports and Type 0 MIDI packages for DAW handoff
- previews a returned MIDI map before applying it to a copy of a project

Film Cue does not upload media or use a remote analysis service. Native DAW
acceptance still depends on the receiving application and must not be inferred
from MIDI-file inspection alone.

## Quick start on Windows

Use CPython 3.14 on Windows 11. Install FFmpeg and ensure `ffmpeg -version`
works in PowerShell before generating the demo.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.venv\Scripts\python.exe tools\make_demo.py
.venv\Scripts\python.exe tools\make_clicks.py
.venv\Scripts\python.exe tools\make_visual_demo.py
.venv\Scripts\python.exe tools\make_manual_demo.py
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe run_filmcue.py --demo
```

The demo builders create synthetic local fixtures. Media and `.filmcue` project
files are intentionally ignored by Git and must not be committed. See
[BUILD.md](BUILD.md) for Windows and macOS details.

## Contributing

Start with a real musical example: frame rate, picture start, cue start, the hit
or downbeat that matters, what happens now, and what you expect instead. Use only
synthetic or expressly shareable material. Never attach a client film, score,
session, private cue project, or personal path.

Read [CONTRIBUTING.md](CONTRIBUTING.md), [ARCHITECTURE.md](ARCHITECTURE.md), and
[AGENTS.md](AGENTS.md) before changing timing, persistence, export, or media code.
Small, tested patches are preferred. The starter queue is in
[docs/STARTER_TASKS.md](docs/STARTER_TASKS.md).

AI-assisted contributions are welcome when the contributor understands and
verifies the patch, discloses material AI assistance in the pull request, and
does not send private media or projects to an AI service.

## Release lineage

The source snapshots and release obligations are deliberately separated. See
[docs/RELEASE_LINEAGE.md](docs/RELEASE_LINEAGE.md) before creating a tag or
calling any snapshot a release.

## License

Film Cue's original application and installer source is licensed under
GNU GPL version 3 only (`GPL-3.0-only`). See [LICENSE.txt](LICENSE.txt) and
[COPYING.txt](COPYING.txt). Dependencies retain their own licenses and notices;
see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

