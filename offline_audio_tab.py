"""Opt-in offline audio lab, visually and logically separated from live sources."""
import math
import os
import queue
import threading
import tkinter as tk
from tkinter import ttk, filedialog

from offline_audio import OfflineAudioLab, RecordedStatus, MODES, channel_state
from capture_replay import scan_capture
from aes67_packet_tab import PacketLabWindow

BG='#171a25'; PANEL='#252a39'; TEXT='#f4f5fb'; MUTED='#a2acc4'; AMBER='#e5b34c'
COLORS={'SIGNAL':'#37c983','SILENT':MUTED,'CLIP':'#ff7777','NO PACKETS':'#ff7777','WAITING':AMBER,
        'AVAILABLE':'#37c983','AUDIO_LOST':'#ff7777','UNKNOWN':MUTED}

class OfflineAudioPanel(tk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent,bg=PANEL,padx=12,pady=10)
        self.app=app; self.engine=None; self.recording=None; self.rows=[]; self.result_queue=queue.Queue()
        self.closed=False; self.packet_window=None
        self.visible=tk.BooleanVar(value=False)
        self.mode=tk.StringVar(value=MODES[0])
        self.info=tk.StringVar(value='Offline: no live device, audio routing or network traffic.')
        head=tk.Frame(self,bg=PANEL);head.pack(fill='x')
        tk.Label(head,text='Dante audio development',bg=PANEL,fg=TEXT,font=('Segoe UI',13,'bold')).pack(side='left')
        ttk.Checkbutton(head,text='Offline lab',variable=self.visible,command=self.toggle).pack(side='right')
        tk.Label(self,textvariable=self.info,bg=PANEL,fg=AMBER,wraplength=680,justify='left').pack(anchor='w',pady=(4,0))
        self.body=tk.Frame(self,bg=PANEL)
        controls=tk.Frame(self.body,bg=PANEL);controls.pack(fill='x',pady=(6,3))
        self.start_button=ttk.Button(controls,text='Start simulated audio',command=self.start);self.start_button.pack(side='left',padx=(0,5))
        self.stop_button=ttk.Button(controls,text='Stop',command=self.stop,state='disabled');self.stop_button.pack(side='left',padx=5)
        ttk.Button(controls,text='Reset peaks',command=self.reset_peaks).pack(side='left',padx=5)
        ttk.Combobox(controls,values=MODES,textvariable=self.mode,state='readonly',width=16).pack(side='right')
        ttk.Button(self.body,text='32-channel local packet test…',command=self.open_packet_lab).pack(anchor='w',pady=(2,5))
        self.discovery=tk.StringVar(value='No simulated devices discovered.')
        tk.Label(self.body,textvariable=self.discovery,bg=PANEL,fg=AMBER,wraplength=680,justify='left').pack(anchor='w',pady=(2,7))
        self.meters=tk.Frame(self.body,bg=PANEL);self.meters.pack(fill='x');self.meters.columnconfigure(1,weight=1)
        for i,t in enumerate(('TEST RX','Peak (−60 to 0 dBFS)','Peak / RMS / Hold','Status')):
            tk.Label(self.meters,text=t,bg=PANEL,fg=MUTED,font=('Segoe UI',9)).grid(row=0,column=i,sticky='w',padx=3)
        for i in range(8):
            tk.Label(self.meters,text=f'SIM CH {i+1}',bg=PANEL,fg=TEXT).grid(row=i+1,column=0,sticky='w',padx=3,pady=3)
            cv=tk.Canvas(self.meters,width=140,height=19,bg=PANEL,highlightthickness=0);cv.grid(row=i+1,column=1,sticky='ew',padx=3,pady=3)
            txt=tk.Label(self.meters,text='— / — / —',width=22,bg=PANEL,fg=TEXT,font=('Consolas',9),anchor='e');txt.grid(row=i+1,column=2,sticky='e',padx=3)
            state=tk.Label(self.meters,width=12,text='STOPPED',bg=PANEL,fg=MUTED,anchor='w');state.grid(row=i+1,column=3,sticky='w')
            self.rows.append((cv,txt,state))
            self.draw(self.rows[-1],None,'STOPPED')
        self.stats=tk.StringVar(value='')
        tk.Label(self.body,textvariable=self.stats,bg=PANEL,fg=MUTED,wraplength=680,justify='left').pack(anchor='w',pady=5)
        ttk.Separator(self.body).pack(fill='x',pady=8)
        tk.Label(self.body,text='Recorded Q8 status • not audio levels',bg=PANEL,fg=TEXT,font=('Segoe UI',12,'bold')).pack(anchor='w')
        rbuttons=tk.Frame(self.body,bg=PANEL);rbuttons.pack(fill='x',pady=4)
        for name in ('Available','Source muted','Restored','Stale'):
            ttk.Button(rbuttons,text=name,command=lambda n=name:self.replay(n)).pack(side='left',padx=(0,5))
        self.replay_info=tk.StringVar(value='Select Available, then Source muted and Restored to replay the recorded input states.')
        tk.Label(self.body,textvariable=self.replay_info,bg=PANEL,fg=MUTED,wraplength=680,justify='left').pack(anchor='w',pady=3)
        self.replay_rows=tk.Frame(self.body,bg=PANEL);self.replay_rows.pack(fill='x')
        ttk.Separator(self.body).pack(fill='x',pady=8)
        tk.Label(self.body,text='Wireshark capture • offline discovery replay',bg=PANEL,fg=TEXT,font=('Segoe UI',12,'bold')).pack(anchor='w')
        self.capture_button=ttk.Button(self.body,text='Analyze PCAPNG…',command=self.import_capture);self.capture_button.pack(anchor='w',pady=4)
        self.capture_info=tk.StringVar(value='Recorded Q8-Dante-Audio capture: 13,880 packets; no recognized IPv4 Dante mDNS or AES67 SAP announcements. No verified PCM.')
        tk.Label(self.body,textvariable=self.capture_info,bg=PANEL,fg=MUTED,wraplength=680,justify='left').pack(anchor='w',pady=4)

    def offline_allowed(self):
        return not getattr(self.app,'device',None) and not self.app.armed.get() and not self.app.remote_enabled.get()

    def toggle(self):
        if self.visible.get():
            self.body.pack(fill='x',pady=(3,0))
        else:
            self.stop();self.body.pack_forget()

    def start(self):
        if not self.offline_allowed():
            self.info.set('Offline lab requires no connected frame, writes OFF and Companion OFF.')
            return
        if getattr(self,'packet_window',None):self.packet_window.close();self.packet_window=None
        self.engine=OfflineAudioLab()
        self.info.set('SIMULATION ONLY • generated PCM • not a Q8 or live Dante signal')
        self.discovery.set(f'{len(self.engine.devices)} simulated device • {len(self.engine.streams)} discovered AES67 test flows • 8 channels • 48 kHz / 24-bit')
        self.start_button.configure(state='disabled');self.stop_button.configure(state='normal')

    def open_packet_lab(self):
        if not self.offline_allowed():
            self.info.set('Packet test requires no frame, writes OFF and Companion OFF.')
            return
        self.stop()
        self.packet_window=PacketLabWindow(self)

    def reset_peaks(self):
        if self.engine:self.engine.reset_peaks()

    def stop(self):
        if getattr(self,'packet_window',None):self.packet_window.close();self.packet_window=None
        self.engine=None
        self.start_button.configure(state='normal');self.stop_button.configure(state='disabled')
        self.info.set('Offline: no live device, audio routing or network traffic.')
        self.discovery.set('No simulated devices discovered.');self.stats.set('')
        for row in self.rows:self.draw(row,None,'STOPPED')

    @staticmethod
    def fmt(v):
        return '−∞' if v==-math.inf else f'{v:.1f}'

    def draw(self,row,value,state):
        cv,txt,label=row;cv.delete('all');w=max(20,cv.winfo_width(),int(cv.cget('width')) if cv.winfo_width()<2 else 0)
        peak=value[0] if value else -math.inf
        for j in range(30):
            x=j*w/30
            active=peak>=-60+(j+1)*2
            color=('#de4654' if j>=28 else '#e5b34c' if j>=24 else '#37c983') if active else '#414963'
            cv.create_rectangle(x,2,(j+1)*w/30-1,17,fill=color,outline='')
        txt.configure(text=' / '.join(self.fmt(x) for x in value[:3]) if value is not None else '— / — / —')
        label.configure(text=state,fg=COLORS.get(state,MUTED))

    def replay(self,mode):
        if self.recording is None or mode=='Available':
            self.recording=RecordedStatus()
            if mode!='Available':self.recording.replay('Available')
        rows=self.recording.replay(mode)
        self.replay_info.set(f'RECORDED • {mode} • {len(rows)} channels • no recorded amplitude data')
        for w in self.replay_rows.winfo_children():w.destroy()
        for r in rows:
            row=tk.Frame(self.replay_rows,bg=PANEL);row.pack(fill='x')
            tk.Label(row,text=f"{r['name']} / CH {r['channel']+1}",bg=PANEL,fg=TEXT).pack(side='left')
            tk.Label(row,text=r['status']+'  •  level N/A',bg=PANEL,fg=COLORS.get(r['status'],MUTED)).pack(side='right')

    def import_capture(self):
        path=filedialog.askopenfilename(parent=self,filetypes=[('Wireshark PCAPNG','*.pcapng')])
        if not path:return
        self.capture_button.configure(state='disabled');self.capture_info.set('Reading capture locally…')
        def worker():
            try:
                report=scan_capture(path)
                self.result_queue.put((os.path.basename(path),report,None))
            except (OSError,ValueError) as exc:
                self.result_queue.put((os.path.basename(path),None,str(exc)))
        threading.Thread(target=worker,daemon=True).start()

    def tick(self):
        if self.closed:return
        try:
            name,report,error=self.result_queue.get_nowait()
        except queue.Empty:
            pass
        else:
            self.capture_button.configure(state='normal')
            if error:self.capture_info.set('Capture not analyzed: '+error)
            else:
                details=[]
                for flow in report['recorded_pcm']:
                    channel_text=', '.join(f"CH {c['channel']}: "+('silent' if c['digital_silence'] else f"{c['peak_dbfs']:.1f} dBFS peak") for c in flow['channels'])
                    details.append(f"RECORDED • {flow['name']} ({flow['packets']} packets): {channel_text}"+(' • packet limit reached' if flow['packet_limit_reached'] else ''))
                self.capture_info.set(f"{name} • {report['packets']:,} packets • {report['udp_ipv4']:,} IPv4 UDP • "
                  f"{len(report['dante_services'])} Dante service advertisements • {len(report['aes67_announcements'])} compatible AES67 announcements. "
                  +report['meter_status']+('\n'+'\n'.join(details) if details else ''))
        window=getattr(self,'packet_window',None)
        if window:
            if window.closed:self.packet_window=None
            elif not self.offline_allowed() or not self.visible.get() or not self.winfo_ismapped():
                window.close();self.packet_window=None
            else:window.poll()
        if self.engine is None:return
        if not self.offline_allowed() or not self.visible.get() or not self.winfo_ismapped():
            self.stop();return
        blocks=self.engine.step(self.mode.get())
        for j,block in enumerate(blocks):
            for i in range(4):
                value=block['channels'][i] if i<len(block['channels']) else None
                self.draw(self.rows[j*4+i],value,channel_state(value,block['live']))
        self.stats.set(f"SIMULATED • {sum(d['packets'] for d in blocks):,} packets received • "
                       f"{sum(d['gaps'] for d in blocks):,} sequence gaps • "
                       f"{sum(c[3] for d in blocks for c in d['channels']):,} clipped samples in last block")

    def shutdown(self):
        self.closed=True;self.engine=None
        if self.packet_window:self.packet_window.close();self.packet_window=None
