"""Native Multiviewer tab; original Go recall engine via private stdio, no server."""
import json, os, sys, subprocess, time, tkinter as tk
from tkinter import ttk, simpledialog, messagebox
from pathlib import Path
from q8_core import is_physical_q8
import physical_mvr as pm

RESEARCH='virtual1797011578425'
SCOPE='Local Q8 simulator '+RESEARCH
SCREENS=(4096,4097)
ENGINE_TIMEOUT_SECONDS = 15

def layers_for(snap,screen):
    return [l for l in snap.get('layers',[]) if l.get('layerIdObj',{}).get('type')==8 and l.get('layerIdObj',{}).get('sceneType')==2 and l.get('layerIdObj',{}).get('attachScreenId')==screen]

def matches_view(live,saved):
    # Same supported-property projection as the original Go engine (no active claim from last press).
    def sig(l):
        g=l.get('source',{}).get('general',{})
        return json.dumps({'window':l.get('window'),'source':{k:g.get(k) for k in ('sourceId','sourceType')},'border':l.get('border'),'UMD':l.get('UMD'),'aspectRatio':l.get('aspectRatio'),'enable':l.get('enable')},sort_keys=True)
    return bool(live and saved) and sorted(map(sig,live))==sorted(map(sig,saved))

def physical_match(live,saved):
    try:return bool(live and saved) and {l['layerId']:pm.projection(l) for l in live}=={l['layerId']:pm.projection(l) for l in saved}
    except (KeyError,TypeError):return False

def state_dir():
    return Path(os.environ.get('APPDATA') or Path.home()/'.config')/'Q8MultiviewerManager'

def read_state(directory):
    p=directory/'state.json'
    if not p.exists():return {'presets':[],'localRecovery':{}}
    data=json.loads(p.read_text(encoding='utf-8'))
    if not isinstance(data,dict) or not isinstance(data.get('presets'),list):raise ValueError('Invalid existing MVR state file; left unchanged.')
    return data

class StateCache:
    """Single-bank, Tk-thread-only cache. Treat returned data as read-only."""
    def __init__(self):
        self.version = None
        self._state = None
        self._error = None

    @staticmethod
    def signature(path):
        try:
            info = path.stat()
        except FileNotFoundError:
            return (path, None)
        # The engine can atomically replace state.json with the same timestamp.
        return (path, info.st_mtime_ns, info.st_size, info.st_dev, info.st_ino)

    def read(self, directory):
        path = directory / 'state.json'
        for _ in range(2):
            version = self.signature(path)
            if version != self.version:
                error = None
                state = None
                if version[1] is None:
                    state = {'presets': [], 'localRecovery': {}}
                else:
                    try:
                        state = read_state(directory)
                        if not all(isinstance(row, dict) for row in state['presets']):
                            raise ValueError('Invalid MVR preset entry.')
                    except ValueError as exc:
                        # A broken file must never publish old presets as current.
                        error = str(exc)
                    except FileNotFoundError:
                        continue
                    if self.signature(path) != version:
                        continue
                self.version, self._state, self._error = version, state, error
            if self._error is not None:
                raise ValueError(self._error)
            return self._state
        raise OSError('MVR state changed during read. Refresh the bank.')


def eligible(device):
    return bool(device and device.sn==RESEARCH and device.host=='127.0.0.1' and device.auth and device.port)

