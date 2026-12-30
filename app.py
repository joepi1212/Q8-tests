import tkinter as tk
from diagnostic_redaction import write_diagnostic
from tkinter import ttk,messagebox,simpledialog,filedialog
import threading,copy,json,time,sys,shutil,os,uuid
from pathlib import Path
from datetime import datetime
from q8_core import *
from groups import *
from remote import Bridge, companion_header
from mvr_tab import MVRTab
from audio_tab import AudioTab
import queue
from frame_discovery import LOCAL_LABEL, connection_target, selected_device, discover_frames

BG='#171a25'; PANEL='#252a39'; TEXT='#f4f5fb'; MUTED='#a2acc4'; GREEN='#207b60'; BACKUP_RED='#c8343f'; BLUE='#526bcf'; DISABLED='#393e50'; RED='#a23d4b'
class Pill(tk.Canvas):
    """Rounded, keyboard-accessible desktop control with explicit disabled state."""
    def __init__(self,parent,text,command,color=BLUE,width=130,height=42,state='normal',bg=BG,**kwargs):
        super().__init__(parent,width=width,height=height,bg=bg,highlightthickness=0,bd=0,takefocus=1,**kwargs)
        self.caption=text; self.action=command; self.color=color; self.enabled=state!='disabled'; self.hover=False; self.focused=False
        self.bind('<Configure>',lambda e:self.draw()); self.bind('<Enter>',lambda e:self._hover(True)); self.bind('<Leave>',lambda e:self._hover(False)); self.bind('<Button-1>',self.invoke); self.bind('<Return>',self.invoke); self.bind('<space>',self.invoke); self.bind('<FocusIn>',lambda e:self._focus(True)); self.bind('<FocusOut>',lambda e:self._focus(False)); self.draw()
    def _hover(self,on): self.hover=on; self.draw()
    def _focus(self,on): self.focused=on; self.draw()
    def invoke(self,event=None):
        if self.enabled: self.action()
    def configure(self,cnf=None,**kw):
        if cnf is not None: return super().configure(cnf,**kw)
        if set(kw)=={'state'} and self.enabled==(kw['state']!='disabled'):return
        if 'state' in kw: self.enabled=kw.pop('state')!='disabled'
        if 'text' in kw: self.caption=kw.pop('text')
        if 'color' in kw: self.color=kw.pop('color')
        if kw: super().configure(**kw)
        self.draw()
    config=configure
    def draw(self):
        if not hasattr(self,'caption'):return
        self.delete('all'); w=max(self.winfo_width(),int(self.cget('width')) if self.winfo_width()<2 else 0); h=max(self.winfo_height(),int(self.cget('height')) if self.winfo_height()<2 else 0); r=min(18,h/2-2,w/2-2)
        fill=self.color if self.enabled or getattr(self,'show_disabled_color',False) else DISABLED
        if self.enabled and self.hover:
            fill='#'+''.join(f'{min(255,int(fill[i:i+2],16)+18):02x}' for i in (1,3,5))
        pts=[2+r,2,w-2-r,2,w-2,2,w-2,2+r,w-2,h-2-r,w-2,h-2,w-2-r,h-2,2+r,h-2,2,h-2,2,h-2-r,2,2+r,2,2]
        self.create_polygon(pts,smooth=True,splinesteps=24,fill=fill,outline='#b9ccff' if self.focused else fill,width=2)
        self.create_text(w/2,h/2,text=self.caption,fill=TEXT if self.enabled else MUTED,font=('Segoe UI',11,'bold'))
class StateToggle(Pill):
    """A persistent BooleanVar-backed control; colour and label always reflect the setting."""
    def __init__(self,parent,label,variable,command=None,width=215,**kwargs):
        self.variable=variable; self.label_text=label; self.on_change=command
        super().__init__(parent,'',self.flip,width=width,**kwargs)
        self._trace_id=variable.trace_add('write',self.sync)
        self.bind('<Destroy>',self._detach,add='+'); self.sync()
    def sync(self,*_):
        on=self.variable.get()
        self.configure(text=f'{self.label_text}  •  {"ON" if on else "OFF"}',color=GREEN if on else RED)
    def flip(self):
        self.variable.set(not self.variable.get())
        if self.on_change:self.on_change()
    def _detach(self,event):
        if event.widget is self:
            try:self.variable.trace_remove('write',self._trace_id)
            except tk.TclError:pass
