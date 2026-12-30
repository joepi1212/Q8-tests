"""Two operator-labelled measurements, exported together; runs only on demand."""
import tkinter as tk
from diagnostic_redaction import write_diagnostic
from tkinter import ttk,filedialog
import threading,queue,time
from level_probe import candidates,collect,compare

class LevelProbePanel(tk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent,bg='#252a39',padx=12,pady=8);self.app=app;self.pending=False;self.results=queue.Queue();self.device=None;self.high=None;self.report=None;self.options={};self.selection=tk.StringVar();self.status=tk.StringVar(value='Research only: no level API verified.');self.closed=False
        tk.Label(self,text='Audio level research • read only',font=('Segoe UI',12,'bold'),bg='#252a39',fg='#f4f5fb').pack(anchor='w')
        tk.Label(self,text='Use a spare test input. Keep video and embedded audio active; change volume only, not mute. Frame writes and Companion must be OFF.',wraplength=650,justify='left',bg='#252a39',fg='#a2acc4').pack(anchor='w')
        self.combo=ttk.Combobox(self,textvariable=self.selection,state='readonly',width=36);self.combo.pack(anchor='w',pady=3);self.combo.bind('<<ComboboxSelected>>',lambda e:self.reset())
        row=tk.Frame(self,bg='#252a39');row.pack(fill='x');self.hi=ttk.Button(row,text='1. Capture higher level',command=lambda:self.capture('high'));self.hi.pack(side='left',padx=2);self.lo=ttk.Button(row,text='2. Capture lower level',command=lambda:self.capture('low'));self.lo.pack(side='left',padx=2);self.save=ttk.Button(row,text='3. Export comparison',command=self.export);self.save.pack(side='left',padx=2)
        tk.Label(self,textvariable=self.status,wraplength=650,justify='left',bg='#252a39',fg='#a2acc4').pack(anchor='w',pady=3)
    def reset(self):self.high=None;self.report=None;self.status.set('Select a spare input and capture the higher volume first.')
    def ready(self):
        a=self.app;return bool(a.device and a.online and time.monotonic()-a.last_readback<15 and not a.armed.get() and not a.remote_enabled.get() and not a.busy and not self.closed)
    def tick(self):
        a=self.app
        if self.device is not a.device:self.device=a.device;self.reset()
        if not self.pending:
            options={f'{name} ({i})':i for i,name in candidates(a.snap if a.device and a.online and time.monotonic()-a.last_readback<15 else {})}
            if options!=self.options:
                self.options=options;self.combo['values']=tuple(options)
                if self.selection.get() not in options:self.selection.set(next(iter(options),''));self.reset()
        try:
            device,phase,result,error=self.results.get_nowait();self.pending=False
            if device is a.device:
                if error:self.status.set('Probe failed: '+error)
                elif phase=='high':self.high=result;self.report=None;self.status.set(f'Higher capture: {len(result["responses"])}/3 replies. Lower source volume without muting, then capture lower.')
                elif self.high:
                    self.report=compare(self.high,result);self.status.set(f'Comparison ready: {self.report["numeric_change_count"]} numeric differences; carrier '+('stable.' if self.report['carrier_stable'] else 'changed or unverified. Restore normal volume.')+' Export JSON.')
            else:self.reset()
        except queue.Empty:pass
        ready=self.ready() and not self.pending and self.selection.get() in self.options
        self.combo.configure(state='disabled' if self.pending else 'readonly');self.hi.configure(state='normal' if ready else 'disabled');self.lo.configure(state='normal' if ready and self.high and self.high['interface_id']==self.options.get(self.selection.get()) else 'disabled');self.save.configure(state='normal' if self.report and not self.pending else 'disabled')
    def capture(self,phase):
        if self.pending or not self.ready() or self.selection.get() not in self.options:return
        d=self.app.device;i=self.options[self.selection.get()]
        if phase=='low' and (not self.high or self.high['interface_id']!=i):return
        if phase=='high':self.high=None;self.report=None
        self.pending=True;self.status.set('Reading three GET endpoints; no stream or routing changes…');self.tick()
        def work():
            try:self.results.put((d,phase,collect(d,i),None))
            except Exception as e:self.results.put((d,phase,None,type(e).__name__))
        threading.Thread(target=work,daemon=True).start()
    def export(self):
        if not self.report or self.pending:return
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.json',initialfile='Q8-Level-Comparison.json',filetypes=[('JSON','*.json')])
        if not path:return
        try:
            write_diagnostic(path, self.report, self.app)
            self.status.set('Comparison saved. Upload the JSON for analysis; restore your normal source volume.')
        except OSError:self.status.set('Unable to save comparison.')
