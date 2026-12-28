"""PixelFlow virtual control and explicitly armed physical Q8 native backup switching."""
import base64, copy, hashlib, hmac, ipaddress, json, ssl, urllib.request, urllib.error, time, threading
BASE='/unico/v1'
BACKUP=BASE+'/system/ctrl/source-backup'
CROPS=BASE+'/interface/crop-source'
INPUTS=BASE+'/interface/list-detail'
LAYERS=BASE+'/layers/list-detail'
LAYER_SOURCE=BASE+'/layers/source'

def token(sn, secret):
    def enc(v): return base64.urlsafe_b64encode(v).rstrip(b'=')
    msg=b'.'.join(enc(json.dumps(x,separators=(',',':')).encode()) for x in ({'alg':'HS256','typ':'JWT'},{'SN':sn}))
    return (msg+b'.'+enc(hmac.new(str(secret).encode(),msg,hashlib.sha256).digest())).decode()

def state(row):
    a=(row.get('usingSourceId'),row.get('usingSourceType'))
    for side,p in [('MAIN','primary'),('BACKUP','backup')]:
        if a==(row.get(p+'SourceId'),row.get(p+'SourceType')): return side
    return 'UNKNOWN'

def backup_payload(original, ids, target):
    if target not in ('MAIN','BACKUP') or not ids: raise ValueError('Select at least one pair and a valid target.')
    out=copy.deepcopy(original); table=out['sourceBackup']; rows=table['backup']
    if table.get('enable')!=1: raise ValueError('Source backup is disabled in PixelFlow.')
    if len({r['id'] for r in rows})!=len(rows): raise ValueError('Duplicate pair IDs in device response.')
    if not set(ids)<={r['id'] for r in rows}: raise ValueError('Pair no longer exists. Refresh and reselect.')
    for r in rows:
        if r['id'] not in ids: continue
        if state(r)=='UNKNOWN': raise ValueError('Unknown active state; refresh first.')
        if r.get('switchMode')!=1: raise ValueError('Pair %s is not in manual mode; change it in PixelFlow first.'%r['id'])
        p='primary' if target=='MAIN' else 'backup'
        r['usingSourceId']=r[p+'SourceId']; r['usingSourceType']=r[p+'SourceType']
    return out

def active_layer(layer, crops):
    g=layer.get('source',{}).get('general',{})
    if g.get('sourceId') is not None and g.get('sourceType') is not None:
        return next((c['cropId'] for c in crops if str(c['cropId'])==str(g['sourceId'])),None) if str(g['sourceType'])=='8' else None
    matches=[c['cropId'] for c in crops if c.get('name')==g.get('sourceName') and g.get('sourceName')]
    return matches[0] if len(matches)==1 and (g.get('sourceId') is None or str(g['sourceId'])==str(matches[0])) else None

def layer_context(snap,mappings):
    # Only compare the mapped layers and crop definitions, not unrelated or transient state.
    ls={r['layerId']:r for r in snap['layers']}; cs={r['cropId']:r for r in snap['crops']}; ins={r['interfaceId']:r for r in snap['interfaces']}
    def crop(cid):
        c=cs[cid]; parent=ins[c['cropIdObj']['sourceId']]
        return (c['cropId'],c.get('cropIdObj'),c.get('crop'),c.get('name'),parent.get('auxiliaryInfo',{}).get('connectorInfo',{}).get('type'))
    def layer(m):
        l=ls[m['layer']]; g=l.get('source',{}).get('general',{})
        return (l.get('layerIdObj'),l.get('general',{}).get('name'),l.get('window'),g.get('sourceId'),g.get('sourceType'),g.get('sourceName'),crop(m['main']),crop(m['backup']))
    return [layer(m) for m in mappings]

def layer_payload(layers,crops,interfaces,mappings,target):
    if target not in ('MAIN','BACKUP') or not mappings: raise ValueError('Select at least one layer mapping.')
    ls={r['layerId']:r for r in layers}; cs={r['cropId']:r for r in crops}; ins={r['interfaceId']:r for r in interfaces}
    if len(ls)!=len(layers) or len(cs)!=len(crops) or len(ins)!=len(interfaces): raise ValueError('Ambiguous duplicate device IDs. Refresh and inspect the device list.')
    if len({m['layer'] for m in mappings})!=len(mappings): raise ValueError('Duplicate layer mapping.')
    out=[]
    for m in mappings:
        l=ls.get(m['layer']); main=cs.get(m['main']); bu=cs.get(m['backup'])
        if not l or not main or not bu or m['main']==m['backup']: raise ValueError('Invalid or stale layer/crop mapping.')
        # Explicit MAIN/BACKUP assignments may initialize an unmapped layer.
        # Crop definitions and layer window are never written.
        c=main if target=='MAIN' else bu
        parent=ins.get(c.get('cropIdObj',{}).get('sourceId'))
        if not parent: raise ValueError('Cannot resolve crop parent interface.')
        connector=parent['auxiliaryInfo']['connectorInfo']['type']
        out.append({'layerId':m['layer'],'source':{'general':{'sourceId':c['cropId'],'sourceType':8,'connectorType':connector}}})
    return out

