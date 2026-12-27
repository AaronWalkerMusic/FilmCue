"""Build a private directory-mode Windows preview, then freeze it once.

Never edits an existing release. Run --build-only to stage the binary;
run --freeze-only after review to bind the already-built candidate.
"""
from pathlib import Path
import argparse,hashlib,json,shutil,subprocess,sys

ROOT=Path(__file__).resolve().parents[1]

def repair_system_icu_shadow(bundle):
    # Qt's Windows build uses the Windows system ICU ABI. PyInstaller's PATH scan
    # may accidentally collect Poppler's same-named, version-suffixed ICU instead.
    # Do not bundle/replace OS libraries: remove only this generated shadow copy.
    bundle=Path(bundle).resolve()
    shadow=(bundle/'_internal'/'icuuc.dll').resolve()
    if bundle not in shadow.parents:raise ValueError('Invalid bundle path')
    if shadow.exists():shadow.unlink()

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--build-only',action='store_true');parser.add_argument('--freeze-only',action='store_true');parser.add_argument('--version',default='0.6.0');args=parser.parse_args()
    target=ROOT/'releases'/('FilmCue-'+args.version)
    if target.exists():raise SystemExit('Release already exists; use a new candidate version. No bytes changed.')
    if not args.freeze_only:
        subprocess.run([sys.executable,'-m','PyInstaller','--noconfirm','--windowed','--onedir','--name','FilmCue','--distpath',str(ROOT/'dist'),'--workpath',str(ROOT/'build'),'--specpath',str(ROOT/'build'),'--exclude-module','PySide6.QtWebEngineCore','--exclude-module','PySide6.QtWebEngineWidgets','--exclude-module','PySide6.QtQml','--exclude-module','PySide6.QtQuick',str(ROOT/'run_filmcue.py')],cwd=ROOT,check=True)
        # Bind code bytes at build time; freeze refuses a stale executable.
        identity={str(p.relative_to(ROOT)).replace('\\','/'):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((ROOT/'filmcue').glob('*.py'))}
        identity['run_filmcue.py']=hashlib.sha256((ROOT/'run_filmcue.py').read_bytes()).hexdigest()
        (ROOT/'dist'/'BUILD_SOURCE_HASHES.json').write_text(json.dumps(identity,indent=2),encoding='utf-8')
        shutil.copytree(ROOT/'demo',ROOT/'dist'/'FilmCue'/'demo',dirs_exist_ok=True)
        repair_system_icu_shadow(ROOT/'dist'/'FilmCue')
    if args.build_only:return
    identity=json.loads((ROOT/'dist'/'BUILD_SOURCE_HASHES.json').read_text('utf-8'))
    for name,digest in identity.items():
        if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest:raise SystemExit('Source changed since build: '+name+'. Rebuild before freezing.')
    shutil.copytree(ROOT/'dist'/'FilmCue',target)
    if not (target/'demo').exists():shutil.copytree(ROOT/'demo',target/'demo')
    docs=['START_HERE.md','BUILD.md','TEST_REPORT.md','OWNER_SPEC.md','OWNER_ADDITION_STREAMERS_PUNCHES.md','PLAN.md','FEEDBACK_PLAN_2026-10-31.md','ADVANCED_MAPPING_PLAN_2026-10-31.md','MANUAL_OVERRIDES_PLAN_2026-10-31.md','MOOD_GLOW_PLAN_2026-10-31.md','requirements-lock.txt','THIRD_PARTY_NOTICES.md']
    docs.append('OUTPUT_FEEDBACK_FIX_2026-10-31.md')
    docs.append('REVIEW_FIXES_PLAN.md')
    docs.extend(name for name in ('USABILITY_0.6.3.md','USABILITY_PLAN_2026-11-14.md') if (ROOT/name).exists())
    docs.extend(name for name in ('PICTURE_0.6.4.md','PICTURE_PLAN_2026-11-14.md') if (ROOT/name).exists())
    docs.extend(name for name in ('TWO_COLORS_0.6.5.md','TWO_LAYER_PLAN_2026-11-14.md','FEATURE_COMPARISON_2026-11-14.html') if (ROOT/name).exists())
    docs.extend(name for name in ('WORKBENCH_0.7.0.md','WORKBENCH_HANDOFF_PLAN_2026-11-14.md') if (ROOT/name).exists())
    docs.extend(name for name in ('ALIGNMENT_0.7.1.md','ALIGNMENT_REPAIR_PLAN_2026-11-15.md') if (ROOT/name).exists())
    docs.extend(name for name in ('PRO_TOOLS_OFFSET_0.7.2.md','OFFSET_REPAIR_PLAN_2026-11-15.md') if (ROOT/name).exists())
    for name in docs:shutil.copy2(ROOT/name,target/name)
    source=target/'source';source.mkdir()
    for name in ['filmcue','tests','tools','mac']:
        shutil.copytree(ROOT/name,source/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
    shutil.copytree(ROOT/'demo',source/'demo')
    for name in ['run_filmcue.py','requirements-lock.txt','pytest.ini','LICENSE.txt','THIRD_PARTY_NOTICES.md']:shutil.copy2(ROOT/name,source/name)
    if (ROOT/'reviews').exists():shutil.copytree(ROOT/'reviews',target/'review_snapshot',ignore=shutil.ignore_patterns('__pycache__','*.pyc','audio-review-*'))
    evidence=ROOT/'evidence'
    if evidence.exists():shutil.copytree(evidence,target/'evidence',ignore=shutil.ignore_patterns('private-fixtures'))
    notices=target/'licenses';notices.mkdir()
    site=ROOT/'.venv'/'Lib'/'site-packages'
    for info in site.glob('*.dist-info'):
        license_dir=info/'licenses'
        if license_dir.exists():shutil.copytree(license_dir,notices/info.name)
        else:
            for file in info.glob('LICENSE*'):
                dest=notices/info.name;dest.mkdir(exist_ok=True);shutil.copy2(file,dest/file.name)
    (target/'Launch Film Cue.cmd').write_text('@echo off\r\ncd /d "%~dp0"\r\nstart "" "FilmCue.exe" --demo\r\n',encoding='utf-8')
    (target/'BUILD_SOURCE_HASHES.json').write_text(json.dumps(identity,indent=2),encoding='utf-8')
    manifest=[]
    for path in sorted(target.rglob('*')):
        if path.is_file():manifest.append(hashlib.sha256(path.read_bytes()).hexdigest()+'  '+path.relative_to(target).as_posix())
    (target/'SHA256SUMS.txt').write_text('\n'.join(manifest)+'\n',encoding='utf-8')
    print('Frozen:',target)
    print('Executable SHA256:',hashlib.sha256((target/'FilmCue.exe').read_bytes()).hexdigest())
    print('Manifest SHA256:',hashlib.sha256((target/'SHA256SUMS.txt').read_bytes()).hexdigest())

if __name__=='__main__':main()
