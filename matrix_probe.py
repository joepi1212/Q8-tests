"""One-shot read-only Audio Matrix diagnostics. No write commands."""
from datetime import datetime, timezone
from urllib.parse import urlencode
from q8_core import BASE, INPUTS

from diagnostic_redaction import SENSITIVE, redact

sanitize = redact  # Backwards-compatible probe API.

def collect(device):
    # PixelFlow uses device nodeId, falling back to 1. Single-frame probe.
    node=1
    report={'probe_version':'1','utc':datetime.now(timezone.utc).isoformat(),'node_id':node,'node_id_source':'PixelFlow default for single frame','responses':{},'errors':{}}
    for key,path in [('matrix',BASE+'/audio/matrix-detail?'+urlencode({'nodeId':node})),('embedded_inputs',INPUTS)]:
        try:
            result=device.api(path,method='GET')
            if key=='embedded_inputs':
                data=result.get('data',{}); rows=data.get('list',[])
                if not isinstance(rows,list):raise ValueError('Missing input list')
                result={'totalCount':data.get('totalCount',len(rows)),'inputs':[{'interfaceId':x.get('interfaceId'),'name':x.get('general',{}).get('name'),'state':x.get('state'),'connectorInfo':x.get('auxiliaryInfo',{}).get('connectorInfo'),'audio':x.get('audio')} for x in rows if isinstance(x,dict) and isinstance(x.get('audio'),dict)]}
            report['responses'][key]=result
        except Exception as exc:
            # Do not export arbitrary exception messages that could contain secrets.
            report['errors'][key]={'type':type(exc).__name__,'http_status':getattr(exc,'code',None)}
    return redact(report, device=device)
