# Build and test Film Cue 0.7.2 source

The application source in this repository reports version `0.7.2`. This guide
supersedes the older 0.6.2 developer-handoff heading that accompanied the
preserved private preview. It does not authorize publication or packaging an
official release.

## Windows development environment

Verified baseline: Windows 11 x64 and CPython 3.14.5.

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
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

The generators refuse to overwrite existing examples. Fixture origin and expected
hashes are documented in `demo/PROVENANCE.md`. Do not substitute copyrighted or
private footage in a pull request.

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

Read `mac/START_ON_MAC.md` and use `mac/requirements-macos.txt`. Do not install the
Windows lock file on macOS. The preserved Mac handoff targets macOS 14 or later,
but a current native Mac execution is still required before claiming support.

## Preview packaging

`tools/package_preview.py` and the macOS handoff tools are retained for source
reproducibility. They are maintainer-only release paths. Never commit generated
executables, installers, archives, signing material, or bundled third-party
binaries. A package needs a new version, dependency-license review, independent
verification, and explicit release authorization.

