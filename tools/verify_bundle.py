"""Read-only verification of a frozen Film Cue manifest."""
from pathlib import Path
import hashlib,sys

def verify(root):
    root=Path(root).resolve();manifest=root/'SHA256SUMS.txt';failures=[];count=0
    for line in manifest.read_text('utf-8').splitlines():
        digest,name=line.split('  ',1);path=(root/name).resolve()
        if root not in path.parents:raise ValueError('Manifest path leaves its bundle.')
        if not path.is_file():failures.append('Missing: '+name)
        elif hashlib.sha256(path.read_bytes()).hexdigest()!=digest:failures.append('Changed: '+name)
        count+=1
    print(f'{count} files checked; {len(failures)} failures.')
    for failure in failures:print(failure)
    print('Manifest SHA256:',hashlib.sha256(manifest.read_bytes()).hexdigest())
    return not failures

if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit('Usage: python tools/verify_bundle.py PATH_TO_FROZEN_FOLDER')
    raise SystemExit(0 if verify(sys.argv[1]) else 1)
