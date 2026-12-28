"""Bounded operator-triggered telemetry experiment; no meter inference or stream subscription."""
from datetime import datetime, timezone
import re
from urllib.parse import urlencode
from q8_core import BASE, INPUTS
from embedded_audio import connector, identity, label, VIDEO_STATES
from matrix_probe import SENSITIVE

STREAM_LIST=BASE+'/interface/stream-list'
STREAM=BASE+'/interface/stream'

def candidates(snapshot):
    rows=[]
    for x in (snapshot or {}).get('interfaces',[]):
        if not isinstance(x,dict) or connector(x).get('interfaceType')!=2:continue
        a=x.get('audio') or {}; i=identity(x)
        if type(i) is int and x.get('state') in VIDEO_STATES and a.get('enable')==1 and a.get('isAudioSource')==1 and type(a.get('actualChannelNum')) is int and a['actualChannelNum']>0:
            rows.append((i,label(x)))
    return sorted(set(rows),key=lambda r:(r[0]!=1280,r[1].casefold(),r[0]))

def clean(value):
    # Export metadata only. Strip credentials, connection URLs and opaque strings.
    if isinstance(value,dict):
        result={}
        for k,v in value.items():
            n=re.sub(r'[^a-z0-9]','',k.lower())
            if n in SENSITIVE or any(x in n for x in ('token','password','credential','secret','authorization','cookie','url','uri','serial','apikey','privatekey')):continue
            result[k]=clean(v)
        return result
    if isinstance(value,list):return [clean(v) for v in value]
    if isinstance(value,str) and (len(value)>256 or '://' in value or re.search(r'(?i)bearer\s|[?&](?:token|key|password)=',value)):return '[redacted]'
    return value

def collect(device,interface_id):
    if type(interface_id) is not int or not 0<=interface_id<=65535:raise ValueError('Invalid interface ID')
    report={'utc':datetime.now(timezone.utc).isoformat(),'interface_id':interface_id,'responses':{},'errors':{}}
    for key,path in [('input',INPUTS),('stream_list',STREAM_LIST),('stream',STREAM+'?'+urlencode({'interfaceId':interface_id}))]:
        try:
            value=device.api(path,method='GET')
            if key=='input':
                rows=value['data']['list'];row=next((x for x in rows if identity(x)==interface_id and connector(x).get('interfaceType')==2),None)
                if row is None:raise ValueError('Selected input not found')
                # Retain unknown numeric fields too; do not export the rest of the frame inventory.
                value=row
            report['responses'][key]=clean(value)
        except Exception as e:report['errors'][key]={'type':type(e).__name__,'http_status':getattr(e,'code',None)}
    return report

def numeric_changes(before,after,path=''):
    if isinstance(before,dict) and isinstance(after,dict):
        for k in sorted(before.keys() & after.keys()):yield from numeric_changes(before[k],after[k],path+'/'+k)
    elif isinstance(before,list) and isinstance(after,list) and len(before)==len(after):
        for i,(a,b) in enumerate(zip(before,after)):yield from numeric_changes(a,b,path+'/'+str(i))
    elif type(before) in (int,float) and type(after) in (int,float) and before!=after:
        yield {'path':path,'high':before,'low':after}

def compare(high,low):
    if high['interface_id']!=low['interface_id']:raise ValueError('Different inputs')
    def carrier(r):
        x=r['responses'].get('input',{});a=x.get('audio',{});return [x.get('state'),a.get('actualChannelNum'),a.get('sampling'),a.get('enable'),a.get('isAudioSource')]
    a,b=carrier(high),carrier(low)
    stable=a==b and a[0] in VIDEO_STATES and type(a[1]) is int and a[1]>0 and bool(a[2]) and a[3:]==[1,1]
    changes=list(numeric_changes(high['responses'],low['responses']))
    return {'probe_version':1,'high':high,'low':low,'carrier_stable':stable,'numeric_change_count':len(changes),'numeric_changes':changes[:2000],'changes_truncated':len(changes)>2000,'note':'Numeric differences are candidates only, not validated dBFS. Array positions are compared only when lengths match; identity/order still require review.'}
