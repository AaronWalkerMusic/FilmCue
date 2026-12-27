from pathlib import Path
import pytest

def test_packaged_qt_does_not_shadow_windows_system_icu():
    # PyInstaller can resolve Qt's Windows ICU import to unrelated Poppler ICU on PATH.
    # Those symbols are version-suffixed and prevent QtCore from loading at all.
    bundle=Path(__file__).resolve().parents[1]/'dist'/'FilmCue'/'_internal'
    if not bundle.exists():pytest.skip('Run after packaging on Windows')
    assert not (bundle/'icuuc.dll').exists()