def is_virtual(device):
    return str(getattr(device,'sn','')).startswith('virtual')

def is_physical_q8(device):
    return bool(device and not is_virtual(device) and getattr(device,"physical_verified",False) and getattr(device,"auth",None))

def select_device(devices,host):
    # Never silently choose a different frame from a multi-device discovery list.
    matches=[d for d in devices if str(d.get('ip',''))==host]
    if len(matches)==1: return matches[0]
    if len(devices)==1: return devices[0]
    if not devices: raise ValueError('No Q8 or virtual device returned by discovery. Check the frame IP and TCP 19998.')
    if host=='127.0.0.1':
        known=[d for d in devices if d.get('SN')=='virtual1796766335932']
        if len(known)==1:return known[0]
    raise ValueError('Multiple devices returned: '+', '.join(f"{d.get('deviceName','Q8')} ({d.get('ip','unknown IP')})" for d in devices)+'. Enter the exact frame IP.')

class Device:
    def __init__(self): self.host=None; self.port=None; self.sn=None; self.auth=None; self.name=None; self.physical_verified=False; self.physical_arm=threading.Event()
    def set_physical_arm(self,enabled):
        if enabled and not is_physical_q8(self): raise ValueError("Physical Q8 identity is not verified.")
        if enabled:self.physical_arm.set()
        else:self.physical_arm.clear()
    def request(self,url,method='GET',body=None,auth=False,discovery=False):
        headers={'Accept':'application/json','Connection':'close'}
        if auth and self.auth: headers['Authorization']=self.auth
        if body is not None: headers['Content-Type']='application/json'
        req=urllib.request.Request(url,data=None if body is None else json.dumps(body).encode(),headers=headers,method=method)
        # Local PixelFlow discovery uses a self-signed certificate. No cloud endpoints.
        ctx=ssl._create_unverified_context() if discovery else None
        class NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self,*args,**kwargs): return None
        opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ctx))
        with opener.open(req,timeout=4) as r: result=json.load(r)
        if not isinstance(result,dict): raise ValueError('Unexpected response object.')
        if 'code' in result and result['code'] not in (0,200,'0','200'): raise ValueError('Device rejected request: '+str(result.get('message',result['code'])))
        return result
    def discover(self,host):
        addr=ipaddress.ip_address(host.strip())
        if addr.version!=4 or not (addr.is_private or addr.is_loopback or addr.is_link_local) or addr.is_multicast or addr.is_unspecified: raise ValueError('Enter a local IPv4 address (or 127.0.0.1).')
        self.set_physical_arm(False); self.physical_verified=False; self.host=str(addr); self.port=self.sn=self.auth=None
        url=f'https://{self.host}:19998{BASE}/ucenter/device-list'
        errors=[]; devices={}; successes=0
        for suffix in ('?clientType=8',''):
            try:
                result=self.request(url+suffix,discovery=True); rows=result.get('data',{}).get('list')
                if not isinstance(rows,list):raise ValueError('Unexpected device list response')
                successes+=1
                for d in rows:
                    if isinstance(d,dict) and d.get('SN') and (str(d['SN']).startswith('virtual') or str(d.get('modelId'))=='29974'):
                        devices[d['SN']]=d
                if devices:break
            except Exception as e:errors.append(f'{suffix or "default"}: {e}')
        if not successes:raise ValueError(f'Discovery failed at {self.host}:19998: '+ '; '.join(errors))
        return list(devices.values())
    def connect(self,d):
        self.set_physical_arm(False); self.physical_verified=False; self.sn=self.auth=None
        if not d.get('SN') or not (str(d['SN']).startswith('virtual') or str(d.get('modelId'))=='29974'):raise ValueError('Not a recognized Q8 device.')
        self.name=d.get('deviceName') or d['SN']
        port=next((p.get('port') for p in d.get('protocols',[]) if p.get('linkType')=='http'),None)
        if port is None:raise ValueError('Discovery succeeded, but the device did not advertise an HTTP API port.')
        self.port=int(port)
        try:
            detail=self.api(BASE+'/node/open-detail',auth=False)['data']
            if detail['sn']!=d['SN']:raise ValueError('Device serial mismatch. No writes allowed.')
            self.sn=detail['sn']; self.auth=token(self.sn,detail['startTime'])
            snapshot=self.snapshot()
            self.physical_verified=not is_virtual(self) and str(d.get("modelId"))=="29974"
            return snapshot
        except Exception as e:
            self.physical_verified=False; self.sn=self.auth=None
            raise ValueError(f'Discovered {self.name} on HTTP port {self.port}, but readback failed: {e}') from e
    def api(self,path,method='GET',body=None,auth=True):
        if method!='GET':
            virtual_ok=is_virtual(self) and bool(self.auth)
            physical_ok=is_physical_q8(self) and self.physical_arm.is_set() and method=='PUT' and path==BACKUP
            if not (virtual_ok or physical_ok): raise ValueError('Device write guard: physical Q8 must be armed; native backup PUT only.')
        return self.request(f'http://{self.host}:{self.port}{path}',method,body,auth)
    def snapshot(self):
        result={}
        for k,path in [('backup',BACKUP),('crops',CROPS),('interfaces',INPUTS),('layers',LAYERS)]:
            data=self.api(path)['data']; result[k]=data if k=='backup' else data['list']
            if k!='backup' and data.get('totalCount',len(result[k]))>len(result[k]): raise ValueError('Device returned a partial '+k+' list; pagination not implemented.')
        return result
    def switch(self,mode,selection,target,expected=None):
        physical=not is_virtual(self)
        if not self.auth or (physical and (not is_physical_q8(self) or not self.physical_arm.is_set())): raise ValueError('Physical frame is read-only until explicitly armed. No switch sent.')
        if physical and (mode!='pairs' or expected is None): raise ValueError('Physical switching requires native backup pairs and a fresh expected configuration.')
        if mode not in ('pairs','layers'): raise ValueError('Unknown switching mode.')
        snap=self.snapshot()
        if mode=='pairs':
            if expected is not None and snap['backup']!=expected: raise ValueError('Backup configuration changed since refresh; refresh before switching.')
            payload=backup_payload(snap['backup'],selection,target); path=BACKUP
        else:
            if expected is not None:
                try: unchanged=layer_context(snap,selection)==layer_context(expected,selection)
                except KeyError: unchanged=False
                if not unchanged: raise ValueError('Selected layer or crop changed since refresh; refresh and retry.')
            payload=layer_payload(snap['layers'],snap['crops'],snap['interfaces'],selection,target); path=LAYER_SOURCE
        if physical:
            # Verify the same hardware and boot session just before the write.
            detail=self.api(BASE+'/node/open-detail',auth=False)['data']
            if detail.get('sn')!=self.sn or token(self.sn,detail.get('startTime'))!=self.auth:
                self.set_physical_arm(False); raise ValueError('Frame identity or boot session changed. Rediscover before arming.')
            if not self.physical_arm.is_set():raise ValueError('Physical frame disarmed before write.')
        start=time.monotonic(); self.api(path,'PUT',payload); elapsed=(time.monotonic()-start)*1000
        for _ in range(4):
            fresh=self.snapshot()
            if mode=='pairs':
                rows={r['id']:r for r in fresh['backup']['sourceBackup']['backup']}
                ok=all(i in rows and state(rows[i])==target for i in selection)
            else:
                rows={r['layerId']:r for r in fresh['layers']}; key='main' if target=='MAIN' else 'backup'
                ok=all(m['layer'] in rows and active_layer(rows[m['layer']],fresh['crops'])==m[key] for m in selection)
            if ok: return fresh,elapsed
            time.sleep(.25)
        raise RuntimeError('PUT returned, but readback did not confirm every source. Refresh; do not assume the group switched.')

