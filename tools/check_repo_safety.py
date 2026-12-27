"""Fail if the tracked repository contains private or release-only material."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN_SUFFIXES = {
    ".aif", ".aiff", ".cer", ".crt", ".dll", ".dmg", ".exe", ".filmcue",
    ".flac", ".key", ".m4v", ".mov", ".mp3", ".mp4", ".msi", ".mxf",
    ".p12", ".pem", ".pfx", ".pkg", ".pyd", ".snk", ".wav", ".zip",
}
FORBIDDEN_PARTS = {".venv", ".pytest_cache", "__pycache__", "build", "dist", "evidence", "releases"}
TEXT_SUFFIXES = {".md", ".py", ".txt", ".json", ".yml", ".yaml", ".ini"}
PRIVATE_TEXT = (
    re.compile(r"(?i)[a-z]:\\users\\[^\\\s]+"),
    re.compile(r"/(?:users|home)/[^/\s]+"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bgh[opusr]_[A-Za-z0-9_]{20,}\b"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}\b"),
)


def tracked_files() -> list[Path]:
    result = subprocess.run(
        ["git", "-C", str(ROOT), "ls-files", "-z"],
        check=True,
        capture_output=True,
    )
    return [ROOT / item.decode("utf-8") for item in result.stdout.split(b"\0") if item]


def findings(paths: list[Path]) -> list[str]:
    problems: list[str] = []
    for path in paths:
        relative = path.relative_to(ROOT)
        if path.suffix.lower() in FORBIDDEN_SUFFIXES:
            problems.append(f"forbidden tracked file type: {relative}")
        if FORBIDDEN_PARTS.intersection(relative.parts):
            problems.append(f"forbidden tracked directory: {relative}")
        if path.suffix.lower() not in TEXT_SUFFIXES or not path.is_file():
            continue
        text = path.read_text("utf-8", errors="replace")
        for pattern in PRIVATE_TEXT:
            if pattern.search(text):
                problems.append(f"private path or secret pattern: {relative}")
                break
    return sorted(set(problems))


def main() -> int:
    paths = tracked_files()
    problems = findings(paths)
    if problems:
        print("Repository safety check failed:")
        for problem in problems:
            print(f"- {problem}")
        return 1
    print(f"Repository safety check passed for {len(paths)} tracked files.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

