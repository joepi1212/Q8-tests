"""Loopback-only Companion HTTP bridge. No Tk access from HTTP threads."""
from collections import deque
import time
import json, secrets, threading, queue, hmac, uuid, re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

def companion_header(token):
    return json.dumps({'Authorization':'Bearer '+token}, separators=(',', ':'))

# Local IPC only. Convert the optional sender deadline to monotonic time once.
QUEUE_SECONDS = 1.5
EXPIRED = 'Command expired before execution. No command sent to the Q8.'


class CommandQueue:
    """Bounded FIFO with the original four-field interface for consumers."""
    def __init__(self, bridge):
        self.bridge = bridge
        self.items = deque()
        self.maxsize = 16

    def put_nowait(self, item, *, deadline=None):
        b = self.bridge
        with b.lock:
            b.expire()
            if len(self.items) >= self.maxsize:
                raise queue.Full
            limit = time.monotonic() + QUEUE_SECONDS
            b.deadlines[item[0]] = limit if deadline is None else min(limit, deadline)
            self.items.append(item)

    put = put_nowait

    def get_nowait(self):
        with self.bridge.lock:
            self.bridge.expire()
            if not self.items:
                raise queue.Empty
            return self.items.popleft()

    def qsize(self):
        with self.bridge.lock:
            self.bridge.expire()
            return len(self.items)

    def empty(self):
        return self.qsize() == 0


class Bridge:
    def __init__(self,port=8765,token=None):
        self.token=token or secrets.token_urlsafe(24); self.lock=threading.RLock(); self.deadlines={}; self.queue=CommandQueue(self); self.status={}; self.status_at=0.; self.jobs={}; self.server=None; self.port=port; self.events=queue.Queue(maxsize=128)
    def expire(self):
        # Called on ticks and HTTP requests, including while Tk is blocked.
        with self.lock:
            now = time.monotonic()
            stale = {jid for jid, limit in self.deadlines.items() if now >= limit}
            if not stale:
                return
            self.queue.items = deque(row for row in self.queue.items if row[0] not in stale)
            for jid in stale:
                self.complete(jid, 'failed', EXPIRED)

    def begin(self, jid):
        # Claim once, immediately before the worker starts device operations.
        with self.lock:
            self.expire()
            if self.deadlines.pop(jid, None) is None:
                return False
            self.jobs[jid] = {'job': jid, 'state': 'running', 'detail': ''}
            return True

    def publish(self,status):
        with self.lock:self.status=status;self.status_at=time.monotonic()
    def complete(self,jid,state,detail=''):
        if jid:
            with self.lock:
                self.deadlines.pop(jid, None)
                self.jobs[jid]={'job':jid,'state':state,'detail':detail}
                while len(self.jobs)>128:self.jobs.pop(next(iter(self.jobs)))
    def start(self):
        b=self
        class Handler(BaseHTTPRequestHandler):
            def log_message(self,*args): pass
            def setup(self):
                super().setup(); self.connection.settimeout(3)
            def reply(self,code,data):
                # Log POST results and failed GETs; never record raw headers, query strings or arbitrary paths.
                if self.command=='POST' or code>=400:
                    parts=urlsplit(self.path).path.strip('/').split('/')
                    direction=parts[-1] if parts and parts[-1] in ('main','backup','toggle','status') else 'unknown'
                    route=('ALL ' if len(parts)==5 and parts[3]=='all' else '')+direction.upper()
                    detail=data.get('error',data.get('state',''))
                    try:b.events.put_nowait((self.command,route,code,detail))
                    except queue.Full:pass
                raw=json.dumps(data).encode(); self.send_response(code); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.send_header('Cache-Control','no-store'); self.end_headers(); self.wfile.write(raw)
            def authorized(self):
                return hmac.compare_digest(self.headers.get('Authorization','').encode(),('Bearer '+b.token).encode())
            def do_GET(self):
                p=urlsplit(self.path).path
                if not self.authorized():return self.reply(401,{'error':'Bearer token required'})
                with b.lock:
                    if p=='/api/v1/status':
                        data=b.status; code=200
                        # A hung GUI must never leave received level feedback looking live.
                        if data.get('audio_rx') and time.monotonic()-b.status_at>1.25:
                            data={**data,'audio_rx':[{**row,'fresh':False,'sample_valid':False,
                                'status':'STALE','peak_dbfs':None,'rms_dbfs':None,'hold_dbfs':None,
                                'full_scale_samples':0} for row in data['audio_rx']]}
                    elif p.startswith('/api/v1/groups/') and p.endswith('/status'):
                        gid=p.split('/')[-2]
                        group=next((g for g in b.status.get('groups',[]) if g['id']==gid),None)
                        if gid=='all':group={'id':'all','name':'ALL NATIVE GROUPS','state':b.status.get('global_state','UNKNOWN')}
                        code=200 if group else 404; data={**group,'online':b.status.get('online',False),'ready':b.status.get('ready',False),'remote_enabled':b.status.get('remote_enabled',False)} if group else {'error':'Unknown group'}
                    elif p.startswith('/api/v1/jobs/'):
                        b.expire()
                        data=b.jobs.get(p.rsplit('/',1)[-1]); code=200 if data else 404; data=data or {'error':'Unknown job'}
                    else:code=404; data={'error':'Unknown endpoint'}
                self.reply(code,data)
            def do_POST(self):
                if not self.authorized():return self.reply(401,{'error':'Bearer token required'})
                p=urlsplit(self.path).path.strip('/').split('/')
                if (len(p)!=5 or p[:3]!=['api','v1','groups'] or p[4] not in ('main','backup','toggle')):return self.reply(404,{'error':'Unknown endpoint'})
                deadline = time.monotonic() + QUEUE_SECONDS
                headers = self.headers.get_all('X-Q8-Deadline-Ms', [])
                if headers:
                    if len(headers) != 1 or not re.fullmatch(r'[0-9]{1,15}', headers[0]):
                        return self.reply(400, {'error': 'Invalid command deadline'})
                    deadline = min(deadline, time.monotonic() + int(headers[0])/1000 - time.time())
                error = None
                with b.lock:
                    status = b.status
                    valid = (
                             p[3] == 'all' or any(g['id'] == p[3] for g in status.get('groups', [])))
                    if time.monotonic() >= deadline:
                        error = (408, EXPIRED)
                    elif not valid:
                        error = (404, 'Unknown group')
                    elif not status.get('remote_enabled') or not status.get('ready'):
                        error = (409, status.get('not_ready_reason') or 'Controller disarmed, offline or busy')
                    else:
                        jid = uuid.uuid4().hex
                        gid = p[3]
                        target = p[4].upper()
                        try:
                            b.queue.put_nowait((jid, gid, target, status.get('context')), deadline=deadline)
                            b.jobs[jid] = {'job': jid, 'state': 'queued', 'detail': ''}
                        except queue.Full:
                            error = (503, 'Queue full')
                if error:
                    return self.reply(error[0], {'error': error[1]})
                self.reply(202,{'job':jid,'state':'queued'})
        self.server=ThreadingHTTPServer(('127.0.0.1',self.port),Handler); self.server.daemon_threads=True; self.port=self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
    def stop(self):
        if self.server:self.server.shutdown(); self.server.server_close(); self.server=None
