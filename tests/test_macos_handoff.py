from pathlib import Path
import hashlib
import importlib.util
import json
import zipfile
import shutil
import pytest
from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.tags import cpython_tags, compatible_tags, mac_platforms
from packaging.utils import canonicalize_name, parse_wheel_filename


ROOT = Path(__file__).resolve().parents[1]
REVIEW_ROOT = ROOT / 'reviews' if (ROOT / 'reviews/fixtures').exists() else ROOT.parent / 'review_snapshot'
requires_review_snapshot = pytest.mark.skipif(
    not (REVIEW_ROOT / 'fixtures').is_dir(),
    reason='maintainer review snapshot is not included in the source repository',
)


def test_resource_root_supports_source_windows_and_mac_app(tmp_path):
    from filmcue.paths import resource_root
    source = tmp_path / 'source'
    (source / 'demo').mkdir(parents=True)
    assert resource_root(source / 'filmcue/app.py', frozen=False) == source
    windows = tmp_path / 'Windows preview'
    (windows / 'demo').mkdir(parents=True)
    assert resource_root(source / 'filmcue/app.py', frozen=True, executable=windows / 'FilmCue.exe') == windows
    app = tmp_path / 'Film Cue.app/Contents'
    (app / 'Resources/demo').mkdir(parents=True)
    assert resource_root(source / 'filmcue/app.py', frozen=True, executable=app / 'MacOS/Film Cue', bundle_root=app / 'Frameworks') == app / 'Resources'


@requires_review_snapshot
def test_mac_handoff_is_complete_portable_and_preserves_executable_bits(tmp_path):
    tool = ROOT / 'tools/package_macos_handoff.py'
    assert tool.exists(), 'Mac handoff builder is missing'
    spec = importlib.util.spec_from_file_location('package_macos_handoff', tool)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    dest = tmp_path / 'Laptop transfer with spaces/FilmCue-Mac-Developer.zip'
    module.build_handoff(ROOT, dest)
    with zipfile.ZipFile(dest) as archive:
        names = archive.namelist()
        prefix = 'FilmCue-Mac-Developer/'
        assert prefix + 'START_ON_MAC.md' in names
        assert prefix + 'filmcue/app.py' in names
        assert prefix + 'demo/The Arrival.filmcue' in names
        assert prefix + 'mac/requirements-macos.txt' in names
        assert prefix + 'mac/dependency-evidence.json' in names
        assert prefix + 'tools/build_macos.py' in names
        assert prefix + 'reviews/fixtures/review_offset_audio_2997.mov' in names
        assert prefix + 'reviews/fixtures/review_offset_audio_2997.json' in names
        for name in names:
            assert not any(part in name.split('/') for part in ('.venv', '.venv-mac', '__pycache__', 'public-release', 'releases', 'evidence'))
            assert not name.endswith(('.exe', '.dll', '.pyc', '.pyd'))
        for name in ('Setup Mac.command', 'Run Film Cue.command', 'Build Mac App.command', 'Check Mac.command'):
            item = archive.getinfo(prefix + name)
            assert (item.external_attr >> 16) & 0o111
            data = archive.read(item)
            assert data.startswith(b'#!/bin/bash\n') and b'\r' not in data
        manifest = json.loads(archive.read(prefix + 'HANDOFF_MANIFEST.json'))
        assert {prefix + name for name in manifest['files']} == set(names) - {prefix + 'HANDOFF_MANIFEST.json'}
        for name, digest in manifest['files'].items():
            assert hashlib.sha256(archive.read(prefix + name)).hexdigest() == digest
        assert manifest['mac_runtime_tested'] is False


@requires_review_snapshot
def test_handoff_can_be_rebuilt_from_frozen_source_with_adjacent_review_snapshot(tmp_path):
    tool = ROOT / 'tools/package_macos_handoff.py'
    spec = importlib.util.spec_from_file_location('package_macos_frozen', tool)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    source = tmp_path / 'release/source'
    for name in ['filmcue', 'mac', 'demo', 'tools']:
        shutil.copytree(ROOT / name, source / name, ignore=shutil.ignore_patterns('__pycache__'))
    for name in ['run_filmcue.py', 'pytest.ini', 'THIRD_PARTY_NOTICES.md', 'LICENSE.txt']:
        shutil.copy2(ROOT / name, source / name)
    review_root = REVIEW_ROOT
    shutil.copytree(review_root / 'fixtures', source.parent / 'review_snapshot/fixtures')
    shutil.copy2(review_root / 'test_overlay_review.py', source.parent / 'review_snapshot/test_overlay_review.py')
    output = tmp_path / 'from-frozen.zip'
    module.build_handoff(source, output)
    with zipfile.ZipFile(output) as archive:
        assert 'FilmCue-Mac-Developer/reviews/fixtures/review_offset_audio_2997.mov' in archive.namelist()
        assert 'FilmCue-Mac-Developer/reviews/test_overlay_review.py' in archive.namelist()


@pytest.mark.parametrize('architecture', ['arm64', 'x86_64'])
@pytest.mark.parametrize('version', [(3, 12), (3, 13), (3, 14), (3, 15)])
def test_pinned_mac_dependencies_have_compatible_wheels_and_complete_dependencies(architecture, version):
    packages = json.loads((ROOT / 'mac/dependency-evidence.json').read_text('utf-8'))['packages']
    pinned = {canonicalize_name(p['name']): p for p in packages}
    platforms = list(mac_platforms((14, 0), architecture))
    interpreter = 'cp' + ''.join(map(str, version))
    tags = set(cpython_tags(version, abis=[interpreter], platforms=platforms))
    tags.update(compatible_tags(version, interpreter, platforms))
    environment = {**default_environment(), 'sys_platform': 'darwin', 'platform_system': 'Darwin',
        'os_name': 'posix', 'platform_machine': architecture, 'python_version': '.'.join(map(str, version)),
        'python_full_version': '.'.join(map(str, version)) + '.0', 'extra': ''}
    for package in packages:
        assert any(parse_wheel_filename(w['filename'])[3] & tags for w in package['wheels']), package['name']
        for dependency in package['requires_dist'] or []:
            requirement = Requirement(dependency)
            if requirement.marker and not requirement.marker.evaluate(environment):
                continue
            name = canonicalize_name(requirement.name)
            assert name in pinned, (package['name'], dependency)
            assert pinned[name]['version'] in requirement.specifier, (package['name'], dependency)
