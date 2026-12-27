# Film Cue — start developing on your Mac

These instructions are for the separately prepared Mac developer ZIP. For a
GitHub clone, follow the macOS setup in the repository's `BUILD.md`.

This is Film Cue source, its original demo, and Mac setup/build tools. It is
prepared from the Windows project; it is **not a tested Mac application binary**.
Your first local run supplies the missing Mac validation.

## Get going

1. Use **macOS 14 or newer**, on Apple Silicon or Intel. Install standard
   **Python 3.14** from [python.org](https://www.python.org/downloads/macos/).
   The universal2 installer supports both chips. Python 3.12–3.15 are accepted;
   use a normal build, not the optional free-threaded build. Complete Python's
   bundled **Install Certificates.command** if the installer asks you to.
2. Copy this ZIP to your laptop and extract it into a writable folder. Open
   Terminal, type `cd `, drag the extracted **FilmCue-Mac-Developer** folder
   into Terminal, and press Return.
3. Run:

   ```bash
   bash "Setup Mac.command"
   bash "Run Film Cue.command"
   ```

Setup downloads the pinned Mac wheels from PyPI, checks their hashes, and
installs them only in this folder's **.venv-mac**. Internet access is needed.
It does not alter Apple's Python, require Homebrew, install Xcode, or request
an Apple Developer membership. Full Xcode is not needed to run the source.
If Apple requests Command Line Tools during app building, install them through
Apple's prompt and accept the terms yourself. No security settings need changing.

## Check and build

```bash
bash "Check Mac.command"
.venv-mac/bin/python mac/manage.py test
bash "Build Mac App.command"
```

The quick check imports Qt widgets/multimedia, decodes the demo's first video
frame and reads the click WAV files, without playback or a visible window.
The tests run offscreen. The build creates **Film Cue.app** in a new dated
folder under **mac-builds** and keeps its build log and source-hash receipt.
It builds for the architecture of the Python you run; it does not claim a
universal app. The app is a local developer build, not Developer-ID signed or
notarized for public distribution. Signing/distribution is a separate later task.

## Continue development

Open the extracted folder in your editor. Application code is in **filmcue/**;
tests are in **tests/** and **reviews/**. The entry point is **run_filmcue.py**.
Mac startup/resource handling is in **filmcue/paths.py**. Dependency pins and
upstream wheel evidence are in **mac/**. The same project and MIDI formats are
used on Windows and Mac; relink your own movie with Open video if its path differs.

The updated source includes **File → Export Cubase MIDI package…**. Its package
contains tempo_map.mid and a cue-specific IMPORT_INTO_CUBASE.html guide. Cubase
must use a Linear marker track to keep picture times fixed after tempo edits.
The one-click native Pro Tools/Logic/Cubase connections are not implemented.

Try the Arrival demo, then check video playback, Guide click, a streamer/punch
preview and a MIDI export. Keep the guide-click audibility and native DAW import
results separate from automated tests. No Logic, Cubase or Pro Tools integration
is claimed by a successful Mac setup. Do not enable TalkBack.

The kit deliberately excludes Windows executables, virtual environments,
certificates, owner films/projects, signing material, and private export history.
**HANDOFF_MANIFEST.json** binds the delivered source and demo files. First setup
checks it before creating the environment; edit the source after setup.

Reference documentation: [Python on macOS](https://docs.python.org/3/using/mac.html),
[PyInstaller Mac builds](https://pyinstaller.org/en/stable/usage.html#building-mac-os-x-app-bundles).
