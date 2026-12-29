"""Read-only AES67 discovery and independent, actual-sample meter banks."""
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import math,time,json,threading,queue
from matrix_probe import collect
from dataclasses import asdict
from dante_discovery import DanteDiscovery
from audio_diagnostics import q8_audio_report
from audio_discovery import Discovery,parse_sap
from audio_network import adapters,choose_adapter,route_address
from audio_multiflow import MonitorBank
from audio_meter import parse_sdp
from audio_rx_status import RxStatus
from audio_inventory import inventory
from embedded_tab import EmbeddedPanel
from level_probe_tab import LevelProbePanel
from offline_audio_tab import OfflineAudioPanel

BG='#171a25'; PANEL='#252a39'; TEXT='#f4f5fb'; MUTED='#a2acc4'
class AudioTab(tk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent,bg=BG);self.app=app;self.discovery=None;self.network={};self.bank=MonitorBank();self.panels={};self.choices=[];self.imports=[];self.closed=False;self.started=False;self.next_scan=0;self.last_choices=None;self.last_inventory=None;self.inventory_bars=[];self.auto_attempted=set();self.auto_errors=[];self.dante=None
        tk.Label(self,text='Input Audio',font=('Segoe UI',19,'bold'),bg=BG,fg=TEXT).pack(anchor='w')
        self.frame_label=tk.StringVar(value='Q8 frame: not connected');tk.Label(self,textvariable=self.frame_label,bg=BG,fg='#a4c9ff',font=('Segoe UI',10,'bold')).pack(anchor='w',pady=(2,4))
        tk.Label(self,text='Automatic embedded input status • control network only • no frame writes',bg=BG,fg=MUTED,wraplength=650,justify='left').pack(anchor='w',pady=(0,10))
        self.offline=OfflineAudioPanel(self,app);self.offline.pack(fill='x',pady=(0,8))
        self.embedded=EmbeddedPanel(self,app);self.embedded.pack(fill='x',pady=(0,8))
        self.level_probe=LevelProbePanel(self,app);self.level_probe.pack(fill='x',pady=(0,8))
        tools=tk.Frame(self,bg=BG);tools.pack(fill='x',pady=4)
        ttk.Button(tools,text='Export audio diagnostics',command=self.export_audio_diagnostics).pack(side='left',padx=4)
        self.network_visible=tk.BooleanVar(value=False)
        ttk.Checkbutton(tools,text='Optional network audio (AES67 / Dante)',variable=self.network_visible,command=self.toggle_network).pack(side='left',padx=4)
        self.legacy=tk.Frame(self,bg=BG)
        inv=tk.Frame(self.legacy,bg=PANEL,padx=12,pady=10);inv.pack(fill='x',pady=(0,10));inv.columnconfigure(0,weight=1)
        tk.Label(inv,text='Q8 audio inputs • automatic',font=('Segoe UI',13,'bold'),bg=PANEL,fg=TEXT).grid(row=0,column=0,sticky='w')
        self.inv_status=tk.StringVar(value='Waiting for connected frame readback');tk.Label(inv,textvariable=self.inv_status,bg=PANEL,fg=MUTED,wraplength=650,justify='left').grid(row=1,column=0,sticky='w')
        self.inv_body=tk.Frame(inv,bg=PANEL);self.inv_body.grid(row=2,column=0,sticky='ew',pady=4);self.inv_body.columnconfigure(1,weight=1)
        self.inv_empty=tk.Label(self.inv_body,text='No fresh audio channels reported.',bg=PANEL,fg=MUTED);self.inv_empty.grid(row=0,column=0,columnspan=3,sticky='w')
        tk.Label(inv,text='Gray / N/A = samples unavailable, not silence. These Q8 input rows are not linked to network streams unless a mapping is verified. Received-stream meters appear in the separate section above.',bg=PANEL,fg=MUTED,wraplength=650,justify='left').grid(row=3,column=0,sticky='w')
        f=tk.Frame(self.legacy,bg=PANEL,padx=12,pady=10);f.pack(fill='x',before=inv,pady=(0,8));f.columnconfigure(0,weight=1)
        self.auto_monitor=tk.BooleanVar(value=False);self.status=tk.StringVar(value='Discovery starts when this tab opens.');tk.Label(f,textvariable=self.status,bg=PANEL,fg=TEXT,wraplength=620,justify='left').grid(row=0,column=0,sticky='w',pady=(0,5))
        self.list=tk.Listbox(f,selectmode='extended',exportselection=False,height=5,bg='#171a25',fg=TEXT,selectbackground='#526bcf',highlightthickness=0,activestyle='none');self.list.grid(row=1,column=0,sticky='ew')
        sb=ttk.Scrollbar(f,orient='vertical',command=self.list.yview);sb.grid(row=1,column=1,sticky='ns');self.list.configure(yscrollcommand=sb.set)
        buttons=tk.Frame(f,bg=PANEL);buttons.grid(row=2,column=0,columnspan=2,sticky='ew',pady=(8,0))
        self.add_button=ttk.Button(buttons,text='Monitor selected',command=self.add_selected,state='disabled');self.add_button.pack(side='left',padx=2)
        ttk.Button(buttons,text='Monitor all discovered',command=self.add_all).pack(side='left',padx=2)
        ttk.Button(buttons,text='Refresh discovery',command=self.start_discovery).pack(side='left',padx=2)
        ttk.Button(buttons,text='Stop all',command=self.stop).pack(side='left',padx=2)
        ttk.Button(buttons,text='Import SDP…',command=self.load_sdp).pack(side='left',padx=2)
        ttk.Checkbutton(f,text='Automatically monitor all compatible advertised streams (may include other devices)',variable=self.auto_monitor,command=self.auto_changed).grid(row=3,column=0,columnspan=2,sticky='w',pady=(6,0))
        self.details=tk.StringVar(value='');tk.Label(f,textvariable=self.details,bg=PANEL,fg=MUTED,wraplength=650,justify='left').grid(row=4,column=0,columnspan=2,sticky='w')
        self.stats=tk.StringVar(value='No streams monitored.');tk.Label(self.legacy,textvariable=self.stats,bg=BG,fg=MUTED,wraplength=650,justify='left').pack(anchor='w',pady=(8,0),before=inv)
        self.body=tk.Frame(self.legacy,bg=BG);self.body.pack(fill='x',pady=8,before=inv)
        self.empty=tk.Label(self.body,text='No received audio streams. Q8 input status alone cannot drive a meter.',bg=BG,fg=MUTED);self.empty.pack(anchor='w',pady=8)
        tk.Label(self.legacy,text='Discovery lists compatible advertised AES67 flows on the local networks, not necessarily from the Q8. Announced does not mean signal present. Existing unicast Dante routes are not automatically readable. No playback or recording.',bg=BG,fg=MUTED,wraplength=650,justify='left').pack(anchor='w',pady=6)
        native=tk.Frame(self.legacy,bg=PANEL,padx=12,pady=10);native.pack(fill='x',before=f,pady=(0,8));native.columnconfigure(0,weight=1)
        tk.Label(native,text='Native Dante / network diagnostics',font=('Segoe UI',13,'bold'),bg=PANEL,fg=TEXT).grid(row=0,column=0,sticky='w')
        self.native_status=tk.StringVar(value='Discovery starts automatically on opening this tab.');tk.Label(native,textvariable=self.native_status,bg=PANEL,fg=MUTED,wraplength=650,justify='left').grid(row=1,column=0,sticky='w')
        self.native_devices=tk.StringVar(value='');tk.Label(native,textvariable=self.native_devices,bg=PANEL,fg=TEXT,wraplength=650,justify='left').grid(row=2,column=0,sticky='w',pady=4)
        self.direct_status=tk.StringVar(value='Q8 direct level telemetry: not verified.');tk.Label(native,textvariable=self.direct_status,bg=PANEL,fg='#a4c9ff',wraplength=650,justify='left').grid(row=3,column=0,sticky='w')
        ttk.Button(native,text='Export audio diagnostics',command=self.export_audio_diagnostics).grid(row=4,column=0,sticky='w',pady=(5,0))
        self.probe_queue=queue.Queue();self.probe_button=ttk.Button(native,text='Export Audio Matrix probe',command=self.export_matrix_probe);self.probe_button.grid(row=5,column=0,sticky='w',pady=(5,0))
        self.probe_status=tk.StringVar(value='Read-only one-shot Q8 request; no Dante network required.');tk.Label(native,textvariable=self.probe_status,bg=PANEL,fg=MUTED,wraplength=650,justify='left').grid(row=6,column=0,sticky='w')
        self.job=self.after(200,self.tick)
    def frame_host(self):
        d=getattr(self.app,'device',None);return getattr(d,'host',None) if d and getattr(self.app,'online',False) else None
    def start_discovery(self):
        if self.closed:return
        self.started=True;self.next_scan=time.monotonic()+10;self.auto_attempted.clear();self.auto_errors.clear()
        if self.discovery:self.discovery.close();self.discovery=None
        if self.dante:self.dante.close();self.dante=None
        try:
            self.network=adapters();route=route_address(self.frame_host())
            if route:self.network.setdefault(route,(0,'0.0.0.0'))
            if not self.network:raise OSError('No suitable network adapters found.')
            self.dante=DanteDiscovery(self.network)
            self.discovery=Discovery(self.network)
            self.status.set('Listening for AES67 announcements…')
        except Exception as e:self.status.set('Discovery unavailable • '+str(e))
        self.refresh_choices()
    def on_open(self):
        self.embedded.opened=True
    def toggle_network(self):
        if self.network_visible.get():
            self.legacy.pack(fill='x');self.start_discovery()
        else:
            self.stop();self.started=False
            if self.discovery:self.discovery.close();self.discovery=None
            if self.dante:self.dante.close();self.dante=None
            self.legacy.pack_forget()
    def embedded_status(self):return self.embedded.status()
    def network_status(self):
        # Only the actual receive bank may contribute; the offline lab is separate.
        now=time.monotonic()
        return [row for p in self.panels.values() if not p['meter'].stream.lab_only for row in p['telemetry'].snapshot(now,[n.get() for n in p['names']])]
    def reset_network_peaks(self,key):
        p=self.panels.get(key)
        if p:
            p['meter'].reset_hold();p['telemetry'].reset_peaks()

    def fresh_snapshot(self):
        d=getattr(self.app,'device',None)
        return getattr(self.app,'snap',{}) if d and getattr(self.app,'online',False) and time.monotonic()-getattr(self.app,'last_readback',0)<15 else None
    def update_native(self):
        route=route_address(self.frame_host())
        if self.dante:
            found,scanned,errors,last=self.dante.snapshot()
            if found:
                summary=f'{len({(x.instance,x.adapter,x.responder) for x in found})} Dante device advertisement(s) • native levels not implemented.'
            elif last is None:summary='Searching for Dante devices…'
            else:summary='No native Dante devices discovered. Audio LAN access or mDNS visibility may be missing.'
            self.native_status.set(summary+' • Q8 control adapter: '+(route or 'unknown')+' • searched: '+(', '.join(scanned) or 'none')+(f' • {len(errors)} adapter error(s)' if errors else ''))
            rows=sorted({f'{x.instance} • responder {x.responder} • local adapter {x.adapter}' for x in found})
            self.native_devices.set('\n'.join(rows[:8])+(f'\n… {len(rows)-8} more; see export' if len(rows)>8 else ''))
        else:
            self.native_status.set('Native discovery not running. Refresh discovery.');self.native_devices.set('')
        snap=self.fresh_snapshot()
        count=len(inventory(snap)) if snap is not None else 0
        self.direct_status.set(f'Q8 control readback: {count} audio rows • no verified direct level telemetry.' if snap is not None else 'Q8 control readback: waiting for fresh data.')
    def export_audio_diagnostics(self):
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.json',initialfile='Q8-Audio-Diagnostics.json',filetypes=[('JSON','*.json')])
        if not path:return
        try:
            snap=self.fresh_snapshot();found,scanned,errors,last=self.dante.snapshot() if self.dante else ([],[],{},None)
            report={'version':'0.8.2','frame_connected':bool(self.frame_host()),'fresh_readback':snap is not None,'control_adapter':route_address(self.frame_host()),'adapter_addresses':list(self.network),'native_services':[asdict(s) for s in found],'native_scanned':scanned,'native_errors':errors,'native_scan_completed':last is not None,'aes67_announced':sum(c[3]=='Announced' for c in self.choices),'monitored_streams':len(self.panels),'audio':q8_audio_report(snap),'embedded_status':self.embedded_status(),'received_audio':self.network_status()}
            with open(path,'w',encoding='utf-8') as f:json.dump(report,f,indent=2)
            messagebox.showinfo('Audio diagnostics','Saved. Contains local IPs and channel/device names, but no authentication or audio samples.',parent=self)
        except Exception as e:messagebox.showerror('Audio diagnostics',str(e),parent=self)
    def export_matrix_probe(self):
        device=getattr(self.app,'device',None)
        if not self.frame_host() or not device or self.fresh_snapshot() is None:
            self.probe_status.set('Connect and refresh the Q8 first.');return
        if getattr(self.app,'busy',False) and not getattr(self.app,'polling',False):
            self.probe_status.set('Controller busy. Retry when idle.');return
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.json',initialfile='Q8-Matrix-Probe.json',filetypes=[('JSON','*.json')])
        if not path:return
        if device is not getattr(self.app,'device',None) or not self.frame_host():return
        self.probe_button.configure(state='disabled');self.probe_status.set('Reading Audio Matrix and input audio (GET only)…')
        def worker():
            try:
                result=collect(device)
                self.probe_queue.put((device,path,result,None))
            except Exception as exc:self.probe_queue.put((device,path,None,type(exc).__name__))
        threading.Thread(target=worker,daemon=True).start()
    def finish_matrix_probe(self):
        try:device,path,result,error=self.probe_queue.get_nowait()
        except queue.Empty:return
        self.probe_button.configure(state='normal')
        if device is not getattr(self.app,'device',None):self.probe_status.set('Frame changed; probe discarded.');return
        if error:self.probe_status.set('Probe failed: '+error);return
        try:
            with open(path,'w',encoding='utf-8') as f:json.dump(result,f,indent=2)
            self.probe_status.set(f"Saved • {len(result['responses'])}/2 responses • {len(result['errors'])} errors. Upload JSON for analysis.")
        except OSError:self.probe_status.set('Could not save probe file.')
    def load_sdp(self):
        path=filedialog.askopenfilename(parent=self,filetypes=[('SDP session','*.sdp'),('All files','*.*')]);
        if not path:return
        try:
            with open(path,encoding='utf-8-sig') as f:text=f.read(65537)
            hint=not any(l.strip().startswith('a=source-filter:') for l in text.splitlines())
            source=''
            if hint:
                o=[l.split() for l in text.splitlines() if l.startswith('o=')]
                if len(o)!=1 or len(o[0])!=6 or o[0][3:5]!=['IN','IP4']:raise ValueError('SDP has no usable source address.')
                source=o[0][5]
            s=parse_sdp(text,source);self.imports.append((s,0,hint,'Imported'));self.refresh_choices()
        except Exception as e:messagebox.showerror('SDP import',str(e),parent=self)
    def refresh_choices(self):
        rows=list(self.imports)
        if self.discovery:
            for a,seen,idx in self.discovery.snapshot():rows.append((a.stream,idx,a.source_hint,'Announced'))
        # Preserve distinct ingress networks but avoid duplicate identical announcements.
        choices=list(dict.fromkeys(rows));keys=tuple(choices)
        if keys!=self.last_choices:
            selected={self.choices[i] for i in self.list.curselection() if i<len(self.choices)};self.choices=choices;self.last_choices=keys;self.list.delete(0,'end')
            for i,(s,idx,hint,kind) in enumerate(choices):
                self.list.insert('end',f'{s.name}  •  {s.channels} ch / L{s.bits}  •  {s.source}  •  {kind}'+(' (source inferred)' if hint else '')+(f' / NIC {idx}' if idx else ''))
                if choices[i] in selected:self.list.selection_set(i)
            self.add_button.configure(state='normal' if choices else 'disabled')
        if self.discovery:
            n=len({ip for _,ip in self.discovery.joined});err=self.discovery.error
            if err:self.status.set('Discovery error • '+err)
            elif not choices:self.status.set(f'Listening automatically on {n} adapter(s) • no compatible AES67 announcements yet.')
            else:self.status.set(f'{len(choices)} compatible stream announcement(s) / imports • {n} adapter(s) listening.')
            failures=getattr(self.discovery,'failures',[]);ignored=getattr(self.discovery,'ignored',0)
            self.details.set('Listening adapters: '+', '.join(sorted({ip for _,ip in self.discovery.joined}))+f' • Unsupported announcements: {ignored}'+(f' • {len(failures)} membership failures' if failures else '')+(' • '+ ' | '.join(self.auto_errors[-3:]) if self.auto_errors else ''))
        if self.auto_monitor.get():self.auto_add()
    def auto_changed(self):
        self.auto_attempted.clear();self.auto_errors.clear()
        if self.auto_monitor.get():self.auto_add()
    def auto_add(self):
        # Explicit opt-in only: announcements can belong to unrelated devices.
        for choice in self.choices:
            s,idx,hint,kind=choice
            if kind!='Announced' or choice in self.auto_attempted:continue
            self.auto_attempted.add(choice)
            try:self.add_choice(choice)
            except Exception as e:self.auto_errors.append(s.name+': '+str(e))
    def add_choice(self,choice):
        s,idx,hint,kind=choice;key=(s.group,s.port)
        if key in self.bank.flows:
            if self.bank.flows[key].stream!=s:raise ValueError('Multicast destination already in use by another monitored flow.')
            return
        ip=choose_adapter(s.source,self.network,idx,self.frame_host());m=self.bank.add(s,ip,self.network[ip][0]);self.make_panel(key,m,ip,hint)
    def add_all(self):
        self.list.selection_set(0,'end');self.add_selected()
    def add_selected(self):
        errors=[]
        for i in self.list.curselection():
            try:self.add_choice(self.choices[i])
            except Exception as e:errors.append(self.choices[i][0].name+': '+str(e))
        if errors:messagebox.showerror('Audio monitor','\n'.join(errors),parent=self)
    def make_panel(self,key,m,ip,hint):
        self.empty.pack_forget();s=m.stream;f=tk.Frame(self.body,bg=PANEL,padx=12,pady=8);f.pack(fill='x',pady=(0,8));f.columnconfigure(1,weight=1)
        title=tk.Label(f,text=s.name,bg=PANEL,fg=TEXT,font=('Segoe UI',13,'bold'));title.grid(row=0,column=0,columnspan=2,sticky='w')
        ttk.Button(f,text='Reset peaks',command=lambda:self.reset_network_peaks(key)).grid(row=0,column=2,sticky='e');ttk.Button(f,text='Stop',command=lambda:self.remove(key)).grid(row=0,column=3,sticky='e')
        status=tk.StringVar(value='WAITING FOR RTP');tk.Label(f,textvariable=status,bg=PANEL,fg='#a4c9ff',wraplength=620,justify='left').grid(row=1,column=0,columnspan=4,sticky='w')
        for c,t in enumerate(['Channel','Peak meter −60 to 0 dBFS','Peak / RMS / Hold','RX state']):tk.Label(f,text=t,bg=PANEL,fg=MUTED,font=('Segoe UI',9)).grid(row=2,column=c,sticky='w',padx=4,pady=4)
        rows=[];names=[]
        for i in range(s.channels):
            name=tk.StringVar(value=f'CH {i+1}');names.append(name);ttk.Entry(f,textvariable=name,width=14).grid(row=i+3,column=0,sticky='ew',padx=4,pady=4)
            cv=tk.Canvas(f,bg=PANEL,height=20,width=180,highlightthickness=0);cv.grid(row=i+3,column=1,sticky='ew',padx=4,pady=4);val=tk.StringVar(value='— / — / —');clip=tk.StringVar(value='—');tk.Label(f,textvariable=val,bg=PANEL,fg=TEXT,font=('Consolas',9),width=24).grid(row=i+3,column=2,sticky='e');clip_label=tk.Label(f,textvariable=clip,bg=PANEL,fg=TEXT,width=12);clip_label.grid(row=i+3,column=3);rows.append((cv,val,clip,clip_label));self.draw_row(rows[-1],None)
        self.panels[key]={'frame':f,'rows':rows,'status':status,'meter':m,'last':None,'telemetry':RxStatus(s),'hint':hint,'ip':ip,'names':names}
    def remove(self,key):
        self.bank.remove(key);p=self.panels.pop(key,None)
        if p:p['frame'].destroy()
        if not self.panels:self.empty.pack(anchor='w',pady=8)
    def stop(self):
        self.auto_monitor.set(False);self.auto_attempted.clear();self.auto_errors.clear();self.bank.close()
        for p in self.panels.values():p['frame'].destroy()
        self.panels.clear();self.empty.pack(anchor='w',pady=8);self.stats.set('No streams monitored.')
    @staticmethod
    def fmt(v):return '−∞' if v==-math.inf else f'{v:.1f}'
    def draw_row(self,row,value,rx=None):
        cv,txt,clip,*labels=row;cv.delete('all');w=max(20,cv.winfo_width(),int(cv.cget('width')) if cv.winfo_width()<2 else 0);num=30;peak=value[0] if value else -math.inf
        for j in range(num):
            threshold=-60+(j+1)*2;active=value is not None and peak>=threshold;color=('#de4654' if j>=28 else '#e5b34c' if j>=24 else '#37c983') if active else '#414963';cv.create_rectangle(j*w/num,2,(j+1)*w/num-2,18,fill=color,outline='')
        if value:
            p,r,h,c=value;txt.set(' / '.join(self.fmt(v) for v in (p,r,h)));clip.set(str(c))
        else:txt.set('— / — / —');clip.set('—')
        if rx is not None:
            clip.set(rx['status'].replace('_',' '))
            if labels:labels[0].configure(fg={'SIGNAL':'#37c983','LOW':'#e5b34c','CLIP':'#de4654','NO_PACKETS':'#de4654','ERROR':'#de4654'}.get(rx['status'],MUTED))
    @staticmethod
    def draw_unavailable(cv):
        cv.delete('all');w=max(20,cv.winfo_width(),int(cv.cget('width')) if cv.winfo_width()<2 else 0)
        for j in range(30):cv.create_rectangle(j*w/30,2,(j+1)*w/30-2,16,fill='#414963',outline='')
    def update_inventory(self):
        d=getattr(self.app,'device',None);fresh=bool(d and getattr(self.app,'online',False) and time.monotonic()-getattr(self.app,'last_readback',0)<15)
        rows=inventory(getattr(self.app,'snap',{})) if fresh else ()
        key=(fresh,getattr(d,'sn',None),rows)
        if key==self.last_inventory:return
        self.last_inventory=key
        for w in self.inv_body.winfo_children():w.destroy()
        self.inventory_bars=[]
        if not rows:tk.Label(self.inv_body,text='No fresh audio channels reported. Check frame connection and Live refresh.',bg=PANEL,fg=MUTED,wraplength=600,justify='left').grid(row=0,column=0,columnspan=3,sticky='w')
        for i,r in enumerate(rows):
            tk.Label(self.inv_body,text=f'{r.source} / {r.channel}',bg=PANEL,fg=TEXT,anchor='w',wraplength=220,justify='left').grid(row=2*i,column=0,sticky='w',padx=(0,8),pady=(5,0))
            cv=tk.Canvas(self.inv_body,bg=PANEL,height=18,width=190,highlightthickness=0);cv.grid(row=2*i,column=1,sticky='ew',padx=4,pady=(5,0))
            label=tk.Label(self.inv_body,text='N/A • no samples',bg=PANEL,fg=MUTED);label.grid(row=2*i,column=2,sticky='e',padx=4,pady=(5,0))
            tk.Label(self.inv_body,text=f'{r.kind} • {r.status} • {r.sample} • {r.edid}',bg=PANEL,fg=MUTED,wraplength=650,justify='left').grid(row=2*i+1,column=0,columnspan=3,sticky='w',pady=(0,3))
            self.draw_unavailable(cv);cv.bind('<Configure>',lambda event,c=cv:self.draw_unavailable(c));self.inventory_bars.append(cv)
        self.inv_status.set(f'{sum(r.channel!="—" for r in rows)} reported active channels • {sum(r.kind.startswith("Dante RX") for r in rows)} identifiable Dante RX • no direct level telemetry' if fresh else 'Connect frame / waiting for fresh readback. No cached channels shown.')
    def tick(self):
        if self.closed:return
        self.finish_matrix_probe()
        self.offline.tick()
        self.level_probe.tick()
        self.embedded.tick()
        d=getattr(self.app,'device',None);host=self.frame_host();self.frame_label.set('Q8 frame: '+str(getattr(d,'name',None) or host)+' • inherited connection' if host else 'Q8 frame: not connected • independent audio discovery available')
        if self.started:
            self.update_inventory()
            now=time.monotonic()
            if now>=self.next_scan:
                self.next_scan=now+10
                try:
                    current=adapters();route=route_address(host)
                    if route:current.setdefault(route,(0,'0.0.0.0'))
                    if current!=self.network or not self.discovery or self.discovery.error:self.start_discovery()
                except OSError:pass
            self.refresh_choices();self.update_native()
        live=0
        for key,p in self.panels.items():
            m=p['meter'];data=m.sample();err=self.bank.ports[key[1]].error
            p['telemetry'].update(data,err)
            rx=p['telemetry'].snapshot()
            if data['channels']:p['last']=(time.monotonic(),data['channels'])
            valid=data['live'] and not err;live+=int(valid)
            p['status'].set(('RECEIVER ERROR • '+err if err else 'RECEIVING RTP' if valid else 'NO CURRENT RTP')+f"  •  {data['packets']} packets  •  {data['gaps']} gaps"+('  •  inferred transmitter' if p['hint'] else ''))
            vals=p['telemetry'].values if valid else []
            if self.winfo_ismapped():
                for i,row in enumerate(p['rows']):self.draw_row(row,vals[i] if i<len(vals) and rx[i]['sample_valid'] else None,rx[i])
        if self.panels:self.stats.set(f'{live}/{len(self.panels)} streams receiving audio packets • {sum(p["meter"].stream.channels for p in self.panels.values())} channels selected')
        self.job=self.after(200,self.tick)
    def shutdown(self):
        self.level_probe.closed=True
        self.offline.shutdown()
        self.closed=True;self.after_cancel(self.job)
        if self.discovery:self.discovery.close();self.discovery=None
        if self.dante:self.dante.close();self.dante=None
        self.bank.close()
