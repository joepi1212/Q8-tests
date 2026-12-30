"""Summarize only existing Q8 readback, not additional device requests.
No raw snapshots, authentication, EDIDs or audio content in the export.
"""
from audio_inventory import inventory
from dataclasses import asdict
from diagnostic_redaction import redact

def q8_audio_report(snapshot):
    inputs=[]
    for x in (snapshot or {}).get('interfaces',[]):
        if not isinstance(x,dict):continue
        a=x.get('audio');c=x.get('auxiliaryInfo',{}).get('connectorInfo',{})
        if not isinstance(a,dict) or not isinstance(c,dict):continue
        if c.get('interfaceType')!=2 and not (c.get('interfaceType') is None and a.get('isAudioSource')==1):continue
        a=redact(a)
        channels=[ch for ch in (a.get('channelInfo') or []) if isinstance(ch,dict)]
        inputs.append({'name':str(x.get('general',{}).get('name') or x.get('interfaceId','?')),'interface_id':x.get('interfaceId'),'video_state':x.get('state'),'audio_enabled':a.get('enable'),'audio_source':a.get('isAudioSource'),'reported_channel_count':a.get('actualChannelNum'),'sample_rate':a.get('sampling'),'audio_fields':sorted(a.keys()),'channel_fields':sorted({k for ch in channels for k in ch}), 'channels':[{k:ch[k] for k in ('channelIndex','channelLabel','state','isValid','isMute','testAudioEnable') if k in ch} for ch in channels]})
    return redact({'input_audio':inputs,'active_inventory':[asdict(r) for r in inventory(snapshot)],'direct_meter_status':'No verified Q8 level endpoint; field names alone are not measurements.'})
