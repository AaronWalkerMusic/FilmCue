"""Versioned, validated project data; atomic replace on the same filesystem."""
from dataclasses import asdict, replace
from fractions import Fraction as F
from pathlib import Path
import json, os, tempfile, hashlib
from .model import Project, Marker, Constraints, ClickSettings, TempoEffect, MusicPosition, ManualOverride
from .timing import Rate

def project_data(p,base=None):
    p.validate()
    data=asdict(p);data['schema']=7
    for marker in data['markers']:
        for name in ('timing_early_frames','timing_late_frames'):
            if marker[name] is not None:marker[name]=str(marker[name])
    data['mood_transition_seconds']=str(p.mood_transition_seconds)
    for key,value in data['constraints'].items():
        if isinstance(value,F): data['constraints'][key]=str(value)
    for effect in data['tempo_effects']:
        for key,value in effect.items():
            if isinstance(value,F):effect[key]=str(value)
    for rule in data['manual_overrides']:
        rule['bpm']=str(rule['bpm'])
        for endpoint in ('start','end'):rule[endpoint]['beat']=str(rule[endpoint]['beat'])
    if p.media_path and base:
        try: data['media_path']=os.path.relpath(p.media_path,base)
        except ValueError: pass # Another Windows drive: retain the absolute link.
    return data

def from_data(data,base=None):
    try:
        if not isinstance(data,dict) or data.get('schema') not in (1,2,3,4,5,6,7): raise ValueError('Unsupported project schema (expected 1–7).')
        d=dict(data);d.pop('schema')
        d['rate']=Rate(**d['rate']);d['markers']=[Marker(**m) for m in d['markers']]
        c=d['constraints'];c=dict(c);c['meters']=[tuple(m) for m in c['meters']]
        d['constraints']=Constraints(**c)
        d['click_settings']=ClickSettings(**d.get('click_settings',{}))
        d['tempo_effects']=[TempoEffect(**e) for e in d.get('tempo_effects',[])]
        raw_rules=d.get('manual_overrides',[])
        if not isinstance(raw_rules,list) or len(raw_rules)>64:raise ValueError('Use at most 64 manual sections.')
        d['manual_overrides']=[ManualOverride(**{**r,'start':MusicPosition(**r['start']),'end':MusicPosition(**r['end'])}) for r in raw_rules]
        path=d.get('media_path','')
        if not isinstance(path,str) or '://' in path: raise ValueError('Media must be a local file.')
        if path and base: d['media_path']=str((Path(base)/path).resolve())
        p=Project(**d);p.validate();return p
    except (KeyError,TypeError,AttributeError,OverflowError) as e:
        raise ValueError(f'Invalid project structure: {e}') from e

