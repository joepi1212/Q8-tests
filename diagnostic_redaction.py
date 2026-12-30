"""One non-mutating policy for Q8 diagnostic data, never operational state."""
import json
import re
from pathlib import Path

REDACTED = '[redacted]'
SENSITIVE = frozenset({
    'auth', 'authorization', 'token', 'accesstoken', 'refreshtoken', 'password',
    'passwd', 'secret', 'starttime', 'sn', 'serialnumber', 'apikey', 'privatekey',
    'credential', 'credentials', 'cookie', 'sessiontoken', 'pwd', 'sessionid',
    'ediddata', 'devicesn', 'framesn', 'nodesn',
})
_PARTS = ('token', 'password', 'passwd', 'credential', 'secret', 'auth',
          'cookie', 'url', 'uri', 'serial', 'apikey', 'privatekey', 'sessionid',
          'starttime', 'ediddata')
_UNSAFE = re.compile(
    r'://|\b(?:bearer|basic)\s+|[?&](?:key|signature|sig)='
    r'|(?:token|password|passwd|pwd|secret|authorization|auth|cookie|credential|'
    r'api[ _-]?key|private[ _-]?key|session[ _-]?id|start[ _-]?time|serial(?:[ _-]?number)?|\bsn)'
    r"""["']?\s*[:=]"""
    r'|\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+'
    r'|-----BEGIN [^\n]*PRIVATE KEY-----', re.I)


def redact(value, *, device=None, bridge=None):
    """Remove sensitive keys and replace unsafe strings, including live secrets."""
    known = tuple(v for v in (getattr(device, 'auth', None), getattr(device, 'sn', None),
                              getattr(bridge, 'token', None)) if isinstance(v, str) and v)

    def unsafe(text):
        return (len(text) > 256 or _UNSAFE.search(text) or
                any(secret in text for secret in known))

    def visit(obj):
        if isinstance(obj, dict):
            result = {}
            for key, item in obj.items():
                if isinstance(key, str):
                    name = re.sub('[^a-z0-9]', '', key.casefold())
                    if name in SENSITIVE or any(part in name for part in _PARTS) or unsafe(key):
                        continue
                result[key] = visit(item)
            return result
        if isinstance(obj, (list, tuple)):
            return [visit(item) for item in obj]
        if isinstance(obj, str) and unsafe(obj):
            return REDACTED
        return obj

    return visit(value)


def write_diagnostic(path, report, app):
    """Filter the entire payload, including derived fields, before opening a file."""
    context = dict(device=getattr(app, 'device', None), bridge=getattr(app, 'bridge', None))
    if isinstance(report.get('log'), str):
        # Preserve useful log lines without exporting a sensitive line verbatim.
        log = re.sub(r'-----BEGIN [^\n]*?PRIVATE KEY-----[\s\S]*?(?:-----END [^\n]*?PRIVATE KEY-----|\Z)',
                     REDACTED, report['log'], flags=re.I)
        report = {**report, 'log': log.splitlines()}
    safe = redact(report, **context)
    if isinstance(safe.get('log'), list):
        safe['log'] = '\n'.join(safe['log'])
    Path(path).write_text(json.dumps(safe, indent=2), encoding='utf-8')
