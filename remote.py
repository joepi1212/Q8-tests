"""Loopback-only Companion HTTP bridge. No Tk access from HTTP threads."""
import json, secrets, threading, queue, hmac, uuid, re, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

def companion_header(token):
    return json.dumps({'Authorization':'Bearer '+token}, separators=(',', ':'))

class Bridge:
    def __init__(self,port=8765,token=None):
        self.token=token or secrets.token_urlsafe(24); self.queue=queue.Queue(maxsize=16); self.lock=threading.Lock(); self.status={}; self.status_at=0.; self.jobs={}; self.server=None; self.port=port; self.events=queue.Queue(maxsize=128)
    def publish(self,status):
        with self.lock:self.status=status;self.status_at=time.monotonic()
    def complete(self,jid,state,detail=''):
        if jid:
            with self.lock:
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
                        data=b.jobs.get(p.rsplit('/',1)[-1]); code=200 if data else 404; data=data or {'error':'Unknown job'}
                    else:code=404; data={'error':'Unknown endpoint'}
                self.reply(code,data)
            def do_POST(self):
                if not self.authorized():return self.reply(401,{'error':'Bearer token required'})
                p=urlsplit(self.path).path.strip('/').split('/')
                mvr=len(p)==5 and p[:3]==['api','v1','mvr'] and p[4]=='recall' and re.fullmatch('[a-f0-9]{32}',p[3])
                if not mvr and (len(p)!=5 or p[:3]!=['api','v1','groups'] or p[4] not in ('main','backup','toggle')):return self.reply(404,{'error':'Unknown endpoint'})
                with b.lock:
                    status=b.status; valid=any(g['id']==p[3] for g in status.get('mvr_presets',[])) and bool(status.get('mvr_context')) if mvr else p[3]=='all' or any(g['id']==p[3] for g in status.get('groups',[]))
                    if not valid:return self.reply(404,{'error':'Unknown group'})
                    if not status.get('remote_enabled') or not status.get('ready'):return self.reply(409,{'error':status.get('not_ready_reason') or 'Controller disarmed, offline or busy'})
                    jid=uuid.uuid4().hex; context=status.get('context'); b.jobs[jid]={'job':jid,'state':'queued','detail':''}
                    try:b.queue.put_nowait((jid,'mvr:'+p[3],status['mvr_context'],context) if mvr else (jid,p[3],p[4].upper(),context))
                    except queue.Full:b.jobs.pop(jid,None);return self.reply(503,{'error':'Queue full'})
                self.reply(202,{'job':jid,'state':'queued'})
        self.server=ThreadingHTTPServer(('127.0.0.1',self.port),Handler); self.server.daemon_threads=True; self.port=self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever,daemon=True).start()
    def stop(self):
        if self.server:self.server.shutdown(); self.server.server_close(); self.server=None