def demo_snapshot():
    crops=[]; interfaces=[]; layers=[]; rows=[]
    for i,n in enumerate(['LED Left','LED Center','LED Right','Presenter Notes','Confidence Monitor','Downstage Monitor'],1):
        for j,side in enumerate(('MAIN','BACKUP')):
            cid=100+i*2+j; pid=10+i*2+j
            interfaces.append({'interfaceId':pid,'general':{'name':f'Input {pid}'},'state':1,'auxiliaryInfo':{'connectorInfo':{'type':1}}})
            crops.append({'cropId':cid,'name':f'{n} / {side}','cropIdObj':{'sourceId':pid},'crop':{'xRatio':0,'yRatio':0,'widthRatio':1,'heightRatio':1}})
        rows.append(dict(id=i,primarySourceId=100+i*2,primarySourceType=8,backupSourceId=101+i*2,backupSourceType=8,usingSourceId=100+i*2,usingSourceType=8,switchMode=1,parentId=0,primaryFirst=0))
        layers.append({'layerId':i,'general':{'name':n},'layerIdObj':{'attachScreenId':1,'sceneType':1},'source':{'general':{'sourceId':100+i*2,'sourceType':8,'sourceName':n+' / MAIN'}},'window':{'x':(i-1)*3328,'y':0,'width':3328,'height':2304}})
    return {'backup':{'sourceBackup':{'enable':1,'primaryFirst':0,'backup':rows}},'crops':crops,'interfaces':interfaces,'layers':layers}