def request_engine(q,directory,exe=None):
    exe=exe or Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent))/'mvr-engine.exe'
    if not Path(exe).is_file():raise ValueError('Bundled MVR engine not found.')
    # No tokens on command line or log; original engine verifies identity independently.
    try:
        p = subprocess.run(
            [str(exe), str(directory)], input=json.dumps(q),
            text=True, encoding='utf-8', capture_output=True,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            timeout=ENGINE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired:
        # run() kills and waits for the child. A write may already have landed.
        raise RuntimeError(
            f'MVR helper timed out after {ENGINE_TIMEOUT_SECONDS:g} seconds. '
            'Result unknown. Refresh and verify the layout and presets before retrying.'
        ) from None
    try:r=json.loads(p.stdout)
    except ValueError:raise RuntimeError('MVR engine did not return valid JSON. Recovery may be available; refresh before trying again.')
    if p.returncode or 'error' in r:raise RuntimeError(r.get('error','MVR engine rejected request.'))
    return r

class MVRTab(tk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent,bg='#171a25');self.app=app;self.directory=state_dir(); self.project=tk.StringVar(); self.notice=tk.StringVar(value='Connect a Q8 to view current MVR layouts.'); self.key=None; self.rows={}; self.canvases={}; self.status={};self.action_buttons=[];self.last_device=None;self.selected_project=False;self.in_progress=False
        self.state_cache = StateCache()
        top=tk.Frame(self,bg='#171a25');top.pack(fill='x',pady=(0,8));tk.Label(top,text='Multiviewer presets',font=('Segoe UI',17,'bold'),bg='#171a25',fg='#f4f5fb').pack(side='left');ttk.Button(top,text='Refresh frame',command=app.refresh).pack(side='right');
        bar=tk.Frame(self,bg='#171a25');bar.pack(fill='x',pady=4);tk.Label(bar,text='Preset project (manual)',bg='#171a25',fg='#a2acc4').pack(side='left');self.project_box=ttk.Combobox(bar,textvariable=self.project,width=25);self.project_box.pack(side='left',padx=8);self.project_box.bind('<<ComboboxSelected>>',lambda e:self.render(force=True));self.project_box.bind('<Return>',lambda e:self.render(force=True));ttk.Button(bar,text='Load bank',command=lambda:self.render(force=True)).pack(side='left');
        tk.Label(self,textvariable=self.notice,bg='#171a25',fg='#e7ba80',anchor='w',wraplength=850,justify='left').pack(fill='x',pady=(2,8));
        panes=tk.Frame(self,bg='#171a25');panes.pack(fill='both',expand=True);panes.columnconfigure(0,weight=1,uniform='mvr');panes.columnconfigure(1,weight=1,uniform='mvr');panes.rowconfigure(0,weight=1)
        for i,s in enumerate(SCREENS):
            pane=tk.Frame(panes,bg='#252a39',padx=10,pady=8);pane.grid(row=0,column=i,sticky='nsew',padx=(0,5) if i==0 else (5,0));tk.Label(pane,text=f'MVR {i+1}',bg='#252a39',fg='#f4f5fb',font=('Segoe UI',14,'bold')).pack(anchor='w');st=tk.StringVar();self.status[s]=st;tk.Label(pane,textvariable=st,bg='#252a39',fg='#a2acc4').pack(anchor='w');c=tk.Canvas(pane,height=128,bg='#101725',highlightthickness=0);c.pack(fill='x',pady=5);self.canvases[s]=c;c.bind('<Configure>',lambda e,s=s:self.draw(s)); tools=tk.Frame(pane,bg='#252a39');tools.pack(fill='x');
            for label,action in [('Capture current','capture'),('Undo recall','undo')]:
                b=ttk.Button(tools,text=label,command=lambda s=s,a=action:self.action(s,a));b.pack(side='left',padx=2);self.action_buttons.append((b,s,action))
            wrap=tk.Frame(pane,bg='#252a39');wrap.pack(fill='both',expand=True,pady=6);cv=tk.Canvas(wrap,bg='#252a39',highlightthickness=0,height=105);cv.pack(side='left',fill='both',expand=True);sb=ttk.Scrollbar(wrap,orient='vertical',command=cv.yview);sb.pack(side='right',fill='y');cv.configure(yscrollcommand=sb.set);rows=tk.Frame(cv,bg='#252a39');win=cv.create_window((0,0),window=rows,anchor='nw');rows.bind('<Configure>',lambda e,cv=cv:cv.configure(scrollregion=cv.bbox('all')));cv.bind('<Configure>',lambda e,cv=cv,win=win:cv.itemconfigure(win,width=e.width));self.rows[s]=rows
        self.project.trace_add('write',lambda *_:self.render(force=True) if self.winfo_ismapped() else None)
        self.app.after(500,self.tick)
    def live(self):
        a=self.app;return bool(a.device and a.online and time.monotonic()-a.last_readback<15)
    def ready(self,action='recall',allow_stale=False,allow_no_project=False):
        a=self.app
        read_only=action in ('capture','rename','delete')
        return bool(a.device and a.online and (self.live() or (read_only and allow_stale)) and (eligible(a.device) or is_physical_q8(a.device)) and (read_only or a.armed.get()) and (not a.busy or a.polling) and not self.in_progress and (allow_no_project or self.project.get().strip()))
    def bank_directory(self):
        d=self.app.device;return pm.directory(self.directory,d) if is_physical_q8(d) else self.directory
    def bank_scope(self):
        d=self.app.device;return pm.scope(d) if is_physical_q8(d) else SCOPE
    def tick(self):
        if self.in_progress and not self.app.busy:self.in_progress=False
        if self.winfo_ismapped():self.render()
        self.app.after(500,self.tick)
    def draw(self,s):
        c=self.canvases[s];c.delete('all');w=max(c.winfo_width(),10);h=max(c.winfo_height(),10);ls=layers_for(self.app.snap,s) if self.live() else []
        # Reference coordinates, not live video. Scale to contain all reported windows.
        if not ls:c.create_text(w/2,h/2,text='No current MVR windows' if self.live() else 'No verified readback',fill='#9aacc5');return
        good=[l for l in ls if all(isinstance(l.get('window',{}).get(k),(float,int)) for k in ('x','y','width','height'))];maxx=max([1920]+[l['window']['x']+l['window']['width'] for l in good]);maxy=max([1080]+[l['window']['y']+l['window']['height'] for l in good]);scale=min((w-8)/maxx,(h-8)/maxy);ox=(w-maxx*scale)/2;oy=(h-maxy*scale)/2
        names={str(i.get('interfaceId')):i.get('general',{}).get('name') for i in self.app.snap.get('interfaces',[])}
        for i,l in enumerate(good):
            p=l['window'];x=ox+p['x']*scale;y=oy+p['y']*scale;ww=p['width']*scale;hh=p['height']*scale
            if ww<=0 or hh<=0:continue
            c.create_rectangle(x,y,x+ww,y+hh,fill=['#315c86','#315c56','#57476c','#45556d'][i%4],outline='#8299b5');g=l.get('source',{}).get('general',{});name=g.get('sourceName') or names.get(str(g.get('sourceId'))) or 'Source '+str(g.get('sourceId','?'))
            if ww>24 and hh>15:c.create_text(x+ww/2,y+hh/2,text=name,fill='white',font=('Segoe UI',8),width=max(10,int(ww)-4))
    def render(self,force=False):
        d=self.app.device;live=self.live(); ident=getattr(d,'sn',None)
        try:st=self.state_cache.read(self.bank_directory());err=''
        except Exception as e:st={'presets':[]};err=str(e)
        projects=sorted({p.get('project','') for p in st.get('presets',[]) if p.get('project') and p.get('frame')==self.bank_scope()});self.project_box.configure(values=projects)
        if ident!=self.last_device:
            self.last_device=ident
            self.project.set(projects[0] if len(projects)==1 else '')
        project=self.project.get().strip();ready=self.ready() and not err;capture_ready=self.ready('capture',allow_stale=True,allow_no_project=True) and not err;edit_ready=self.ready('rename',allow_stale=True) and not err
        key=(ident,live,ready,capture_ready,edit_ready,project,err,self.state_cache.version,tuple(json.dumps(layers_for(self.app.snap,s),sort_keys=True) for s in SCREENS))
        if key==self.key and not force:return
        self.key=key;self.notice.set(err or ('Original simulator • capture without arming; arm SIM WRITES for recall. Identity verified on every operation.' if eligible(d) else 'Physical Q8 • capture without arming; arm FRAME WRITES to recall. Recall uses existing window IDs only; no create/delete.' if live and is_physical_q8(d) else 'Connect the original research simulator via 127.0.0.1 to use saved MVR presets.'))
        for b,s,a in self.action_buttons:b.configure(state='normal' if (capture_ready if a=='capture' else ready and str(s) in (st.get('localRecovery') or {}) and st['localRecovery'][str(s)].get('project')==project) else 'disabled')
        for s in SCREENS:
            ls=layers_for(self.app.snap,s) if live else [];self.status[s].set(f'{len(ls)} windows • schematic / readback' if live else 'OFFLINE');self.draw(s)
            for w in self.rows[s].winfo_children():w.destroy()
            presets=[p for p in st.get('presets',[]) if p.get('screen')==s and p.get('project')==project and (p.get('frame')==self.bank_scope() or (eligible(d) and str(p.get('frame','')).startswith('Local simulator :')))]
            if not presets:tk.Label(self.rows[s],text='No saved presets in this project',bg='#252a39',fg='#a2acc4').pack(anchor='w',pady=8)
            for p in presets:
                row=tk.Frame(self.rows[s],bg='#252a39');row.pack(fill='x',pady=3);limitation=pm.recall_limitation(p,s) if is_physical_q8(d) else '';matched=not limitation and (eligible(d) or is_physical_q8(d)) and live and p['frame']==self.bank_scope() and (physical_match if is_physical_q8(d) else matches_view)(ls,p.get('layers',[])); tk.Label(row,text=p['name']+('  • MATCH' if matched else ''),bg='#252a39',fg='#76e6b1' if matched else '#f4f5fb',anchor='w').pack(side='left',fill='x',expand=True)
                a='recall' if p['frame']==self.bank_scope() else 'adopt-legacy';ttk.Button(row,text='Capture only' if limitation else 'Recall' if a=='recall' else 'Adopt',state='normal' if ready and not limitation else 'disabled',command=lambda s=s,a=a,p=p:self.action(s,a,p)).pack(side='right');
                if a=='recall':ttk.Button(row,text='Rename',state='normal' if edit_ready else 'disabled',command=lambda s=s,p=p:self.action(s,'rename',p)).pack(side='right',padx=2);ttk.Button(row,text='Delete',state='normal' if edit_ready else 'disabled',command=lambda s=s,p=p:self.action(s,'delete',p)).pack(side='right')
    def remote_state(self):
        if not self.live() or not is_physical_q8(self.app.device) or self.last_device!=self.app.device.sn:return [],None
        project=self.project.get().strip()
        if not project:return [],None
        try:st=self.state_cache.read(self.bank_directory())
        except Exception:return [],None
        scope=self.bank_scope(); rows=[]
        for p in st['presets']:
            if p.get('frame')!=scope or p.get('project')!=project or p.get('screen') not in SCREENS or pm.recall_limitation(p,p['screen']):continue
            ls=layers_for(self.app.snap,p['screen']);rows.append({'id':p['id'],'name':p['name'],'screen':p['screen'],'match':physical_match(ls,p.get('layers',[]))})
        return rows,scope+'|'+project
    def remote_recall(self,jid,pid,context):
        rows,ctx=self.remote_state()
        if context!=ctx or not self.ready() or not any(p['id']==pid for p in rows):
            self.app.bridge.complete(jid,'failed','MVR bank changed or writes not ready');return
        try:
            p=next(p for p in self.state_cache.read(self.bank_directory())['presets'] if p['id']==pid)
            self.action(p['screen'],'recall',p,jid=jid)
        except Exception as e:self.app.bridge.complete(jid,'failed',str(e))
    def reject(self,jid,reason):
        self.notice.set(reason);self.app.log('MVR rejected: '+reason)
        if jid:self.app.bridge.complete(jid,'failed',reason)
        else:messagebox.showerror('MVR preset',reason,parent=self.app)
    def operation_failed(self, message):
        # Called on the Tk thread before any error dialog opens.
        self.in_progress = False
        self.key = None
        self.notice.set(message)

    def action(self,s,action,p=None,jid=None):
        a=self.app;d=a.device
        if not jid and a.polling:
            project=self.project.get()
            if a.local_pending is not None:return self.reject(jid,'Another command is waiting for readback. Try again.')
            a.defer_local(lambda:self.action(s,action,p) if a.device is d and self.project.get()==project else self.reject(None,'MVR context changed; try again.'));return
        if not self.ready(action,allow_stale=True,allow_no_project=action=='capture'):
            return self.reject(jid,'MVR not ready. Connect to the correct frame, select a project, and arm writes only for recall.')
        project=self.project.get().strip();name=''
        if action=='capture' and not project:
            project=(simpledialog.askstring('MVR project','Enter the current show/project name:',parent=a) or '').strip()
            if not project:return
            if a.device is not d:return self.reject(jid,'Frame changed; try again.')
            self.project.set(project)
        if action in ('capture','rename'):
            name=simpledialog.askstring('MVR preset','Preset name:',initialvalue=p['name'] if p else '',parent=a)
            if not name or not name.strip():return
        if action=='delete' and not messagebox.askyesno('Delete preset','Delete this saved preset?',parent=a):return
        def submit():
            if a.device is not d or self.project.get().strip()!=project:
                return self.reject(jid,'Frame or project changed; try again.')
            if a.polling and not jid:
                if a.local_pending is not None:return self.reject(jid,'Another command is waiting for readback. Try again.')
                a.defer_local(submit);return
            if not self.ready(action,allow_stale=True) or a.busy:
                return self.reject(jid,'MVR no longer ready. Refresh the frame and try again.')
            q={'action':action,'screen':s,'project':project,'frame':'local','port':d.port,'token':d.auth,'name':name,'id':p['id'] if p else ''}
            directory=self.bank_directory()
            self.notice.set('Working: '+action+' • MVR '+str(s-4095));self.key=None
            def task():
                if is_physical_q8(d):return pm.operate(d,directory,q),None
                # Serial/boot check before the original engine performs its own UDP identity verification.
                from q8_core import token,BASE
                detail=d.api(BASE+'/node/open-detail',auth=False)['data']
                if detail.get('sn')!=d.sn or token(d.sn,detail.get('startTime'))!=d.auth:raise ValueError('Simulator identity changed; rediscover.')
                if action=='delete':request_engine(dict(q,action='identity'),self.directory)
                r=request_engine(q,self.directory);return d.snapshot(),r
            def done(result):
                self.in_progress=False
                a.snap,_=result;a.render();a.log('MVR '+str(s-4095)+' '+action+' completed.');self.render(force=True);self.notice.set('MVR '+str(s-4095)+' '+action+' completed. Readback refreshed.')
            self.in_progress=True
            a.run(task,done,jid=jid,quiet=bool(jid),on_error=self.operation_failed)
        submit()
