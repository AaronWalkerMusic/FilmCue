# Source dependencies

Film Cue's project code is newly authored for this local project. The original owner specification is preserved unchanged.

Film Cue uses Python (PSF license), PySide6/Qt (open-source LGPL/GPL
components), Shiboken, PyAV (BSD-3-Clause), Mido (MIT), and the PyInstaller
bootloader (GPL with its distribution exception). PyAV and Qt multimedia builds
may depend on separately licensed FFmpeg libraries. Exact development versions
are pinned in `requirements-lock.txt`; the macOS development set is pinned in
`mac/requirements-macos.txt`.

The source repository does not vendor those packages or their binaries. Each
dependency retains its own copyright, license, notices, and exceptions. Installed
distributions provide their complete license texts. Any binary distribution must
preserve those texts and independently review the exact bundled components,
native libraries, source correspondence, and build configuration.

Synthetic demo images, frame labels, reference tone, and guide clicks can be
generated locally by `tools/make_demo.py` and `tools/make_clicks.py`. Generated
media and cue projects are excluded from Git. No third-party footage, music,
actors, voices, or private scenes are included. No remote analysis API is used.
