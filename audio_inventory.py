"""Read-only inventory from existing authenticated Q8 interface snapshots.
No speculative endpoint, network write, or inference of measured audio levels.
"""
import base64, binascii
from dataclasses import dataclass

def edid_audio(data):
    """True/False for valid EDID CTA audio advertisement; None for unavailable/unknown."""
    if not isinstance(data,str) or not data:return None
    try:b=base64.b64decode(data,validate=True)
    except (ValueError,binascii.Error):return None
    if len(b)<128 or b[:8]!=b'\x00\xff\xff\xff\xff\xff\xff\x00' or len(b)%128 or len(b)<128*(1+b[126]):return None
    unknown=False; found=False
    for n in range(1,b[126]+1):
        block=b[n*128:(n+1)*128]
        if block[0]!=2:unknown=True;continue
        if block[3]&0x40:found=True
        end=block[2]
        if end==0:continue
        if not 4<=end<=127:return None
        i=4
        while i<end:
            tag=block[i]>>5; length=block[i]&31;i+=1
            if i+length>end:return None
            if tag==1 and length>=3:found=True
            i+=length
    return True if found else None if unknown else False

@dataclass(frozen=True)
class Channel:
    interface: str
    source: str
    kind: str
    channel: str
    status: str
    edid: str
    sample: str

def inventory(snapshot):
    rows=[]
    for x in (snapshot or {}).get('interfaces',[]):
        if not isinstance(x,dict):continue
        a=x.get('audio');c=x.get('auxiliaryInfo',{}).get('connectorInfo',{})
        if not isinstance(a,dict) or not isinstance(c,dict):continue
        name=str(x.get('general',{}).get('name') or f'Input {x.get("interfaceId","?")}')
        # Explicit input identity and Q8 audio source flag; never infer RX from TX flows.
        direction=c.get('interfaceType'); audio_source=a.get('isAudioSource')==1
        if direction!=2 and not (direction is None and audio_source):continue
        if a.get('enable')!=1 or not audio_source:continue
        # Dante classification is conservative: only explicit reported labels, not numeric guesses.
        labels=' '.join(str(v) for v in (name,c.get('name',''),c.get('typeName',''),a.get('audioTypeName',''),a.get('name',''))).lower()
        dante='dante' in labels
        edid=edid_audio(x.get('fileInfo',{}).get('edidData'))
        active_video=x.get('state') in (1,2,7)
        # An audio-only source may have no video timing. Keep it visible without claiming Dante identity.
        kind='Dante RX (reported)' if dante else 'Embedded input' if active_video else 'Other reported audio input'
        if not dante and active_video and edid is False:continue
        if not dante and not active_video and not any(isinstance(ch,dict) and ch.get('state')==1 for ch in a.get('channelInfo',[]) or []):continue
        before=len(rows)
        for ch in a.get('channelInfo',[]) or []:
            if not isinstance(ch,dict) or ch.get('isValid')!=1 or ch.get('state')!=1:continue
            index=ch.get('channelIndex');actual=a.get('actualChannelNum')
            if not dante and active_video and isinstance(index,int) and isinstance(actual,int) and index>=actual:continue
            status='MUTED' if ch.get('isMute')==1 else 'TEST TONE' if ch.get('testAudioEnable')==1 else 'REPORTED ACTIVE'
            label=str(ch.get('channelLabel') or (f'CH {index+1}' if isinstance(index,int) else 'Channel'))
            if ch.get('connectLabel'):label+=' / '+str(ch['connectLabel'])
            rows.append(Channel(str(x.get('interfaceId','?')),name,kind,label,status,'Audio advertised' if edid is True else 'Not advertised' if edid is False else 'Unknown / N/A',f"{a['sampling']} kHz" if a.get('sampling') in (32,44.1,48,88.2,96,176.4,192) else 'Unknown'))
        if len(rows)==before and active_video and not dante:
            rows.append(Channel(str(x.get('interfaceId','?')),name,kind,'—','NO ACTIVE CHANNEL REPORTED','Audio advertised' if edid is True else 'Unknown / N/A','Unknown'))
    return tuple(sorted(rows,key=lambda r:(r.kind,r.source.casefold(),r.interface,r.channel)))
