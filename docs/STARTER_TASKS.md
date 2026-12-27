# Starter tasks

These tasks are intentionally bounded. Open an issue before coding so the example
and acceptance check are agreed.

## 1. Source-only test mode

Create a clear pytest marker or small runner for tests that do not require local
generated media. The default full suite must remain unchanged when fixtures exist.

Acceptance:

- a fresh clone can run the source-only command without media files
- the command reports exactly which media-dependent checks were omitted
- the existing full suite still runs after fixture generation

Useful files: `pytest.ini`, `tests/test_media.py`, `tests/test_gui.py`,
`tests/test_overlays.py`, `tests/test_visual_beats.py`.

## 2. Contributor fixture preflight

Add a read-only command that explains which synthetic fixture files are absent and
which generator creates each one. It must not download content or overwrite files.

Acceptance:

- empty, partial, and complete `demo/` directories have focused tests
- output names only local synthetic fixtures
- no absolute user paths appear

Useful files: `tools/make_demo.py`, `tools/make_clicks.py`, `demo/PROVENANCE.md`.

## 3. Frame-to-musical-position example tests

Add small parameterized examples that a composer can read: 24 fps, 24000/1001,
cue zero, and a cue starting after picture. Do not change the solver.

Acceptance:

- each case states the frame, expected picture time, and expected musical target
- exact rational math is used in assertions
- the test names explain the musical scenario

Useful files: `filmcue/timing.py`, `filmcue/solver.py`,
`tests/test_picture_origin_export.py`.

## 4. Project-schema compatibility table

Document the supported saved-project schema fields and connect each migration rule
to an existing round-trip test. Add tests only where a real gap exists.

Acceptance:

- no private project file is committed
- examples are built in memory or under pytest's temporary directory
- current save/reopen behavior remains byte-safe on failed validation

Useful files: `filmcue/model.py`, `filmcue/storage.py`,
`tests/test_storage_exports.py`.

## 5. DAW handoff terminology audit

Review user-facing text for places that might confuse MIDI file verification with
native DAW acceptance. This is a documentation/test task, not a new DAW adapter.

Acceptance:

- every changed phrase has a test or a concrete before/after example
- no unsupported Pro Tools, Cubase, or Logic claim is introduced
- picture origin, cue start, and native marker reference remain distinct

Useful files: `filmcue/daw_transfer.py`, `filmcue/reporting.py`,
`tests/test_daw_transfer.py`.

