"""Persistent groups and identity guards. Config is local to this Windows user."""
import copy, json, os, secrets, uuid
from pathlib import Path
from q8_core import state, active_layer, backup_payload, layer_payload

def config_path():
    return Path(os.getenv('LOCALAPPDATA') or Path.home()/'.config')/'Q8GroupController'/'groups-v03.json'

def load(path):
    if not path.exists(): return {'version':1,'devices':{}}
    data=json.loads(path.read_text(encoding='utf-8'))
    if data.get('version')!=1 or not isinstance(data.get('devices'),dict): raise ValueError('Invalid group configuration file.')
    return data

def save(path,data):
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp'); temp.write_text(json.dumps(data,indent=2),encoding='utf-8'); os.replace(temp,path)

def profile(config,key):
    return config['devices'].setdefault(key,{'maps':{},'groups':[]})

def identity(snap,mode,selection):
    if mode=='pairs':
        rows={r['id']:r for r in snap['backup']['sourceBackup']['backup']}
        fields=('id','primarySourceId','primarySourceType','backupSourceId','backupSourceType','parentId')
        return [{k:rows[i].get(k) for k in fields} for i in selection]
    layers={l['layerId']:l for l in snap['layers']}; crops={c['cropId']:c for c in snap['crops']}
    return [{'layer':{k:layers[m['layer']].get(k) for k in ('layerId','general','layerIdObj')},
             'crops':[{k:crops[m[side]].get(k) for k in ('cropId','name','cropIdObj','crop')} for side in ('main','backup')]} for m in selection]

def make_group(name,mode,selection,snap,group_id=None):
    name=name.strip()
    if not name or len(name)>64: raise ValueError('Enter a group name of 1–64 characters.')
    if mode=='pairs': backup_payload(snap['backup'],selection,'MAIN')
    elif mode=='layers': layer_payload(snap['layers'],snap['crops'],snap['interfaces'],selection,'MAIN')
    else: raise ValueError('Unknown mode.')
    return {'id':group_id or uuid.uuid4().hex[:12],'name':name,'mode':mode,'selection':copy.deepcopy(selection),'identity':copy.deepcopy(identity(snap,mode,selection))}

def group_state(snap,g):
    try:
        if identity(snap,g['mode'],g['selection'])!=g['identity']: return 'STALE'
        if g['mode']=='pairs':
            rows={r['id']:r for r in snap['backup']['sourceBackup']['backup']}; vals=[state(rows[i]) for i in g['selection']]
        else:
            rows={l['layerId']:l for l in snap['layers']}; vals=[]
            for m in g['selection']:
                a=active_layer(rows[m['layer']],snap['crops']); vals.append('MAIN' if a==m['main'] else 'BACKUP' if a==m['backup'] else 'UNKNOWN')
        if not vals or 'UNKNOWN' in vals: return 'UNKNOWN'
        return vals[0] if len(set(vals))==1 else 'MIXED'
    except (KeyError,ValueError,TypeError): return 'STALE'

def combined(groups,snap):
    if not groups: raise ValueError('No groups saved.')
    modes={g['mode'] for g in groups}
    if len(modes)!=1: raise ValueError('All groups must use the same switching method for a single request.')
    mode=modes.pop(); found={}
    for g in groups:
        if group_state(snap,g)=='STALE' or (mode=='pairs' and group_state(snap,g)=='UNKNOWN'): raise ValueError('Check group mapping: '+g['name'])
        if mode=='layers': layer_payload(snap['layers'],snap['crops'],snap['interfaces'],g['selection'],'MAIN')
        for item in g['selection']:
            key=item if mode=='pairs' else item['layer']
            if key in found and found[key]!=item: raise ValueError('Conflicting mappings for layer '+str(key))
            found[key]=item
    return mode,list(found.values())


def persistent_token(path):
    path.parent.mkdir(parents=True,exist_ok=True)
    try:
        with path.open('x',encoding='utf-8') as f:f.write(secrets.token_urlsafe(24))
        try:os.chmod(path,0o600)
        except OSError:pass
    except FileExistsError:pass
    token=path.read_text(encoding='utf-8').strip()
    if len(token)<24:raise ValueError('Invalid Companion token file.')
    return token


def aggregate_state(snap,groups,online=True):
    if not online:return 'OFFLINE'
    values={group_state(snap,g) for g in groups if g['mode']=='pairs'}
    if not values:return 'EMPTY'
    for bad in ('STALE','UNKNOWN'):
        if bad in values:return bad
    return next(iter(values)) if len(values)==1 else 'MIXED'