def save_project(p,path):
    path=Path(path).resolve()
    if path.suffix.lower()!='.filmcue': raise ValueError('Save projects with the .filmcue extension.')
    if p.media_path and path==Path(p.media_path).resolve(): raise ValueError('Cannot overwrite source media.')
    payload=json.dumps(project_data(p,path.parent),ensure_ascii=False,indent=2).encode('utf-8')
    if len(payload)>5_000_000:raise ValueError('Project exceeds the 5 MB save/reopen safety limit. Reduce notes or tempo-effect regions before saving.')
    fd,temp=tempfile.mkstemp(prefix='.filmcue-',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(payload);f.flush();os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        if os.path.exists(temp): os.unlink(temp)

def load_project(path):
    path=Path(path)
    if path.stat().st_size>5_000_000: raise ValueError('Project exceeds the 5 MB preview safety limit.')
    try: data=json.loads(path.read_text(encoding='utf-8'))
    except (json.JSONDecodeError,UnicodeError) as e: raise ValueError(f'Cannot read project: {e}') from e
    return from_data(data,path.resolve().parent)

def candidate_data(c):
    from .solver import validate_map
    validate_map(c)
    return {'name':c.name,'meter':list(c.meter),'segments':[[str(s.beat),str(s.seconds),str(s.bpm)] for s in c.segments],
        'meters':[[str(m.beat),list(m.meter)] for m in c.meters],'effects':c.effects,'issues':c.issues,'explanation':c.explanation,'signature':c.signature}

def candidate_from_data(d):
    from .solver import Candidate, Segment, MeterChange, validate_map
    try:
        if not isinstance(d,dict) or len(d['segments'])>270000 or len(d['meters'])>1000:raise ValueError('Invalid saved map.')
        c=Candidate(str(d['name']),tuple(d['meter']),[Segment(*(F(v) for v in row)) for row in d['segments']],
            meters=[MeterChange(F(row[0]),tuple(row[1])) for row in d['meters']],effects=d.get('effects',[]),issues=d.get('issues',[]),explanation=d.get('explanation',''),signature=d.get('signature',''))
        return validate_map(c)
    except (KeyError,TypeError,AttributeError,OverflowError,ZeroDivisionError) as e:raise ValueError(f'Invalid saved map: {e}') from e

def musical_signature(p):
    """Narrative, pulse and guide-click edits deliberately do not invalidate a map."""
    data={'rate':asdict(p.rate),'frame_count':p.frame_count,'cue_start':p.cue_start,
        'markers':sorted([(m.id,m.frame,m.priority,m.target,m.locked) for m in p.markers]),
        'constraints':asdict(p.constraints),'effects':[asdict(e) for e in p.tempo_effects]}
    # Old projects retain their saved-map identity until the owner changes policy.
    if p.constraints.meter_policy=='legacy' and not p.constraints.prefer_odd_meters:
        data['constraints'].pop('meter_policy');data['constraints'].pop('prefer_odd_meters')
    # Preserve existing no-rule signatures and their selected maps.
    if p.manual_overrides:data['manual_overrides']=[asdict(r) for r in p.manual_overrides]
    windows=sorted((m.id,str(F(m.timing_early_frames)),str(F(m.timing_late_frames)))
                   for m in p.markers if m.timing_early_frames is not None and m.timing_late_frames is not None)
    if windows:data['hit_timing_windows']=windows
    return hashlib.sha256(json.dumps(data,sort_keys=True,default=str,separators=(',',':')).encode()).hexdigest()

def set_selected_map(p,c):
    from .solver import evaluate
    if c is None:
        p.selected_map=None;p.__dict__.pop('_selected_map_cache',None);return
    p.validate();data=candidate_data(c)
    if c.signature and c.signature!=musical_signature(p):raise ValueError('Project timing changed; generate a new map before selecting it.')
    evaluate(c,p,check_effects=True)
    if not c.valid:raise ValueError('Cannot select an invalid map: '+'; '.join(c.warnings))
    p.selected_map={'signature':musical_signature(p),'candidate':data}
    p.__dict__.pop('_selected_map_cache',None)

def selected_candidate(p):
    from .solver import evaluate
    if not isinstance(p.selected_map,dict):return None
    try:
        signature=musical_signature(p)
        if p.selected_map.get('signature')!=signature:return None
        # Content digest also detects in-place edits of a saved map. Cache the
        # expensive rational decoding/integrity check, not just object identity.
        content=json.dumps(p.selected_map['candidate'],sort_keys=True,separators=(',',':'))
        digest=hashlib.sha256(content.encode()).hexdigest();key=(signature,digest)
        cached=p.__dict__.get('_selected_map_cache')
        if cached and cached[0]==key:
            labels={m.id:m.label for m in p.markers}
            cached[1].errors=[replace(e,label=labels.get(e.marker_id,e.label)) for e in cached[1].errors]
            # Callers receive mutable candidates; never trust a modified cached map.
            validate_map_cached=candidate_data(cached[1])
            if validate_map_cached==p.selected_map['candidate']:
                evaluate(cached[1],p,check_effects=True)
                return cached[1] if cached[1].valid else None
        p.validate();c=candidate_from_data(p.selected_map['candidate'])
        if c.signature and c.signature!=signature:return None
        c=evaluate(c,p,check_effects=True)
        if not c.valid:return None
        p.__dict__['_selected_map_cache']=(key,c)
        return c
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):return None
