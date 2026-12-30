"""Experimental physical Q8 MVR recall: existing windows only, no create/delete or screen writes."""
import copy, hashlib, json, os, tempfile, time, uuid
from pathlib import Path
from q8_core import BASE, is_physical_q8, token
SCREENS=(4096,4097)
ATTRS=('source','aspect-ratio','window','border','umd')

def scope(d): return 'Physical Q8 '+d.sn

def directory(root,d): return Path(root)/('physical-'+hashlib.sha256(d.sn.encode()).hexdigest()[:24])

def target_layers(snap,s):
    if s not in SCREENS: raise ValueError('Invalid MVR bank')
    return [l for l in snap['layers'] if all(l.get('layerIdObj',{}).get(k)==v for k,v in [('type',8),('sceneType',2),('attachScreenId',s)])]

def pair(l):
    g=l['source']['general']; return {k:g[k] for k in ('sourceId','sourceType')}

def projection(l):
    return {k:l.get(k) for k in ('window','border','UMD','aspectRatio','enable')}|{'source':pair(l)}

def validate(ls,s):
    if not 0<len(ls)<=64:raise ValueError('Physical recall requires 1–64 existing windows')
    ids=set()
    for l in ls:
        if l not in target_layers({'layers':[l]},s) or type(l.get('layerId')) is not int or l['layerId']<=0 or l['layerId'] in ids or l.get('enable')!=1:raise ValueError('Invalid, duplicate or disabled MVR window')
        ids.add(l['layerId']); p=projection(l)
        if any(type(v) is not int or v<0 for v in p['source'].values()):raise ValueError('Invalid source IDs')
        if not isinstance(p['window'],dict) or any(type(p['window'].get(k)) is not int or p['window'][k]<(1 if k in ('width','height') else 0) for k in ('x','y','width','height')):raise ValueError('Invalid MVR geometry')
        if not isinstance(p['aspectRatio'],dict) or any(type(p['aspectRatio'].get(k)) is not int for k in ('aspectRatio','locked')) or not isinstance(p['border'],dict) or not isinstance(p['UMD'],list):raise ValueError('Unsupported MVR properties')
    return ids

def catalog(snap):
    # Compare stable definitions, not changing signal-state fields.
    return {'interfaces':sorted([(r['interfaceId'],r.get('general',{}).get('name'),r.get('auxiliaryInfo',{}).get('connectorInfo')) for r in snap['interfaces']],key=lambda x:x[0]),'crops':sorted([(r['cropId'],r.get('name'),r.get('cropIdObj'),r.get('crop')) for r in snap['crops']],key=lambda x:x[0])}

def protected(snap,s):
    # Ignore transient selection fields, but retain identity, geometry and source assignments.
    keys=('layerId','layerIdObj','window','source','border','UMD','aspectRatio','enable','zorder')
    ls=[{k:l.get(k) for k in keys} for l in snap['layers'] if l not in target_layers({'layers':[l]},s)]
    return json.dumps({'backup':snap['backup'],'layers':sorted(ls,key=lambda l:l['layerId']),'catalog':catalog(snap)},sort_keys=True)

def identity(d,armed=True):
    if not is_physical_q8(d) or (armed and not d.physical_arm.is_set()):raise ValueError('Physical Q8 writes disarmed or identity unverified')
    detail=d.api(BASE+'/node/open-detail',auth=False)['data']
    if detail.get('sn')!=d.sn or 'startTime' not in detail or token(d.sn,detail['startTime'])!=d.auth:
        d.set_physical_arm(False);raise ValueError('Frame identity or boot session changed; rediscover')

def load(root):
    p=root/'state.json'
    if not p.exists():return {'presets':[],'localRecovery':{}}
    st=json.loads(p.read_text(encoding='utf-8'))
    if not isinstance(st,dict) or not isinstance(st.get('presets'),list) or not isinstance(st.get('localRecovery'),dict):raise ValueError('Invalid physical MVR state; left unchanged')
    return st

def save(root,st):
    root.mkdir(parents=True,exist_ok=True); fd,path=tempfile.mkstemp(dir=root,prefix='state-',suffix='.tmp')
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(st,f,indent=2);f.flush();os.fsync(f.fileno())
        os.replace(path,root/'state.json')
    finally:
        if os.path.exists(path):os.unlink(path)

def record(d,s,project,name,snap,*,capture=False):
    ls=copy.deepcopy(target_layers(snap,s))
    if capture:
        # Saving a snapshot is read-only. Do not discard windows just because
        # the experimental physical recall path cannot yet reproduce them.
        if not ls:raise ValueError('No MVR windows returned for this bank; nothing to capture. Check the current layout in PixelFlow.')
        ids=[l.get('layerId') for l in ls]
        if any(type(i) is not int or i<=0 for i in ids) or len(set(ids))!=len(ids):raise ValueError('Invalid or duplicate MVR window IDs; snapshot not saved.')
    else:validate(ls,s)
    return {'id':uuid.uuid4().hex,'frame':scope(d),'project':project,'screen':s,'name':name,'layers':ls,'catalog':json.loads(json.dumps(catalog(snap)))}