class App(tk.Tk):
    def __init__(self):
        super().__init__(); self.title('Q8 Switch • V0.8.0 | Offline Audio Lab'); self.geometry('900x650'); self.minsize(720,500); self.configure(bg=BG)
        self.configfile=config_path(); self.config_error=None
        try:self.config=load(self.configfile)
        except Exception as e:self.config={'version':1,'devices':{}}; self.config_error=str(e)
        self.device=None; self.snap=demo_snapshot(); self.busy=False; self.polling=False; self.maps={}; self.selected=set(); self.rowdata={}; self.mode=tk.StringVar(value='Native backup pairs'); self.host=tk.StringVar(value=LOCAL_LABEL); self.status=tk.StringVar(value='DEMO • no network commands'); self.summary=tk.StringVar(); self.armed=tk.BooleanVar(value=False)
        self.remote_summary=tk.StringVar(value="Companion • remote disabled"); self.last_readback=time.monotonic(); self.groups=[]; self.context='demo'; self.online=True; self.remote_enabled=tk.BooleanVar(value=False); self.auto=tk.BooleanVar(value=True); self.bridge=Bridge(); self.group_buttons=[]; self.job=None; self.generation=0; self.operator_window=None; self.operator_frame=None; self.local_pending=None; self._group_render_key=None; self._operator_render_key=None
        try:self.bridge=Bridge(token=persistent_token(self.configfile.with_name("companion-token.txt")))
        except Exception as e:self.token_error=str(e)
        s=ttk.Style(self); s.theme_use('clam'); s.configure('.',background=BG,foreground=TEXT,fieldbackground=PANEL,font=('Segoe UI',10)); s.configure('Treeview',background=PANEL,fieldbackground=PANEL,foreground=TEXT,rowheight=35,borderwidth=0); s.configure('Treeview.Heading',background='#293b4e',foreground=TEXT,relief='flat'); s.map('Treeview',background=[('selected','#38546c')]); s.configure('TCombobox',fieldbackground=PANEL,foreground=TEXT); s.map('TCombobox',fieldbackground=[('readonly',PANEL)],foreground=[('readonly',TEXT)]); s.configure('TButton',padding=8); s.configure('TCheckbutton',background=BG,foreground=TEXT)
        def label(parent,t,sz=10,color=TEXT): return tk.Label(parent,text=t,bg=BG,fg=color,font=('Segoe UI',sz))
        self.label=label
        # Scroll the entire main page, not just the saved group list. Keep
        # content at its natural minimum height when the window is short.
        self.page_canvas=tk.Canvas(self,bg=BG,highlightthickness=0,bd=0)
        self.page_scroll=ttk.Scrollbar(self,orient='vertical',command=self.page_canvas.yview)
        self.page_scroll.pack(side='right',fill='y'); self.page_canvas.pack(side='left',fill='both',expand=True)
        self.page_canvas.configure(yscrollcommand=self.page_scroll.set)
        self.page=tk.Frame(self.page_canvas,bg=BG)
        self.page_item=self.page_canvas.create_window((0,0),window=self.page,anchor='nw')
        self.page.bind('<Configure>',self.layout_page); self.page_canvas.bind('<Configure>',self.layout_page)
        self.bind('<MouseWheel>',self.scroll_page,add='+'); self.bind('<Button-4>',self.scroll_page,add='+'); self.bind('<Button-5>',self.scroll_page,add='+')
        header=tk.Frame(self.page,bg=BG); header.pack(fill='x',padx=24,pady=(20,12))
        brand=tk.Frame(header,bg=BG); brand.pack(side='left'); dots=tk.Canvas(brand,width=56,height=18,bg=BG,highlightthickness=0)
        dots.pack(anchor='w');
        for x,col in [(8,'#ff605c'),(26,'#ffbd44'),(44,'#00ca4e')]:dots.create_oval(x-5,4,x+5,14,fill=col,outline='')
        label(brand,'Q8 Switch',25).pack(anchor='w'); label(brand,'BACKUPS  /  MULTIVIEWER  /  AUDIO',9,MUTED).pack(anchor='w')
        Pill(header,'⚙  Settings',self.open_settings,width=132,color='#414963').pack(side='right',padx=(8,0)); Pill(header,'Operator',self.open_operator,width=110,color='#414963').pack(side='right')
        nav=tk.Frame(self.page,bg=BG); nav.pack(fill='x',padx=24,pady=(0,10)); self.switch_tab=Pill(nav,'Backups',lambda:self.show_tab('switching'),color=BLUE,width=135,height=38); self.switch_tab.pack(side='left',padx=(0,6)); self.mvr_button=Pill(nav,'Multiviewer',lambda:self.show_tab('mvr'),color='#414963',width=145,height=38); self.mvr_button.pack(side='left',padx=(0,6)); self.audio_button=Pill(nav,'Input Audio',lambda:self.show_tab('audio'),color='#414963',width=145,height=38); self.audio_button.pack(side='left');
        quick=tk.Frame(self.page,bg=BG); quick.pack(fill='x',padx=24,pady=(0,12))
        self.arm_toggle=StateToggle(quick,'SIM WRITES',self.armed,lambda:(self.count(),self.render_groups()),width=190,height=44); self.arm_toggle.pack(side='left',fill='x',expand=True,padx=(0,5))
        self.companion_toggle=StateToggle(quick,'COMPANION',self.remote_enabled,self.publish,width=190,height=44); self.companion_toggle.pack(side='left',fill='x',expand=True,padx=5)
        self.companion_setup_button=Pill(quick,'Setup',self.remote_setup,width=80,height=34,color='#414963'); self.companion_setup_button.pack(side='right',padx=(5,0))
        # Frame discovery lives on the operator screen; settings is not required to connect.
        conn=tk.Frame(self.page,bg=BG); conn.pack(fill='x',padx=24,pady=(0,12))
        label(conn,'Frame / simulator',10,MUTED).pack(side='left',padx=(0,10))
        self.frame_choices={}; self.discovery_results=queue.Queue(); self.discovery_stop=threading.Event(); self.discovery_running=False
        self.discovery_status=tk.StringVar(value='Local Machine always available as a selection; scanning at startup.')
        self.host_entry=ttk.Combobox(conn,textvariable=self.host,values=[LOCAL_LABEL],width=24); self.host_entry.pack(side='left',fill='x',expand=True,padx=(0,8))
        self.connectbtn=Pill(conn,'Connect frame',self.request_discovery,width=130,height=40,color=BLUE); self.connectbtn.pack(side='right')
        self.scanbtn=Pill(conn,'Rescan',self.scan_frames,width=83,height=40,color='#414963'); self.scanbtn.pack(side='right',padx=(0,6))
        tk.Label(self.page,textvariable=self.discovery_status,bg=BG,fg=MUTED,font=('Segoe UI',9),anchor='w',wraplength=750).pack(fill='x',padx=24,pady=(0,8))
        statusbar=tk.Frame(self.page,bg=PANEL); statusbar.pack(fill='x',padx=24,pady=(0,14))
        tk.Label(statusbar,textvariable=self.status,bg=PANEL,fg='#a4c9ff',font=('Segoe UI',11,'bold'),anchor='w',wraplength=750).pack(fill='x',padx=14,pady=(10,2))
        tk.Label(statusbar,textvariable=self.remote_summary,bg=PANEL,fg='#e7ba80',font=('Segoe UI',10),anchor='w').pack(fill='x',padx=14,pady=(0,10))
        gh=tk.Frame(self.page,bg=BG); gh.pack(fill='x',padx=24,pady=(0,8)); label(gh,'Your groups',17).pack(side='left'); Pill(gh,'+ Configure groups',self.open_settings,width=178,color='#414963').pack(side='right')
        gc=tk.Frame(self.page,bg=BG); gc.pack(fill='both',expand=True,padx=24); self.group_canvas=tk.Canvas(gc,bg=BG,height=180,highlightthickness=0); self.group_canvas.pack(side='left',fill='both',expand=True); scrollbar=ttk.Scrollbar(gc,orient='vertical',command=self.group_canvas.yview); scrollbar.pack(side='right',fill='y'); self.group_canvas.configure(yscrollcommand=scrollbar.set); self.group_frame=tk.Frame(self.group_canvas,bg=BG); self.group_window=self.group_canvas.create_window((0,0),window=self.group_frame,anchor='nw'); self.group_frame.bind('<Configure>',lambda e:self.group_canvas.configure(scrollregion=self.group_canvas.bbox('all'))); self.group_canvas.bind('<Configure>',lambda e:self.group_canvas.itemconfigure(self.group_window,width=e.width))
        bottom=tk.Frame(self.page,bg=BG); bottom.pack(fill='x',padx=24,pady=(12,20)); self.global_state=tk.StringVar(value='ALL NATIVE GROUPS'); tk.Label(bottom,textvariable=self.global_state,bg=BG,fg=MUTED,font=('Segoe UI',11,'bold')).pack(anchor='w',pady=(0,6)); buttons=tk.Frame(bottom,bg=BG); buttons.pack(fill='x'); self.all_main=Pill(buttons,'ALL MAIN',lambda:self.group_switch('all','MAIN'),color=GREEN,height=54); self.all_main.pack(side='left',fill='x',expand=True,padx=(0,5)); self.all_bu=Pill(buttons,'ALL BACKUP',lambda:self.group_switch('all','BACKUP'),color=BACKUP_RED,height=54); self.all_bu.pack(side='left',fill='x',expand=True,padx=5); self.all_toggle=Pill(buttons,'↔  TOGGLE',lambda:self.group_switch('all','TOGGLE'),color=BLUE,height=54); self.all_toggle.pack(side='left',fill='x',expand=True,padx=(5,0))
        self.switch_widgets=[gh,gc,bottom]; self.mvr_tab=MVRTab(self.page,self); self.audio_tab=AudioTab(self.page,self); self.active_tab='switching'
        # Keep the original control widgets alive in a nonmodal settings window.
        settings=tk.Toplevel(self); self.settings_window=settings; settings.title('Q8 Switch • Settings'); settings.geometry('1080x740'); settings.minsize(760,560); settings.configure(bg=BG); settings.transient(self); settings.protocol('WM_DELETE_WINDOW',settings.withdraw); settings.withdraw()
        label(settings,'Settings',22).pack(anchor='w',padx=20,pady=(12,8))
        notebook=ttk.Notebook(settings); notebook.pack(fill='both',expand=True,padx=16,pady=(0,16)); connection=tk.Frame(notebook,bg=BG); sources=tk.Frame(notebook,bg=BG); diagnostics=tk.Frame(notebook,bg=BG); notebook.add(connection,text='Connection & Companion'); notebook.add(sources,text='Sources & groups'); notebook.add(diagnostics,text='Diagnostics'); self.settings_tabs=notebook; self.sources_tab=sources
        conn=tk.Frame(connection,bg=BG); conn.pack(fill='x',padx=16,pady=16); label(conn,'Frame discovery is on the main screen.',10,MUTED).pack(side='left',padx=(0,8)); self.refreshbtn=ttk.Button(conn,text='Refresh',command=self.refresh); self.refreshbtn.pack(side='left'); ttk.Button(conn,text='Demo',command=self.demo).pack(side='left',padx=6)
        ttk.Checkbutton(connection,text='Live refresh',variable=self.auto).pack(anchor='w',padx=16,pady=8); label(connection,'FRAME / SIM WRITES and COMPANION switches are on the main screen.',10,MUTED).pack(anchor='w',padx=16,pady=8); ttk.Button(connection,text='Install bundled Companion module…',command=self.deploy_module).pack(anchor='w',padx=16,pady=8)
        label(connection,'Physical writes include native backup and guarded MVR recall. Arm on the main screen only when safe to switch.',10,MUTED).pack(anchor='w',padx=16,pady=12)
        opts=tk.Frame(sources,bg=BG); opts.pack(fill='x',padx=12,pady=(12,2)); self.mode_label=label(opts,'NATIVE BACKUP PAIRS',11); self.mode_label.pack(side='left'); self.mode.trace_add('write',lambda *_:self.change_mode()); ttk.Button(opts,text='Select all',command=lambda:self.tree.selection_set(self.tree.get_children())).pack(side='left',padx=6); ttk.Button(opts,text='Clear',command=lambda:self.tree.selection_remove(self.tree.selection())).pack(side='left'); self.mapbtn=ttk.Button(opts,text='Map selected layer',command=self.map_layer)
        advanced=tk.Menubutton(opts,text='Advanced ▾',bg=PANEL,fg=TEXT,activebackground='#39435b',activeforeground=TEXT,relief='flat',padx=12,pady=8); menu=tk.Menu(advanced,tearoff=False); menu.add_command(label='Native backup pairs',command=lambda:self.mode.set('Native backup pairs')); menu.add_command(label='Cropped layer mapping (experimental)',command=lambda:self.mode.set('Cropped layer mapping')); advanced.configure(menu=menu); advanced.pack(side='right')
        self.tree=ttk.Treeview(sources,columns=('name','main','backup','active'),show='headings',selectmode='extended'); self.tree.configure(height=5); self.tree.pack(fill='both',expand=True,padx=12,pady=8)
        for k,t,w in [('name','PAIR / LAYER',195),('main','MAIN SOURCE',220),('backup','BACKUP SOURCE',220),('active','ACTIVE',105)]: self.tree.heading(k,text=t); self.tree.column(k,width=w,stretch=True)
        self.tree.tag_configure('MAIN',foreground='#76e6b1'); self.tree.tag_configure('BACKUP',foreground='#ff8989'); self.tree.tag_configure('UNKNOWN',foreground='#b3bfd0'); self.tree.bind('<<TreeviewSelect>>',lambda e:self.count()); self.tree.bind('<Double-1>',lambda e:self.map_layer())
        bar=tk.Frame(sources,bg=BG); bar.pack(fill='x',padx=12); tk.Label(bar,textvariable=self.summary,bg=BG,fg=TEXT,font=('Segoe UI',11)).pack(side='left'); self.save_group_button=ttk.Button(bar,text='Save selected as group',command=self.save_group); self.save_group_button.pack(side='right'); ttk.Button(bar,text='Manage saved groups',command=self.manage_groups).pack(side='right',padx=6)
        controls=tk.Frame(sources,bg=BG); controls.pack(fill='x',padx=12,pady=12); self.mainbtn=Pill(controls,'Selected → MAIN',lambda:self.switch('MAIN'),color=GREEN,width=180); self.mainbtn.pack(side='left',fill='x',expand=True,padx=(0,6)); self.bubtn=Pill(controls,'Selected → BACKUP',lambda:self.switch('BACKUP'),color=BACKUP_RED,width=180); self.bubtn.pack(side='left',fill='x',expand=True,padx=(6,0))
        ttk.Button(diagnostics,text='Export diagnostics',command=self.export_diagnostics).pack(anchor='w',padx=12,pady=12); self.logbox=tk.Text(diagnostics,bg=PANEL,fg=MUTED,font=('Consolas',10),relief='flat',state='disabled'); self.logbox.pack(fill='both',expand=True,padx=12,pady=(0,12))
        self.armed.trace_add('write',self.arm_changed)
        self.armed.trace_add('write',self.cancel_scan_if_armed); self.remote_enabled.trace_add('write',self.cancel_scan_if_armed)
        self.log('Demo ready. Connect to a frame or official simulator before saving groups. Physical frame writes require explicit arming; native pairs only.'); self.restore_profile('demo'); self.render(True); self.protocol('WM_DELETE_WINDOW',self.close); self.after(100,self.remote_tick); self.after(2000,self.poll)
        if hasattr(self,'token_error'):self.log('Companion token not saved; session-only token: '+self.token_error)
        if self.config_error:self.log('Config load failed; saving disabled: '+self.config_error)
        try:self.bridge.start(); self.log('Companion HTTP listening on 127.0.0.1:8765 (remote writes disabled).')
        except OSError as e:self.log('Companion HTTP unavailable: '+str(e))
        if os.environ.get('Q8_DISABLE_AUTO_DISCOVERY')!='1':self.after(800,self.scan_frames)
    def layout_page(self,event=None):
        width=max(1,self.page_canvas.winfo_width())
        height=max(self.page.winfo_reqheight(),self.page_canvas.winfo_height(),1)
        self.page_canvas.itemconfigure(self.page_item,width=width,height=height)
        self.page_canvas.configure(scrollregion=(0,0,width,height))
    def scroll_page(self,event):
        # Respect nested scrolling preset lists when they have room to scroll.
        if event.widget.winfo_toplevel()!=self:return
        direction=-1 if getattr(event,'num',None)==4 or getattr(event,'delta',0)>0 else 1
        w=event.widget
        while w is not self and w is not self.page_canvas:
            if isinstance(w,tk.Canvas) and w.cget('scrollregion'):
                lo,hi=w.yview()
                if (direction<0 and lo>0.0001) or (direction>0 and hi<0.9999):
                    w.yview_scroll(direction*3,'units');return 'break'
            w=w.master
        self.page_canvas.yview_scroll(direction*3,'units');return 'break'
    def show_tab(self,tab):
        if tab==self.active_tab:return
        self.active_tab=tab
        for w in self.switch_widgets:w.pack_forget()
        self.mvr_tab.pack_forget(); self.audio_tab.pack_forget()
        if tab=='mvr':
            self.mvr_tab.pack(fill='both',expand=True,padx=24,pady=(0,12)); self.mvr_tab.render(force=True)
        elif tab=='audio':
            self.audio_tab.pack(fill='both',expand=True,padx=24,pady=(0,12)); self.audio_tab.on_open()
        else:
            gh,gc,bottom=self.switch_widgets; gh.pack(fill='x',padx=24,pady=(0,8)); gc.pack(fill='both',expand=True,padx=24); bottom.pack(fill='x',padx=24,pady=(12,20))
        self.switch_tab.configure(color=BLUE if tab=='switching' else '#414963'); self.mvr_button.configure(color=BLUE if tab=='mvr' else '#414963'); self.audio_button.configure(color=BLUE if tab=='audio' else '#414963'); self.after_idle(self.layout_page); self.page_canvas.yview_moveto(0)
    def open_settings(self):
        self.settings_window.deiconify(); self.settings_window.lift()
    def manage_groups(self):
        w=tk.Toplevel(self.settings_window); w.title('Manage saved groups'); w.configure(bg=BG); w.transient(self.settings_window)
        def redraw():
            for child in w.winfo_children():child.destroy()
            if not self.groups:self.label(w,'No saved groups',12).pack(padx=16,pady=16)
            for g in self.groups:
                row=tk.Frame(w,bg=BG); row.pack(fill='x',padx=12,pady=4); self.label(row,g['name']).pack(side='left'); ttk.Button(row,text='Delete',command=lambda g=g:remove(g)).pack(side='right',padx=12)
        def remove(g):
            if messagebox.askyesno('Delete group','Remove '+g['name']+'?',parent=w):self.delete_group(g); redraw()
        redraw()
    def deploy_module(self):
        base=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent)); src=base/'companion-modules'/'q8-group-controller'
        if not (src/'node_modules'/'@companion-module'/'base'/'package.json').is_file():
            messagebox.showinfo('Companion module','This development build does not contain the SDK. The packaged Windows EXE will include it. Keep your existing Companion module or run the development installer.',parent=self.settings_window); return
        parent=filedialog.askdirectory(parent=self.settings_window,title='Select Companion developer modules parent folder')
        if not parent:return
        dst=Path(parent)/'q8-group-controller'; stage=Path(parent)/('.q8-stage-'+uuid.uuid4().hex); backup=Path(parent).parent/('q8-module-backup-'+uuid.uuid4().hex)
        try:
            if src.resolve()==dst.resolve():raise ValueError('Choose a separate developer modules folder.')
            shutil.copytree(src,stage)
            if dst.exists():dst.rename(backup)
            try:stage.rename(dst)
            except Exception:
                if backup.exists():backup.rename(dst)
                raise
            messagebox.showinfo('Companion module','Installed. Quit and restart Companion using this developer modules path:\n'+parent,parent=self.settings_window)
        except Exception as e:messagebox.showerror('Companion module',str(e),parent=self.settings_window)
        finally:
            if stage.exists():shutil.rmtree(stage,ignore_errors=True)
    def log(self,msg):
        self.logbox.configure(state='normal'); self.logbox.insert('end',datetime.now().strftime('%H:%M:%S')+'  '+str(msg)+'\n'); self.logbox.see('end'); self.logbox.configure(state='disabled')
    def names(self):
        return {c['cropId']:c.get('name',str(c['cropId'])) for c in self.snap['crops']},{c['interfaceId']:c.get('general',{}).get('name',str(c['interfaceId'])) for c in self.snap['interfaces']}
    def render(self,selectall=False):
        prev=set(self.tree.selection()); self.tree.delete(*self.tree.get_children()); self.rowdata={}; c,i=self.names()
        if self.mode.get()=='Native backup pairs':
            for r in self.snap['backup']['sourceBackup']['backup']:
                name=lambda p: (c if r.get(p+'SourceType')==8 else i).get(r.get(p+'SourceId'),str(r.get(p+'SourceId')))
                a=state(r); key=str(r['id']); self.rowdata[key]=r['id']; self.tree.insert('','end',iid=key,values=(f"Pair {key} • {'crop' if 8 in (r.get('primarySourceType'),r.get('backupSourceType')) else 'full'} • {'manual' if r.get('switchMode')==1 else 'auto'}",name('primary'),name('backup'),a),tags=(a,))
        else:
            for l in self.snap['layers']:
                k=l['layerId']; m=self.maps.get(k); active=active_layer(l,self.snap['crops']); a='UNKNOWN' if not m else 'MAIN' if active==m['main'] else 'BACKUP' if active==m['backup'] else 'UNKNOWN'; key=str(k); self.rowdata[key]=k; self.tree.insert('','end',iid=key,values=((l.get('general',{}).get('name') or 'Layer')+f' [#{k}]',c.get(m['main'],'—') if m else 'Unmapped',c.get(m['backup'],'—') if m else 'Unmapped',a if m else 'UNMAPPED'),tags=(a,))
        keys=self.tree.get_children(); self.tree.selection_set(keys if selectall else [k for k in keys if k in prev]); self.count(); self.render_groups()
    def arm_changed(self,*_):
        device=self.device
        if device is None or is_virtual(device):return
        if self.armed.get():
            if not (is_physical_q8(device) and self.online and (not self.busy or self.polling) and time.monotonic()-self.last_readback<15):
                self.armed.set(False); return
            device.set_physical_arm(True)
            self.log('PHYSICAL FRAME ARMED: '+str(device.name))
        else:
            if isinstance(device,Device):device.set_physical_arm(False)
            self.generation+=1; self.local_pending=None
            self.log('Physical frame disarmed; pending commands invalidated.')
        if self.online:self.status.set(self.connection_status())
    def count(self):
        n=len(self.tree.selection()); self.summary.set(f'{n} selected / {len(self.tree.get_children())} available'); enabled=(not self.busy or self.polling) and n>0 and (self.device is None or ((is_virtual(self.device) or is_physical_q8(self.device)) and self.armed.get() and self.online and time.monotonic()-self.last_readback<15 and (is_virtual(self.device) or self.mode.get()=='Native backup pairs'))); states={self.tree.item(k,'tags')[0] for k in self.tree.selection() if self.tree.item(k,'tags')} if self.online and (self.device is None or time.monotonic()-self.last_readback<15) else set(); self.mainbtn.show_disabled_color=states=={'MAIN'}; self.bubtn.show_disabled_color=states=={'BACKUP'}; self.mainbtn.configure(color=GREEN if states=={'MAIN'} else '#414963',state='normal' if enabled else 'disabled'); self.bubtn.configure(color=BACKUP_RED if states=={'BACKUP'} else '#414963',state='normal' if enabled else 'disabled'); self.publish()
    def run(self,task,done,*,quiet=False,jid=None,polling=False,on_error=None):
        if self.busy:return
        self.busy=True; self.polling=polling
        if not polling:
            self.connectbtn.configure(state='disabled'); self.refreshbtn.configure(state='disabled'); self.count(); self.render_groups()
        else:
            self.publish()
        def finish(val,err):
            self.busy=False; self.polling=False; self.connectbtn.configure(state='normal'); self.refreshbtn.configure(state='normal')
            if err:
                self.armed.set(False); self.online=False; self.status.set('OFFLINE / UNVERIFIED • refresh before arming'); self.log('ERROR: '+err); self.bridge.complete(jid,'failed',err)
                if on_error is not None: on_error(err)
                if not quiet:messagebox.showerror('Q8 controller',err)
            else:
                self.online=True; self.last_readback=time.monotonic(); done(val); self.bridge.complete(jid,'confirmed')
            self.count(); self.render_groups()
            if polling and self.local_pending:
                generation,callback=self.local_pending; self.local_pending=None
                if not err and generation==self.generation:self.after(0,callback)
                else:self.log('Local switch cancelled: device readback failed or configuration changed.')
        def expired():
            # No device operation started. Keep verified readback and arm state.
            self.busy = self.polling = False
            self.connectbtn.configure(state='normal')
            self.refreshbtn.configure(state='normal')
            self.log('Companion command expired before execution.')
            if on_error is not None:
                on_error('Command expired before execution.')
            self.count()
            self.render_groups()

        def worker():
            if jid and not self.bridge.begin(jid):
                self.after(0, expired)
                return
            try: val=task(); self.after(0,lambda:finish(val,None))
            except Exception as e:
                err=str(e); self.after(0,lambda:finish(None,err))
        threading.Thread(target=worker,daemon=True).start()
    def cancel_scan_if_armed(self,*_):
        if self.discovery_running and (self.armed.get() or self.remote_enabled.get()):
            self.discovery_stop.set()
    def scan_frames(self):
        # The scan is independent of switching and never changes the connection.
        # Do not start a new scan while writes/Companion are armed or a job is active.
        if self.discovery_running:return
        if self.busy or self.armed.get() or self.remote_enabled.get():
            self.discovery_status.set('Scan deferred: finish the current operation and disarm writes/Companion, then Rescan.');return
        self.discovery_stop=threading.Event(); stop=self.discovery_stop
        self.discovery_running=True; self.scanbtn.configure(state='disabled'); self.discovery_status.set('Finding Q8 frames on local networks…')
        def worker():
            try:self.discovery_results.put((discover_frames(stop),None))
            except Exception as e:self.discovery_results.put((None,str(e)))
        threading.Thread(target=worker,daemon=True).start(); self.after(100,self.check_scan_results)
    def check_scan_results(self):
        try:result,error=self.discovery_results.get_nowait()
        except queue.Empty:
            self.after(100,self.check_scan_results);return
        self.discovery_running=False; self.scanbtn.configure(state='normal')
        if self.discovery_stop.is_set():
            self.discovery_status.set('Scan cancelled while controls are armed. Disarm and Rescan if needed.');return
        if error:
            self.discovery_status.set('Scan failed; enter a frame IP or choose Local Machine.');self.log('Frame scan: '+error);return
        previous=self.host.get(); old_host,old_serial=connection_target(previous,self.frame_choices)
        self.frame_choices={f.label:f for f in result.frames}
        self.host_entry.configure(values=[LOCAL_LABEL,*self.frame_choices])
        # Preserve a selected frame by verified identity even if renamed, and
        # preserve manually typed IPs. Never automatically select a new frame.
        if old_serial:
            replacement=next((label for label,f in self.frame_choices.items() if f.host==old_host and f.serial==old_serial),None)
            if replacement:self.host.set(replacement)
            else:self.host.set(LOCAL_LABEL)
        n=len(result.frames); message=f'{n} Q8 frame'+('' if n==1 else 's')+' found. Choose a frame or Local Machine, then Connect frame.'
        if result.limited:message+=' Limited scan; manual IP works outside scanned ranges.'
        self.discovery_status.set(message); self.log('Read-only frame scan: '+message)
    def request_discovery(self):
        # Do not disarm or start a competing discovery while a readback is running.
        if self.defer_local(self.request_discovery):return
        if not self.busy:self.connect()
    def connect(self):
        host,expected_serial=connection_target(self.host.get(),self.frame_choices); self.armed.set(False); self.remote_enabled.set(False); self.log('Read-only discovery at '+host+':19998')
        def task():
            d=Device(); ds=d.discover(host); return d,d.connect(selected_device(ds,d.host,expected_serial))
        def done(res):
            self.device,self.snap=res; self.restore_profile(self.device.sn); self.remote_enabled.set(False); self.status.set(self.connection_status()); self.log(f'Connected to {self.device.name} on HTTP port {self.device.port}. Read-only snapshot loaded: {len(self.snap["backup"]["sourceBackup"]["backup"])} backup pairs, {len(self.snap["crops"])} crops, {len(self.snap["interfaces"])} interfaces, {len(self.snap["layers"])} layers.'); self.render(True)
        self.run(task,done)
    def connection_status(self):
        return ('VIRTUAL CONNECTED' if is_virtual(self.device) else 'PHYSICAL Q8 • '+('WRITES ARMED' if self.armed.get() else 'READ ONLY'))+' • '+str(getattr(self.device,'name',None) or self.device.sn)
    def demo(self):
        if self.busy:return
        self.armed.set(False); self.device=None; self.remote_enabled.set(False); self.online=True; self.snap=demo_snapshot(); self.restore_profile('demo'); self.status.set('DEMO • no network commands'); self.render(True); self.log('Demo reset.')
    def refresh(self):
        if not self.device:return
        def done(s): self.snap=s; self.status.set(self.connection_status()); self.render(); self.log('Device readback refreshed.')
        self.run(self.device.snapshot,done)
    def map_layer(self):
        if self.busy or self.mode.get()!='Cropped layer mapping':return
        sel=self.tree.selection()
        if len(sel)!=1:messagebox.showinfo('Mapping','Select exactly one layer to map.');return
        k=self.rowdata[sel[0]]; cs=self.snap['crops']; choices={f"{c.get('name','Crop')} [#{c['cropId']}]":c['cropId'] for c in cs}
        if not choices:messagebox.showinfo('Mapping','No crops found. Create crops in PixelFlow, then Refresh.');return
        w=tk.Toplevel(self); w.title('Map cropped sources'); w.configure(bg=BG); w.transient(self); w.grab_set(); a=tk.StringVar(); b=tk.StringVar(); old=self.maps.get(k,{}); a.set(next((n for n,v in choices.items() if v==old.get('main')),'')); b.set(next((n for n,v in choices.items() if v==old.get('backup')),''))
        for t,v in [('MAIN crop',a),('BACKUP crop',b)]: self.label(w,t).pack(anchor='w',padx=16,pady=(12,4)); ttk.Combobox(w,textvariable=v,values=list(choices),state='readonly',width=46).pack(padx=16)
        def save():
            if a.get() not in choices or b.get() not in choices or a.get()==b.get():messagebox.showerror('Mapping','Select two different crops.',parent=w);return
            m={'layer':k,'main':choices[a.get()],'backup':choices[b.get()]}
            try: layer_payload(self.snap['layers'],self.snap['crops'],self.snap['interfaces'],[m],'MAIN'); layer_payload(self.snap['layers'],self.snap['crops'],self.snap['interfaces'],[m],'BACKUP')
            except Exception as e: messagebox.showerror('Mapping',str(e),parent=w); return
            self.maps[k]=m
            # Update groups that already contain this layer; keep group IDs and URLs.
            for j,g in enumerate(self.groups):
                if g['mode']=='layers' and any(x['layer']==k for x in g['selection']):
                    selected=[m if x['layer']==k else x for x in g['selection']]
                    try: self.groups[j]=make_group(g['name'],'layers',selected,self.snap,g['id'])
                    except (KeyError,ValueError) as e: self.log('Group '+g['name']+' needs remapping: '+str(e))
            self.persist(); w.destroy(); self.render(); self.log(f'Mapped layer {k} to {a.get()} / {b.get()}')
        ttk.Button(w,text='Save mapping',command=save).pack(pady=16)
    def current_selection(self):
        ids=[self.rowdata[k] for k in self.tree.selection()]; mode='pairs' if self.mode.get()=='Native backup pairs' else 'layers'
        if not ids:raise ValueError('Select at least one row.')
        if mode=='layers' and any(k not in self.maps for k in ids):raise ValueError('Map each selected layer first.')
        return mode,ids if mode=='pairs' else [self.maps[k] for k in ids]
    def defer_local(self,callback):
        if not self.polling:return False
        if self.local_pending is None:
            self.local_pending=(self.generation,callback); self.log('Local switch queued behind read-only refresh.')
        else:self.log('Local switch already queued; additional press ignored.')
        return True
    def switch(self,target):
        if self.polling:
            try:
                mode,selection=self.current_selection(); selection=copy.deepcopy(selection)
                def perform():
                    try:self.execute(mode,selection,target)
                    except Exception as e:self.log('SWITCH REJECTED: '+str(e))
                self.defer_local(perform)
            except Exception as e:self.log('SWITCH REJECTED: '+str(e))
            return
        if self.busy:return
        try:mode,selection=self.current_selection(); self.execute(mode,selection,target)
        except Exception as e:messagebox.showerror('Switch',str(e))
    def execute(self,mode,selection,target,jid=None):
        if self.busy:raise ValueError('Controller busy.')
        if self.device:
            if not is_virtual(self.device) and (not is_physical_q8(self.device) or mode!='pairs'):raise ValueError('Physical frame supports verified native backup pairs only.')
            if not self.armed.get() or not self.online or time.monotonic()-self.last_readback>=15:raise ValueError('Writes are disarmed, offline or stale. Refresh before switching.')
            device=self.device; expected=copy.deepcopy(self.snap['backup'] if mode=='pairs' else self.snap)
            def done(r): self.snap,ms=r; self.render(); self.log(f'Confirmed {len(selection)} {mode} on {target}; HTTP PUT {ms:.1f} ms (not frame timing).')
            self.run(lambda:device.switch(mode,selection,target,expected),done,quiet=bool(jid),jid=jid)
        else:
            if mode=='pairs':self.snap['backup']=backup_payload(self.snap['backup'],selection,target)
            else:
                payload=layer_payload(self.snap['layers'],self.snap['crops'],self.snap['interfaces'],selection,target)
                for p in payload:
                    l=next(x for x in self.snap['layers'] if x['layerId']==p['layerId']); l['source']=p['source']
            self.render(); self.log(f'Demo: {len(selection)} {mode} switched to {target} (no network).'); self.bridge.complete(jid,'confirmed','Demo only')
    def restore_profile(self,key):
        self.context=key; self.generation+=1
        if key=='demo':
            # Legacy demo groups are deliberately ignored, not migrated or deleted from disk.
            self.groups=[]; self.maps={l['layerId']:{'layer':l['layerId'],'main':100+2*l['layerId'],'backup':101+2*l['layerId']} for l in self.snap['layers']}
            return
        p=profile(self.config,key); self.maps={int(k):v for k,v in p['maps'].items()}; self.groups=p['groups']
    def persist(self):
        if self.context=='demo' or self.device is None:
            self.generation+=1; self.log('Demo changes are temporary and are not saved.'); return
        p=profile(self.config,self.context); p['maps']={str(k):v for k,v in self.maps.items()}; p['groups']=self.groups; self.generation+=1
        try:
            if self.config_error:raise ValueError('Original configuration could not be loaded; file left unchanged.')
            save(self.configfile,self.config); self.log('Saved groups and mappings.')
        except Exception as e: self.log('SAVE ERROR: '+str(e)); messagebox.showerror('Save',str(e))
    def save_group(self):
        if not self.device or not self.online or time.monotonic()-self.last_readback>=15:
            self.log('Save group unavailable: connect to a frame or official simulator and refresh first.'); return
        if self.busy:return
        generation=self.generation
        try:
            mode,selection=self.current_selection(); name=simpledialog.askstring('Save group','Group name (same name updates an existing group):',parent=self)
            if not name:return
            if not self.device or not self.online or self.generation!=generation or time.monotonic()-self.last_readback>=15:raise ValueError('Connection or configuration changed. Refresh and try again.')
            old=next((g for g in self.groups if g['name'].casefold()==name.strip().casefold()),None); g=make_group(name,mode,selection,self.snap,old['id'] if old else None)
            if old:self.groups[self.groups.index(old)]=g
            else:self.groups.append(g)
            self.persist(); self.render_groups(); self.publish()
        except Exception as e:messagebox.showerror('Group',str(e))
    def delete_group(self,g):
        if self.busy:return
        self.groups.remove(g); self.persist(); self.render_groups(); self.publish()
    def render_groups(self):
        if not hasattr(self,'group_frame'):return
        key=(self.generation,self.online,self.device is None or time.monotonic()-self.last_readback<15,self.armed.get(),self.device is None,self.busy and not self.polling,tuple((g['id'],g['name'],g['mode'],len(g['selection']),group_state(self.snap,g)) for g in self.groups))
        if key==self._group_render_key:
            self.render_operator(); self.publish(); return
        self._group_render_key=key
        for w in self.group_frame.winfo_children():w.destroy()
        if not self.groups:
            self.label(self.group_frame,'Connect to a frame or official simulator to create groups.' if self.device is None else 'No saved groups yet. Open Settings → Sources & groups.',12,MUTED).pack(anchor='w',pady=18)
        fresh=self.online and (self.device is None or time.monotonic()-self.last_readback<15); overall=aggregate_state(self.snap,self.groups,fresh); ready=(not self.busy or self.polling) and self.online and (self.device is None or ((is_virtual(self.device) or is_physical_q8(self.device)) and self.armed.get() and time.monotonic()-self.last_readback<15))
        self.global_state.set('ALL NATIVE GROUPS   •   '+overall)
        for btn,target,col in ((self.all_main,'MAIN',GREEN),(self.all_bu,'BACKUP',BACKUP_RED)):
            btn.show_disabled_color=overall==target; btn.configure(color=col if overall==target else '#414963',state='normal' if ready and overall in ('MAIN','BACKUP','MIXED') else 'disabled')
        self.all_toggle.configure(state='normal' if ready and overall in ('MAIN','BACKUP') else 'disabled')
        for g in self.groups:
            row=tk.Frame(self.group_frame,bg=PANEL,padx=14,pady=10); row.pack(fill='x',pady=5); a=group_state(self.snap,g) if fresh else 'STALE' if self.online else 'OFFLINE'; color={'MAIN':'#76e6b1','BACKUP':'#ff8989','MIXED':'#ffd18b'}.get(a,'#ff8989')
            left=tk.Frame(row,bg=PANEL); left.pack(side='left',fill='x',expand=True); tk.Label(left,text=g['name'],bg=PANEL,fg=TEXT,anchor='w',font=('Segoe UI',13,'bold')).pack(fill='x'); tk.Label(left,text='●  '+a+(' LIVE' if a in ('MAIN','BACKUP') else '')+'    ·    '+str(len(g['selection']))+' '+g['mode'],bg=PANEL,fg=color,anchor='w',font=('Segoe UI',10)).pack(fill='x')
            enabled=ready and (self.device is None or is_virtual(self.device) or g['mode']=='pairs') and a not in ('STALE','OFFLINE') and (g['mode']=='layers' or a!='UNKNOWN')
            for side,col in [('MAIN',GREEN),('BACKUP',BACKUP_RED)]:
                btn=Pill(row,side,self._group_action(g['id'],side),color=col if a==side else '#414963',width=105,bg=PANEL,state='normal' if enabled else 'disabled');btn.show_disabled_color=a==side;btn.draw();btn.pack(side='left',padx=4)
        self.render_operator(); self.publish()
    def _group_action(self,gid,target):
        return lambda:self.group_switch(gid,target)
    def group_switch(self,gid,target,jid=None):
        if jid is None and self.defer_local(lambda:self.group_switch(gid,target)):return
        try:
            gs=[g for g in self.groups if g['mode']=='pairs'] if gid=='all' else [g for g in self.groups if g['id']==gid]; mode,selection=combined(gs,self.snap)
            if target=='TOGGLE':
                vals={group_state(self.snap,g) for g in gs}
                if vals not in ({'MAIN'},{'BACKUP'}):raise ValueError('Toggle requires uniform confirmed group state; use explicit MAIN/BACKUP.')
                target='BACKUP' if vals=={'MAIN'} else 'MAIN'
            self.execute(mode,selection,target,jid)
        except Exception as e:
            self.log('SWITCH REJECTED: '+str(e)); self.bridge.complete(jid,'failed',str(e))
            if not jid:messagebox.showerror('Group',str(e))
    def publish(self):
        if not hasattr(self,'bridge'):return
        age=0 if self.device is None else time.monotonic()-self.last_readback
        connected=self.device is not None
        fresh=connected and age<15
        if hasattr(self,'save_group_button'):
            can_save=connected and self.online and fresh
            self.save_group_button.configure(state='normal' if can_save else 'disabled',text='Save selected as group' if can_save else 'Connect frame to save groups')
        modal=self.grab_current() is not None
        physical=connected and not is_virtual(self.device)
        if hasattr(self,'arm_toggle'):
            if physical and self.armed.get() and (not fresh or not self.online or not is_physical_q8(self.device)):self.armed.set(False)
            label='FRAME WRITES' if physical else 'SIM WRITES'
            if self.arm_toggle.label_text!=label:self.arm_toggle.label_text=label;self.arm_toggle.sync()
            arm_allowed=not physical or self.armed.get() or (is_physical_q8(self.device) and fresh and self.online and (not self.busy or self.polling))
            self.arm_toggle.configure(state='normal' if arm_allowed else 'disabled')
        ready=connected and (not physical or is_physical_q8(self.device)) and fresh and self.online and (not self.busy or self.polling) and not modal and self.armed.get()
        reason=('Remote switching disabled' if not self.remote_enabled.get() else 'Connect to a frame or official simulator' if not connected else 'Q8 offline' if not self.online else 'Readback stale' if not fresh else 'Close the setup dialog' if modal else ('Frame writes disarmed' if physical else 'Simulator writes disarmed') if self.device and not self.armed.get() else 'Switch in progress' if self.busy and not self.polling else '')
        if hasattr(self,'remote_summary'):
            self.remote_summary.set('Companion • '+('READY FOR SWITCHING' if self.remote_enabled.get() and ready else reason or 'NOT READY'))
        mvr_rows,mvr_context=self.mvr_tab.remote_state() if hasattr(self,'mvr_tab') else ([],None)
        self.bridge.publish({'audio_inputs':self.audio_tab.embedded_status() if hasattr(self,'audio_tab') else [],'mvr_presets':mvr_rows,'mvr_context':mvr_context,'feedback_fresh':fresh,'readback_age_seconds':round(age,2),'refresh_in_progress':self.polling,'not_ready_reason':reason,'version':'0.8.0','device':self.context,'context':f'{self.context}:{self.generation}','online':connected and self.online,'demo':not connected,'armed':self.armed.get(),'remote_enabled':self.remote_enabled.get(),'ready':ready,'global_state':aggregate_state(self.snap,self.groups,connected and self.online),'groups':[{'id':g['id'],'name':g['name'],'mode':g['mode'],'state':group_state(self.snap,g) if self.online else 'OFFLINE'} for g in self.groups if connected and (not physical or g['mode']=='pairs')]})
    def remote_tick(self):
        self.bridge.expire()
        self.publish()
        for _ in range(16):
            try: method,route,code,detail=self.bridge.events.get_nowait()
            except queue.Empty: break
            self.log(f'Companion {method} {route}: HTTP {code} {detail}')
        try:
            # Wait for read-only refresh to finish, without losing the accepted command.
            if self.busy or self.grab_current() is not None:raise queue.Empty
            jid,gid,target,context=self.bridge.queue.get_nowait()
            if self.device is None or not (is_virtual(self.device) or is_physical_q8(self.device)) or not self.remote_enabled.get() or not self.online or context!=f'{self.context}:{self.generation}' or self.busy or (self.device and (not self.armed.get() or time.monotonic()-self.last_readback>=15)):self.bridge.complete(jid,'failed','Controller busy, disabled, or configuration changed.'); self.log('Companion queued switch rejected: controller busy, disabled, stale or configuration changed.')
            else:
                self.log(f'Companion executing {gid} → {target}')
                self.mvr_tab.remote_recall(jid,gid[4:],target) if gid.startswith('mvr:') else self.group_switch(gid,target,jid)
        except queue.Empty:pass
        self.after(100,self.remote_tick)
    def remote_setup(self):
        w=tk.Toplevel(self); w.title('Companion HTTP setup'); w.configure(bg=BG); w.geometry('820x560'); w.transient(self)
        StateToggle(w,'COMPANION',self.remote_enabled,self.publish,width=200).pack(anchor='w',padx=16,pady=12)
        tk.Label(w,text='Use POST with Authorization: Bearer <token>. Dedicated module: copy Module Token. Live refresh is enabled by default; remote-enabled mode refreshes even when Live refresh is unchecked. GET status returns last readback. ALL targets saved native groups only.',bg=BG,fg=TEXT,wraplength=720).pack(anchor='w',padx=16)
        base=f'http://127.0.0.1:{self.bridge.port}/api/v1'
        copied=tk.StringVar(value='Copy the header into Companion’s Header field; use POST for either URL.')
        def copy_value(value,description):
            self.clipboard_clear(); self.clipboard_append(value); w.update_idletasks(); copied.set(description+' copied.')
        buttons=tk.Frame(w,bg=BG); buttons.pack(fill='x',padx=16,pady=(10,4))
        for title,value in [('Copy Module Token',self.bridge.token),('Copy Companion Header',companion_header(self.bridge.token)),('Copy ALL MAIN URL',base+'/groups/all/main'),('Copy ALL BACKUP URL',base+'/groups/all/backup')]:
            ttk.Button(buttons,text=title,command=lambda v=value,d=title:copy_value(v,d.removeprefix('Copy '))).pack(side='left',padx=(0,6))
        tk.Label(w,textvariable=copied,bg=BG,fg='#76e6b1',anchor='w').pack(fill='x',padx=16)
        t=tk.Text(w,bg=PANEL,fg=TEXT,font=('Consolas',10),wrap='word'); t.pack(fill='both',expand=True,padx=16,pady=12); base=f'http://127.0.0.1:{self.bridge.port}/api/v1'; t.insert('end',f'Authorization: Bearer {self.bridge.token}\n\nGET {base}/status\nGET {base}/groups/all/status\nPOST {base}/groups/all/main\nPOST {base}/groups/all/backup\n\n'+ '\n'.join(f'{g["name"]}:\nPOST {base}/groups/{g["id"]}/main\nPOST {base}/groups/{g["id"]}/backup\nPOST {base}/groups/{g["id"]}/toggle\nGET {base}/groups/{g["id"]}/status\n' for g in self.groups if self.device is not None)); t.configure(state='disabled')
    def poll(self):
        if self.device and (self.auto.get() or self.remote_enabled.get() or (is_physical_q8(self.device) and self.armed.get())) and not self.busy and self.bridge.queue.empty() and self.grab_current() is None:
            def done(s):
                changed=(s!=self.snap if self.mode.get()!='Native backup pairs' else any(s[k]!=self.snap[k] for k in ('backup','crops','interfaces'))); self.snap=s; self.status.set(self.connection_status());
                if changed:self.render()
            self.run(self.device.snapshot,done,quiet=True,polling=True)
        self.after(2000,self.poll)
    def change_mode(self):
        advanced=self.mode.get()=='Cropped layer mapping'
        self.mode_label.configure(text='ADVANCED • CROPPED LAYER MAPPING' if advanced else 'NATIVE BACKUP PAIRS')
        if advanced:self.mapbtn.pack(side='right',padx=5)
        else:self.mapbtn.pack_forget()
        self.render(True)
    def open_operator(self):
        if self.operator_window and self.operator_window.winfo_exists():self.operator_window.lift();return
        w=tk.Toplevel(self); self.operator_window=w; w.title('Q8 | Operator panel'); w.configure(bg=BG); w.geometry('670x480'); w.minsize(460,300)
        tk.Label(w,text='GROUP BACKUP  /  OPERATOR',bg=BG,fg=TEXT,font=('Segoe UI',16,'bold')).pack(anchor='w',padx=16,pady=(14,4))
        tk.Label(w,textvariable=self.status,bg=BG,fg='#8bc7ff',wraplength=620).pack(anchor='w',padx=16)
        top=tk.Frame(w,bg=BG); top.pack(fill='x',padx=16,pady=8)
        self.operator_arm_toggle=StateToggle(top,'SIM WRITES',self.armed,lambda:(self.count(),self.render_groups()),width=190,height=40); self.operator_arm_toggle.pack(side='left')
        ttk.Button(top,text='Refresh',command=self.refresh).pack(side='right')
        canvas=tk.Canvas(w,bg=BG,highlightthickness=0); canvas.pack(side='left',fill='both',expand=True,padx=(16,0),pady=(0,16)); scroll=ttk.Scrollbar(w,orient='vertical',command=canvas.yview); scroll.pack(side='right',fill='y',padx=(0,12)); canvas.configure(yscrollcommand=scroll.set)
        self.operator_frame=tk.Frame(canvas,bg=BG); item=canvas.create_window((0,0),window=self.operator_frame,anchor='nw'); self.operator_frame.bind('<Configure>',lambda e:canvas.configure(scrollregion=canvas.bbox('all'))); canvas.bind('<Configure>',lambda e:canvas.itemconfigure(item,width=e.width))
        self._operator_render_key=None; self.render_operator()
    def render_operator(self):
        if not self.operator_window or not self.operator_window.winfo_exists():return
        f=self.operator_frame
        physical=self.device is not None and not is_virtual(self.device)
        label='FRAME WRITES' if physical else 'SIM WRITES'
        if self.operator_arm_toggle.label_text!=label:self.operator_arm_toggle.label_text=label;self.operator_arm_toggle.sync()
        allowed=not physical or self.armed.get() or (is_physical_q8(self.device) and self.online and time.monotonic()-self.last_readback<15 and (not self.busy or self.polling))
        self.operator_arm_toggle.configure(state='normal' if allowed else 'disabled')
        key=(self.generation,self.online,self.device is None or time.monotonic()-self.last_readback<15,self.armed.get(),self.device is None,self.busy and not self.polling,tuple((g['id'],g['name'],group_state(self.snap,g)) for g in self.groups if g['mode']=='pairs'))
        if key==self._operator_render_key:return
        self._operator_render_key=key
        for w in f.winfo_children():w.destroy()
        def line(name,a,gid,valid):
            r=tk.Frame(f,bg=PANEL);r.pack(fill='x',pady=3)
            colors={'MAIN':'#76e6b1','BACKUP':'#ff8989','MIXED':'#ffd18b'}
            left=tk.Frame(r,bg=PANEL);left.pack(side='left',fill='x',expand=True,padx=8)
            tk.Label(left,text=name,bg=PANEL,fg=TEXT,font=('Segoe UI',12,'bold'),anchor='w').pack(fill='x')
            tk.Label(left,text=a,bg=PANEL,fg=colors.get(a,'#ff8989'),anchor='w').pack(fill='x')
            for target,col in [('MAIN',GREEN),('BACKUP',BACKUP_RED)]:
                btn=Pill(r,target,lambda t=target:self.group_switch(gid,t),color=col if a==target else '#414963',width=105,bg=PANEL,state='normal' if valid else 'disabled');btn.show_disabled_color=a==target;btn.draw();btn.pack(side='left',padx=4,pady=5)
        ready=(not self.busy or self.polling) and self.online and (self.device is None or ((is_virtual(self.device) or is_physical_q8(self.device)) and self.armed.get() and time.monotonic()-self.last_readback<15))
        fresh=self.online and (self.device is None or time.monotonic()-self.last_readback<15); a=aggregate_state(self.snap,self.groups,fresh); line('ALL NATIVE GROUPS',a,'all',ready and a in ('MAIN','BACKUP','MIXED'))
        for g in self.groups:
            if g['mode']!='pairs':continue
            a=group_state(self.snap,g) if fresh else 'STALE' if self.online else 'OFFLINE';line(g['name'],a,g['id'],ready and a in ('MAIN','BACKUP','MIXED'))
        if not any(g['mode']=='pairs' for g in self.groups):self.label(f,'Save a native group in the main window first.',10,MUTED).pack(anchor='w',pady=8)
    def export_diagnostics(self):
        path=filedialog.asksaveasfilename(parent=self,defaultextension='.json',initialfile='Q8-diagnostics.json',filetypes=[('JSON','*.json')])
        if not path:return
        try:
            report = {'version': '0.8.0', 'snapshot': self.snap, 'maps': self.maps,
                      'groups': self.groups, 'log': self.logbox.get('1.0', 'end')}
            write_diagnostic(path, report, self)
            self.log('Filtered diagnostics saved. Review device names and network addresses before sharing.')
        except Exception as e:messagebox.showerror('Diagnostics',str(e))
    def close(self):
        if self.mvr_tab.in_progress and self.busy:
            messagebox.showinfo('MVR operation','Allow the current MVR operation to finish before closing.');return
        self.discovery_stop.set(); self.audio_tab.shutdown(); self.armed.set(False); self.remote_enabled.set(False); self.bridge.stop()
        for job in self.tk.splitlist(self.tk.call('after','info')):
            try:self.after_cancel(job)
            except tk.TclError:pass
        self.destroy()
if __name__=='__main__': App().mainloop()
