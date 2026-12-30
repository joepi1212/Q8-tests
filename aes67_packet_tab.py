"""Explicit test-only window; its status never enters the live app bridge."""
import tkinter as tk
from tkinter import ttk
from aes67_packet_lab import PacketLab, MODES

BG = '#171a25'
PANEL = '#252a39'
TEXT = '#f4f5fb'
MUTED = '#a2acc4'
GREEN = '#37c983'
AMBER = '#e5b34c'
RED = '#ff7777'


class PacketLabWindow:
    def __init__(self, parent):
        self.lab = None
        self.closed = False
        self.window = tk.Toplevel(parent)
        w = self.window
        w.title('AES67 loopback packet test • 32 channels')
        w.geometry('850x620')
        w.minsize(720, 550)
        w.configure(bg=BG, padx=12, pady=10)
        w.protocol('WM_DELETE_WINDOW', self.close)
        self.mode = tk.StringVar(w, value=MODES[0])
        self.summary = tk.StringVar(w, value='Starting local packet test…')
        tk.Label(w, text='AES67 packet test — LOCAL TEST ONLY', bg=BG, fg=AMBER,
                 font=('Segoe UI', 14, 'bold')).pack(anchor='w')
        tk.Label(w, text='Generated test PCM via real UDP loopback. No Q8, Dante device, or live feedback.',
                 bg=BG, fg=MUTED, wraplength=780, justify='left').pack(anchor='w', pady=(4, 8))
        controls = tk.Frame(w, bg=BG)
        controls.pack(fill='x')
        ttk.Combobox(controls, textvariable=self.mode, values=MODES,
                     state='readonly', width=20).pack(side='left')
        ttk.Button(controls, text='Reset peaks', command=self.reset).pack(side='left', padx=8)
        ttk.Button(controls, text='Stop and close', command=self.close).pack(side='right')
        tk.Label(w, textvariable=self.summary, bg=BG, fg=TEXT, wraplength=780,
                 justify='left').pack(anchor='w', pady=6)
        grid = tk.Frame(w, bg=BG)
        grid.pack(fill='both', expand=True)
        self.rows = []
        for flow in range(4):
            frame = tk.Frame(grid, bg=PANEL, padx=8, pady=6)
            frame.grid(row=flow // 2, column=flow % 2, padx=4, pady=4, sticky='nsew')
            grid.columnconfigure(flow % 2, weight=1)
            grid.rowconfigure(flow // 2, weight=1)
            frame.columnconfigure(1, weight=1)
            tk.Label(frame, text=f'Test flow {flow+1}  •  L{24 if flow%2==0 else 16} / 48 kHz',
                     bg=PANEL, fg=TEXT, font=('Segoe UI', 10, 'bold')).grid(
                         row=0, column=0, columnspan=4, sticky='w', pady=(0, 3))
            for c, name in enumerate(('Channel', 'Peak', 'dBFS / RMS', 'State')):
                tk.Label(frame, text=name, bg=PANEL, fg=MUTED, font=('Segoe UI', 8)).grid(
                    row=1, column=c, sticky='w')
            for i in range(8):
                row = i+2
                tk.Label(frame, text=f'TEST {flow*8+i+1:02}', bg=PANEL, fg=TEXT).grid(
                    row=row, column=0, sticky='w')
                canvas = tk.Canvas(frame, width=80, height=13, bg='#414963',
                                   highlightthickness=0)
                canvas.grid(row=row, column=1, sticky='ew', padx=4)
                val = tk.Label(frame, text='— / —', width=13, bg=PANEL, fg=TEXT,
                               font=('Consolas', 8))
                val.grid(row=row, column=2)
                state = tk.Label(frame, text='WAITING', width=10, bg=PANEL, fg=MUTED,
                                 font=('Segoe UI', 8), anchor='w')
                state.grid(row=row, column=3, sticky='w')
                self.rows.append((canvas, val, state))
        try:
            self.lab = PacketLab()
        except (OSError, ValueError) as exc:
            self.summary.set('Local packet test could not start: ' + str(exc))

    def reset(self):
        if self.lab:
            self.lab.reset_peaks()

    @staticmethod
    def fmt(value, valid):
        return '—' if not valid else '−∞' if value is None else f'{value:.1f}'

    def poll(self):
        if self.closed or not self.lab:
            return
        try:
            result = self.lab.sample(self.mode.get())
        except (OSError, ValueError, RuntimeError) as exc:
            self.lab.close()
            self.lab = None
            self.summary.set('Packet test stopped: ' + str(exc))
            for cv, val, state in self.rows:
                cv.delete('all'); val.configure(text='— / —')
                state.configure(text='ERROR', fg=RED)
            return
        self.summary.set(f"{result['discovered']}/4 flows discovered • "
                         f"{result['received']:,} packets received • {result['gaps']:,} gaps • "
                         f"{result['intentional_drops']:,} test drops • "
                         f"{result['pacing_skips']:,} sender scheduling skips"
                         + (' • ERROR: ' + (result['error'] or result['discovery_error'])
                            if result['error'] or result['discovery_error'] else ''))
        for (cv, val, state), row in zip(self.rows, result['rows']):
            status = row['status']; valid = row['sample_valid']
            peak = row['peak_dbfs']
            color = (RED if status in ('CLIP', 'NO_PACKETS', 'ERROR') else
                     AMBER if status == 'LOW' else GREEN if status == 'SIGNAL' else MUTED)
            cv.delete('all')
            if valid and peak is not None:
                width = max(1, cv.winfo_width())
                cv.create_rectangle(0, 0, width*max(0, min(1, (peak+60)/60)),
                                    13, fill=color, outline='')
            val.configure(text=f"{self.fmt(peak, valid)} / {self.fmt(row['rms_dbfs'], valid)}")
            state.configure(text=status.replace('_',' '), fg=color)

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.lab:
            self.lab.close()
            self.lab = None
        self.window.destroy()