def recall_limitation(p,s):
    try:validate(p['layers'],s)
    except (ValueError,KeyError,TypeError) as e:return str(e)
    return ''

def apply(d,s,target,before,*,before_first_write=None):
    ids=validate(target,s); current=target_layers(before,s)
    if ids!=validate(current,s):raise ValueError('Window IDs/count changed. Recreate the matching windows in PixelFlow and capture a new preset. No write sent.')
    initial=protected(before,s); wanted={l['layerId']:projection(l) for l in target}
    def checked():
        identity(d); snap=d.snapshot()
        if protected(snap,s)!=initial or validate(target_layers(snap,s),s)!=ids:raise ValueError('Non-target state or window membership changed; stopped. Refresh and inspect recovery.')
        return snap
    def same(snap):return {l['layerId']:projection(l) for l in target_layers(snap,s)}==wanted
    if same(before):
        verified = checked()
        if not same(verified):
            raise ValueError('MVR layout changed during verification. No write sent; refresh before retrying.')
        return verified
    for attr in ATTRS:
        snap=checked(); current={l['layerId']:l for l in target_layers(snap,s)}; rows=[]
        for l in target:
            i=l['layerId']; p=projection(l); c=projection(current[i]); row={'layerId':i}
            if attr=='source':
                if c['source']==p['source']:continue
                row['source']={'general':p['source']}
            elif attr=='aspect-ratio':
                if c['aspectRatio']==p['aspectRatio']:continue
                row.update({k:p['aspectRatio'][k] for k in ('aspectRatio','locked')})
            else:
                key='UMD' if attr=='umd' else attr
                if c[key]==p[key]:continue
                row[key]=p[key]
            rows.append(row)
        if rows:
            if before_first_write is not None:
                before_first_write(snap)
                before_first_write = None
            identity(d)
            # Dedicated, fixed MVR path; the original generic physical API guard stays intact.
            response=d.request(f'http://{d.host}:{d.port}{BASE}/layers/{attr}','PUT',rows,True)
            if response.get('code')!=0:raise ValueError('MVR command missing explicit success; stopped. Recovery retained.')
    for _ in range(3):
        snap=checked()
        if same(snap):return snap
        time.sleep(.2)
    raise ValueError('MVR readback does not match saved preset. Recovery retained; inspect before retrying.')

def operate(d,root,q):
    s=q['screen']; project=q['project']; action=q['action'];name=q.get('name','').strip()
    if s not in SCREENS or not project.strip():raise ValueError('Select a project and MVR bank')
    # Capture and local metadata edits do not send device writes. Still verify
    # the frame serial and boot session before and after fresh readback.
    needs_write=action in ('recall','undo')
    identity(d,armed=needs_write); st=load(root); before=d.snapshot(); identity(d,armed=needs_write)
    p=next((p for p in st['presets'] if p['id']==q.get('id') and p['frame']==scope(d) and p['screen']==s and p['project']==project),None)
    if action=='capture':
        if not name:raise ValueError('Name required')
        st['presets'].append(record(d,s,project,name,before,capture=True));save(root,st);return before
    if action in ('rename','delete'):
        if p is None:raise ValueError('Preset not in selected frame/project/bank')
        if action=='delete':st['presets'].remove(p)
        else:
            if not name:raise ValueError('Name required')
            p['name']=name
        save(root,st);return before
    if action=='undo':p=st['localRecovery'].get(str(s))
    elif action!='recall':raise ValueError('Unsupported physical MVR operation')
    if not p or p['frame']!=scope(d) or p['screen']!=s or p['project']!=project:raise ValueError('No preset/recovery for this frame/project/bank')
    if p.get('catalog')!=json.loads(json.dumps(catalog(before))):raise ValueError('Input or crop definitions changed; capture a new preset. No write sent.')
    if validate(p['layers'],s)!=validate(target_layers(before,s),s):raise ValueError('Window IDs/count changed; no write sent.')
    # A match, including one reached during preflight, must leave Undo intact.
    recovery = None

    def prepare_recovery(snap):
        nonlocal recovery
        recovery = record(d, s, project, 'Before recall', snap)
        if action == 'recall':
            # A failed save must stop the first PUT.
            st['localRecovery'][str(s)] = recovery
            save(root, st)

    after = apply(d, s, p['layers'], before, before_first_write=prepare_recovery)
    if action == 'undo' and recovery is not None:
        # Replace the old recovery only after a real, verified Undo.
        st['localRecovery'][str(s)] = recovery
        save(root, st)
    return after
