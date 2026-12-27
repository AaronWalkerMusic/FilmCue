"""Locate read-only demo and click assets in source, Windows, or macOS bundles."""
from pathlib import Path
import sys


def resource_root(module_file, *, frozen=None, executable=None, bundle_root=None):
    frozen = getattr(sys, 'frozen', False) if frozen is None else frozen
    if not frozen:
        return Path(module_file).resolve().parents[1]
    binary = Path(executable or sys.executable).resolve()
    bundle_root = bundle_root or getattr(sys, '_MEIPASS', None)
    candidates = []
    if binary.parent.name == 'MacOS' and binary.parent.parent.name == 'Contents':
        candidates.append(binary.parent.parent / 'Resources')
    candidates.append(binary.parent)
    if bundle_root:
        candidates.append(Path(bundle_root))
    return next((p for p in candidates if (p / 'demo').is_dir()), candidates[0])
