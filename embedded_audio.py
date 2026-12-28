"""Read-only embedded audio availability and matrix routing; never measures amplitude."""
from q8_core import BASE

MATRIX_PATH=BASE+'/audio/matrix-detail?nodeId=1'
VIDEO_STATES=(1,2,7)  # existing Q8 input timing-state convention

def identity(x):
    return x.get('interfaceId')

def connector(x):
    return (x.get('auxiliaryInfo') or {}).get('connectorInfo') or {}

def label(x):
    return str((x.get('general') or {}).get('name') or f'Input {identity(x)}')

def decode_matrix(response):
    if response.get('code')!=0:raise ValueError('Matrix request failed')
    d=response['data']; rows=d['rowHeader'];cols=d['columnHeader'];data=d['matrixData']
    def header(s):
        t=tuple(map(int,s.split(',')))
        if len(t)!=5 or any(v<0 for v in t):raise ValueError('Unknown matrix header')
        return t
    rr=list(map(header,rows));cc=list(map(header,cols))
    if len(data)!=len(rr) or len(set(rr))!=len(rr) or len(set(cc))!=len(cc):raise ValueError('Invalid matrix dimensions or duplicate headers')
    result={}
    for r,line in zip(rr,data):
        if len(line)!=len(cc) or any(type(v)!=int or v not in (0,1) for v in line):raise ValueError('Unknown matrix cell format')
        for c,v in zip(cc,line):
            if v:result.setdefault((r[3],r[2]),[]).append((c[3],c[2]))
    return result

def read_matrix(device):
    return decode_matrix(device.api(MATRIX_PATH,method='GET'))

def route_labels(routes,snapshot,i,ch):
    if routes is None:return None
    names={identity(x):label(x) for x in snapshot.get('interfaces',[]) if isinstance(x,dict)}
    return [f'{names.get(dest, "Interface "+str(dest))} / CH {index+1}' for dest,index in routes.get((i,ch),[])]

class InputAudioStatus:
    """Track observed channels within a connection; no inferred silence or fake levels."""
    def __init__(self):self.device=None;self.expected={};self.names={};self.rows=[];self.last_snapshot=None
    def update(self,device,snapshot,fresh):
        if device is not self.device:
            self.device=device;self.expected={};self.names={};self.rows=[];self.last_snapshot=None
        if not device or not fresh or not isinstance(snapshot,dict):
            return [dict(r,status='UNKNOWN',sample_rate=None,reason='Readback unavailable or stale') for r in self.rows]
        if snapshot is self.last_snapshot:return self.rows
        self.last_snapshot=snapshot; current={}; rows=[]
        for x in snapshot.get('interfaces',[]):
            if not isinstance(x,dict) or connector(x).get('interfaceType')!=2:continue
            a=x.get('audio');i=identity(x)
            if type(i)!=int or not isinstance(a,dict):continue
            name=label(x); self.names[i]=name
            enabled=a.get('enable')==1 and a.get('isAudioSource')==1;video=x.get('state') in VIDEO_STATES
            actual=a.get('actualChannelNum');rate=a.get('sampling');rate=rate if isinstance(rate,(int,float)) and rate>0 else None
            channels={c['channelIndex']:c for c in a.get('channelInfo',[]) or [] if isinstance(c,dict) and type(c.get('channelIndex'))==int and 0<=c['channelIndex']<64}
            available={k for k,c in channels.items() if enabled and video and c.get('isValid')==1 and c.get('state')==1 and type(actual)==int and 0<=k<actual}
            if available:self.expected.setdefault(i,set()).update(available)
            if not (i in self.expected or (enabled and video)):continue
            current[i]=True
            indices=sorted(self.expected.get(i,set())|available) or [-1]
            for k in indices:
                c=channels.get(k,{})
                if not enabled:status,reason='DISABLED','Input audio disabled'
                elif not video:status,reason='VIDEO_LOST','Video timing unavailable'
                elif k in available:
                    if c.get('isMute')==1:status,reason='MUTED','Q8 channel mute enabled'
                    elif c.get('testAudioEnable')==1:status,reason='TEST_TONE','Q8 test tone enabled'
                    else:status,reason='AVAILABLE','Embedded channel reported; level unknown'
                elif type(actual)!=int or (k>=0 and not c):status,reason='UNKNOWN','Channel readback incomplete'
                elif k>=0:status,reason='AUDIO_LOST','Previously available embedded channel no longer reported'
                else:status,reason='NO_AUDIO','No embedded audio channel reported'
                rows.append(dict(id=f'{i}:{k}',interface_id=i,channel=k,name=name,status=status,reason=reason,sample_rate=rate if k in available else None,level_dbfs=None))
        for i,indices in self.expected.items():
            if i not in current:
                rows.extend(dict(id=f'{i}:{k}',interface_id=i,channel=k,name=self.names[i],status='UNKNOWN',reason='Input absent from current readback',sample_rate=None,level_dbfs=None) for k in sorted(indices))
        self.rows=sorted(rows,key=lambda r:(r['name'].casefold(),r['interface_id'],r['channel']));return self.rows
