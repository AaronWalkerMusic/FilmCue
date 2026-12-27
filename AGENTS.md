# Film Cue contributor guide for AI assistants

Film Cue helps composers spot events against picture, fit musical time to those events, and move the result into a scoring session. Treat sync and saved work as the first priorities.

## Start with a musical example

1. Read README.md, CONTRIBUTING.md and BUILD.md when present. Check the source version against the build guide. Tell the composer if they differ.
2. Ask what they do now, what they want to hear or see instead, and what must stay the same. Use a concrete example with a frame rate, cue start, and expected result where relevant.
3. Find the existing behavior and its tests. Explain the smallest change in plain language before editing. Keep unrelated changes out of the patch.

## Find your way around

- Start at run_filmcue.py. The application code lives under filmcue/.
- For cue timing and tempo fitting, inspect timing.py, solver.py, constrained.py and alignment.py.
- For picture, punches and streamers, inspect media.py, overlays.py and visual_timing.py.
- For clicks and transport, inspect clicks.py, click_audio.py and transport.py.
- For MIDI and DAW handoff, inspect exports.py, midi_placement.py and daw_handoff.py.
- For project compatibility, inspect model.py and storage.py. Work on copies of saved projects.

## Work and check

Use a separate branch and an isolated Python environment. Install the pinned requirements from requirements-lock.txt. Run python -m pytest -q before and after editing, then launch python run_filmcue.py --demo when the demo is available. Report skipped tests, pre-existing failures and any steps you could not run.

Add a small repeatable test for the requested behavior. For a sync change, test a cue at zero and a cue starting after picture, including fractional frame rates. Verify the first musical event against the intended frame after export. For example, at 24 fps a cue starting at 00:00:03:17 starts 89 frames after picture zero. Preserve that offset exactly once in a picture-aligned export. Distinguish file inspection from a real DAW import test.

Use synthetic fixtures or material expressly cleared for sharing. Keep private film clips, scores, project files, personal paths, credentials, signing files, installers and generated build folders out of commits. Preserve copyright and license notices. Flag new dependencies for review.

Finish with a plain-language explanation, changed files, test results and a short demonstration the composer can try. Prepare a proposed patch for review. Leave publication, signing and official releases to the maintainer.

## Repository safety

Run `python tools/check_repo_safety.py` before proposing a commit. Media and cue
projects are generated locally and ignored by Git. Do not force-add them. Do not
create tags, releases, repository visibility changes, or dependency upgrades as a
side effect of an application patch. Source version 0.7.2 is a private staging
snapshot until the maintainer explicitly authorizes publication.
