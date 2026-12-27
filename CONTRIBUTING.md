# Contributing to Film Cue

Film Cue is timing software. A change that looks small can move a musical event,
alter a saved project, or create a misleading DAW handoff. Keep contributions
narrow, reproducible, and understandable to a composer.

## Before opening an issue

Describe one concrete cue example:

- operating system and Film Cue source version
- DAW or destination, if any
- frame rate and drop/non-drop interpretation
- picture start and cue start
- relevant hit frame or timecode
- current result and expected result
- what must remain unchanged

Remove client names, personal paths, account details, and private media. Prefer a
small synthetic project that can be generated in a test.

## Making a change

1. Create a branch from the current default branch.
2. Build the pinned environment in `BUILD.md`.
3. Run the existing tests and record the baseline.
4. Find the existing behavior and add a focused regression test.
5. Make the smallest code change that satisfies the example.
6. Run the focused test, the full suite, and `tools/check_repo_safety.py`.
7. Explain the musical result in plain language in the pull request.

For sync changes, include cue zero and a cue that starts after picture, plus a
fractional frame rate such as 24000/1001. Verify the first intended musical event
after MIDI export. For persistence changes, work on copies and verify save, reopen,
and compatibility behavior.

## AI-assisted work

AI tools may help propose, explain, or test a patch. The submitting contributor
still owns the result. In the pull request:

- disclose material AI assistance
- describe the example and acceptance check in your own words
- inspect every changed line and generated file
- do not upload private footage, scores, sessions, cue projects, paths, credentials,
  signing files, or unreleased binaries to an AI service
- do not claim DAW, audio, hardware, or platform testing that was not performed

## Dependencies and licensing

Do not add a dependency casually. Explain why existing code cannot do the job,
the exact package and version, its license, distribution impact, and a removal
path. Preserve all copyright, license, and attribution notices.

By contributing, you agree that your contribution is provided under the
repository's `GPL-3.0-only` license. Do not submit code or assets you cannot license
on those terms.

## Pull-request completion

A pull request should include:

- the concrete musical example
- changed behavior and intentionally unchanged behavior
- tests added and exact commands run
- failures, skips, and checks not performed
- compatibility or migration impact
- dependency/license impact
- a short demonstration another composer can repeat

Maintainers control signing, version tags, official builds, and publication.

