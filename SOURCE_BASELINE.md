# Source baseline

- Snapshot: Film Cue 0.7.2 private preview source
- Application files: 35 Python files (`run_filmcue.py` and `filmcue/**/*.py`)
- Canonical tree digest: `ccef34f88f8218cb414cb518f212d8125b9f472b1dad2cd4a8b7b561d8ffbff5`

The digest is SHA-256 over UTF-8 lines sorted by repository-relative path. Each
line is `<lowercase file sha256><two spaces><forward-slash path>`, with `\n`
between lines and no trailing newline.

At repository preparation, all 35 application files matched the frozen 0.7.2
source and the current working source byte for byte. Repository-only documentation,
templates, safety checks, and the ordinary-clone test skip do not change this
application baseline.

This identity record does not convert the private preview into a public release.
Any application change must update the version and baseline as part of an
explicitly reviewed release process.
