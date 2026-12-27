# Build and test Film Cue 0.7.2 source

The application source in this repository reports version `0.7.2`. This guide
supersedes the older 0.6.2 developer-handoff heading that accompanied the
preserved private preview. It does not authorize publication or packaging an
official release.

## Windows development environment

Verified baseline: Windows 11 x64 and CPython 3.14.5.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
.venv\Scripts\python.exe -m pip check
```

The lock file includes the runtime, test, and private-preview packaging tools.
Work inside the repository environment; do not replace shared SDKs or system
libraries.

## Generate local synthetic fixtures

No media or cue-project fixtures are tracked. Install FFmpeg on `PATH`, then run:

```powershell
.venv\Scripts\python.exe tools\make_demo.py
.venv\Scripts\python.exe tools\make_clicks.py
.venv\Scripts\python.exe tools\make_visual_demo.py
.venv\Scripts\python.exe tools\make_manual_demo.py
```

Run the generators in a fresh clone. Keep your own work outside `demo/` because
the generator can rewrite demo files. `demo/PROVENANCE.md` records the original
fixtures and their historical hashes. Generated files can differ with FFmpeg,
fonts, or saved project IDs. Use the tests to verify frame and timing behavior.

## Test

```powershell
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe tools\check_repo_safety.py
```

GUI tests use Qt's offscreen platform in the test suite. Report every failure,
skip, and unavailable hardware/DAW check. File inspection is not a real DAW import
test, and silent audio-device checks do not prove audible sync.

Two macOS handoff-assembly tests skip in an ordinary clone because the independent
maintainer review snapshot is intentionally not published in the source
repository. The private-preview packaging assembly test also skips when no local
`dist/FilmCue` exists. The portable macOS dependency and resource-path tests still
run.

## Run from source

```powershell
.venv\Scripts\python.exe run_filmcue.py --demo
```

Without generated fixtures, run `run_filmcue.py` and open your own local media.
Keep all local projects and media outside commits.

## macOS developer handoff

On macOS 14 or later with standard CPython 3.14, run these commands from the
root of the clone. The pinned Mac environment targets Intel and Apple Silicon.
This repository setup has yet to be verified on macOS.

```bash
python3.14 -m venv .venv-mac
.venv-mac/bin/python -m pip install --only-binary=:all: --require-hashes -r mac/requirements-macos.txt
.venv-mac/bin/python -m pip check
.venv-mac/bin/python run_filmcue.py
```

The fixture generator currently uses Windows fonts. To run the full source suite
on a Mac, transfer the locally generated synthetic `demo/` files from a Windows
checkout outside Git, then run `.venv-mac/bin/python -m pytest -q -rs`.
`mac/START_ON_MAC.md` describes the separate maintainer handoff ZIP.

## Preview packaging

To build an unsigned local Windows preview in this checkout after the fixture
steps above, run:

```powershell
.venv\Scripts\python.exe tools\package_preview.py --build-only --version 0.7.2
.venv\Scripts\python.exe -m pytest -q tests\test_packaging.py
```

The output is `dist/FilmCue/FilmCue.exe`. The Windows freeze step and macOS
handoff ZIP builder also depend on material held in the maintainer's separate
release workspace. Keep generated packages, signing material, and bundled
third-party binaries out of commits. Review the exact dependencies and source
obligations before distributing any build.

