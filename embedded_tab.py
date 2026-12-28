"""Primary embedded input status panel. No new network writes, no synthetic meters."""
import tkinter as tk
from tkinter import ttk
import time,queue,threading
from embedded_audio import InputAudioStatus,read_matrix,route_labels
BG='#171a25'; PANEL='#252a39'; TEXT='#f4f5fb'; MUTED='#a2acc4'
COLORS={'AVAILABLE':'#76e6b1','AUDIO_LOST':'#ff767f','VIDEO_LOST':'#ff767f','MUTED':'#e5b34c','TEST_TONE':'#e5b34c','NO_AUDIO':'#a2acc4','DISABLED':'#a2acc4','UNKNOWN':'#a2acc4'}
class EmbeddedPanel(tk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent,bg=PANEL,padx=12,pady=10);self.app=app;self.monitor=InputAudioStatus();self.result=queue.Queue();self.routes=None;self.route_device=None;self.route_time=0;self.pending=False;self.attempted=None;self.last=None;self.opened=False
        tk.Label(self,text='Embedded input audio • read only',font=('Segoe UI',14,'bold'),bg=PANEL,fg=TEXT).pack(anchor='w')
        self.summary=tk.StringVar(value='Connect to your Q8.');tk.Label(self,textvariable=self.summary,bg=PANEL,fg=MUTED,wraplength=690,justify='left').pack(anchor='w',pady=(3,6))
        tk.Label(self,text='Green = channel available, not proof of audible sound. Red = previously detected audio or video lost. Actual levels: unavailable.',bg=PANEL,fg=MUTED,wraplength=690,justify='left').pack(anchor='w',pady=(0,6))
        self.body=tk.Frame(self,bg=PANEL);self.body.pack(fill='x');self.body.columnconfigure(2,weight=1)
        self.route_status=tk.StringVar(value='Routing not read yet.');tk.Label(self,textvariable=self.route_status,bg=PANEL,fg=MUTED,wraplength=690,justify='left').pack(anchor='w',pady=(6,4))
        self.button=ttk.Button(self,text='Refresh audio routing (GET only)',command=self.request);self.button.pack(anchor='w')
    def status(self):
        d=getattr(self.app,'device',None);fresh=bool(d and self.app.online and time.monotonic()-self.app.last_readback<15)
        return self.monitor.update(d,getattr(self.app,'snap',None),fresh)
    def request(self):
        d=getattr(self.app,'device',None)
        if not d or not self.app.online or time.monotonic()-self.app.last_readback>=15:return
        if self.pending or self.app.busy:return
        self.pending=True;self.attempted=d;self.route_status.set('Reading matrix…');self.button.configure(state='disabled')
        def work():
            try:self.result.put((d,read_matrix(d),None))
            except Exception as e:self.result.put((d,None,type(e).__name__))
        threading.Thread(target=work,daemon=True).start()
    def tick(self):
        d=getattr(self.app,'device',None)
        if self.route_device is not d:self.routes=None;self.route_time=0;self.route_device=d
        try:
            device,routes,error=self.result.get_nowait();self.pending=False
            if device is d:
                self.routes=routes;self.route_time=time.monotonic() if routes is not None else 0
                if error:self.route_status.set('Routing read failed: '+error+'; retry manually.')
        except queue.Empty:pass
        fresh=bool(d and self.app.online and time.monotonic()-self.app.last_readback<15)
        self.button.configure(state='normal' if fresh and not self.pending and not self.app.busy else 'disabled')
        if self.opened and fresh and self.attempted is not d and not self.pending and not self.app.busy:self.request()
        rows=self.status();routes=self.routes if fresh else None
        # Routing is explicitly a snapshot; expire after 60 seconds and request only on demand thereafter.
        if routes is not None:
            age=int(time.monotonic()-self.route_time)
            self.route_status.set(f'Routing snapshot: {age}s old • refresh to verify current assignments.' if age<=60 else 'Routing snapshot expired • refresh to see assignments.')
            if age>60:routes=None
        elif not self.pending and not fresh:self.route_status.set('Routing unavailable until fresh frame readback.')
        elif not self.pending and self.attempted is not d:self.route_status.set('Routing not read yet.')
        snapshot=getattr(self.app,'snap',{})
        display=[(r,route_labels(routes,snapshot,r['interface_id'],r['channel'])) for r in rows]
        key=(fresh,display)
        if key==self.last:return
        self.last=key
        for w in self.body.winfo_children():w.destroy()
        available=sum(r['status']=='AVAILABLE' for r in rows);loss=sum(r['status'] in ('AUDIO_LOST','VIDEO_LOST') for r in rows)
        self.summary.set(f'{available} available • {loss} lost • {len(rows)} status rows • levels N/A' if fresh else 'Waiting for fresh frame readback • all channel status unknown')
        for j,t in enumerate(('Input / channel','Status','Routing snapshot')):tk.Label(self.body,text=t,bg=PANEL,fg=MUTED,font=('Segoe UI',9,'bold')).grid(row=0,column=j,sticky='w',padx=4,pady=4)
        for n,(r,rt) in enumerate(display,1):
            ch=r['channel'];s=r['status'];rate=r['sample_rate'];title=r['name']+(f' / CH {ch+1}' if ch>=0 else '')
            tk.Label(self.body,text=title+(f' • {rate:g} kHz' if rate else ''),bg=PANEL,fg=TEXT,wraplength=220,justify='left').grid(row=n,column=0,sticky='w',padx=4,pady=4)
            tk.Label(self.body,text='● '+s.replace('_',' '),bg=PANEL,fg=COLORS[s],font=('Segoe UI',10,'bold')).grid(row=n,column=1,sticky='w',padx=4,pady=4)
            tk.Label(self.body,text='N/A' if rt is None else ', '.join(rt) or 'Not routed',bg=PANEL,fg=MUTED,wraplength=250,justify='left').grid(row=n,column=2,sticky='w',padx=4,pady=4)
