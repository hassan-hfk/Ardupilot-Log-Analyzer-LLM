"""
main.py  —  ArduPilot Flight Log Analyzer  (LLM Edition)
Desktop GUI with:
  Tab 1 — Analysis  : parse → plot → LLM narrative → PDF/HTML/CSV
  Tab 2 — Chat      : ask anything about the loaded flight log

Run:  python main.py
Deps: pip install pandas numpy matplotlib reportlab
LLM:  Install Ollama from https://ollama.com  then run: ollama pull llama3.1:8b
"""

import os, sys, threading, subprocess, webbrowser, time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

from core.parser      import parse
from core.analyzer    import analyze, build_timeline
from core.plots       import generate_all_plots
from core.report_pdf  import generate_pdf
from core.report_html import generate_html
from core.report_csv  import export_csv, export_flight_data_csv
from core import llm as llm_module
from core.llm         import LLMAnalyzer, is_ollama_running, list_models, DEFAULT_MODEL

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD
    DND_AVAILABLE = True
except ImportError:
    DND_AVAILABLE = False

# ── Palette ────────────────────────────────────────────────────────────────────
C = {
    'bg':      '#f0f4f8',
    'sidebar': '#1a3a5c',
    'card':    '#ffffff',
    'accent':  '#2c7bb6',
    'success': '#1a9641',
    'warning': '#e07b00',
    'danger':  '#c0392b',
    'text':    '#222222',
    'muted':   '#666666',
    'border':  '#d0d8e4',
    'drop_bg': '#e8f0fe',
    'chat_bg': '#1e2533',
    'chat_fg': '#d0dce8',
}
SEVERITY_FG = {'CRITICAL': '#c0392b', 'WARNING': '#e07b00', 'INFO': '#2c7bb6'}


# ─────────────────────────────────────────────────────────────────────────────
class App:
    def __init__(self, root):
        self.root = root
        self.root.title('ArduPilot Flight Log Analyzer — LLM Edition')
        self.root.geometry('1150x820')
        self.root.minsize(920, 660)
        self.root.configure(bg=C['bg'])

        # State variables
        self._log_path  = tk.StringVar()
        self._out_dir   = tk.StringVar()
        self._status    = tk.StringVar(value='Ready — load a .bin file to begin')
        self._progress  = tk.IntVar(value=0)
        self._gen_pdf   = tk.BooleanVar(value=True)
        self._gen_html  = tk.BooleanVar(value=True)
        self._gen_csv   = tk.BooleanVar(value=True)
        self._llm_model = tk.StringVar(value=DEFAULT_MODEL)
        self._use_llm   = tk.BooleanVar(value=True)

        self._records        = None
        self._summary        = None
        self._timeline       = None
        self._results        = {}
        self._llm            = LLMAnalyzer()
        self._chat_hist      = []   # [{role, content}]
        self._chat_streaming = False

        self._build_ui()
        self._out_dir.set(os.path.join(os.path.expanduser('~'), 'ArduPilotReports'))
        self._check_ollama()

    # ─── UI construction ─────────────────────────────────────────────────────

    def _build_ui(self):
        # Header bar
        hdr = tk.Frame(self.root, bg=C['sidebar'], height=52)
        hdr.pack(fill='x'); hdr.pack_propagate(False)
        tk.Label(hdr, text='✈  ArduPilot Flight Log Analyzer  —  LLM Edition',
                 bg=C['sidebar'], fg='white',
                 font=('Segoe UI', 13, 'bold')).pack(side='left', padx=20, pady=12)
        self._ollama_lbl = tk.Label(hdr, text='● Ollama: checking…',
                                    bg=C['sidebar'], fg='#aac4e0',
                                    font=('Segoe UI', 9))
        self._ollama_lbl.pack(side='right', padx=16)

        # Tabs
        style = ttk.Style()
        style.configure('TNotebook', background=C['bg'], borderwidth=0)
        style.configure('TNotebook.Tab', padding=[16, 6], font=('Segoe UI', 10, 'bold'))
        style.map('TNotebook.Tab',
                  background=[('selected', C['accent'])],
                  foreground=[('selected', 'white')])

        nb = ttk.Notebook(self.root)
        nb.pack(fill='both', expand=True, padx=10, pady=(8, 0))

        t1 = tk.Frame(nb, bg=C['bg'])
        t2 = tk.Frame(nb, bg=C['bg'])
        nb.add(t1, text='  📊  Analysis  ')
        nb.add(t2, text='  💬  Chat with Log  ')

        self._build_analysis_tab(t1)
        self._build_chat_tab(t2)

        # Status bar
        bar = tk.Frame(self.root, bg=C['sidebar'], height=24)
        bar.pack(fill='x', side='bottom'); bar.pack_propagate(False)
        tk.Label(bar, textvariable=self._status, bg=C['sidebar'], fg='#aac4e0',
                 font=('Segoe UI', 8)).pack(side='left', padx=12)

    # ── Analysis tab ─────────────────────────────────────────────────────────

    def _build_analysis_tab(self, parent):
        left = tk.Frame(parent, bg=C['bg'], width=365)
        left.pack(side='left', fill='y', padx=(0, 8), pady=8)
        left.pack_propagate(False)
        right = tk.Frame(parent, bg=C['bg'])
        right.pack(side='right', fill='both', expand=True, pady=8)

        self._build_file_card(left)
        self._build_llm_card(left)
        self._build_output_card(left)
        self._build_run_area(left)
        self._build_results_card(right)
        self._build_console_card(right)

    def _card_frame(self, parent, title):
        outer = tk.Frame(parent, bg=C['card'],
                         highlightbackground=C['border'], highlightthickness=1)
        outer.pack(fill='x', pady=(0, 10))
        tk.Label(outer, text=title, bg=C['card'], fg=C['sidebar'],
                 font=('Segoe UI', 9, 'bold')).pack(anchor='w', padx=14, pady=(8, 3))
        ttk.Separator(outer, orient='horizontal').pack(fill='x', padx=14)
        inner = tk.Frame(outer, bg=C['card'])
        inner.pack(fill='x', padx=14, pady=10)
        return inner

    def _build_file_card(self, parent):
        inner = self._card_frame(parent, '📂  Log File')

        self._drop_cv = tk.Canvas(inner, bg=C['drop_bg'], height=76,
                                   highlightbackground=C['accent'],
                                   highlightthickness=2, cursor='hand2')
        self._drop_cv.pack(fill='x')
        self._drop_lbl = tk.Label(self._drop_cv,
                                   text='⬇  Drag & Drop .bin file  or  click Browse',
                                   bg=C['drop_bg'], fg=C['accent'], font=('Segoe UI', 9))
        self._drop_lbl.place(relx=.5, rely=.5, anchor='center')

        self._drop_cv.bind('<Button-1>',  lambda e: self._browse_file())
        self._drop_lbl.bind('<Button-1>', lambda e: self._browse_file())
        if DND_AVAILABLE:
            self._drop_cv.drop_target_register(DND_FILES)
            self._drop_cv.dnd_bind('<<Drop>>', self._on_drop)

        pf = tk.Frame(inner, bg=C['card']); pf.pack(fill='x', pady=(6, 0))
        tk.Label(pf, textvariable=self._log_path, bg=C['card'], fg=C['muted'],
                 font=('Segoe UI', 8), wraplength=255).pack(side='left', fill='x', expand=True)
        ttk.Button(pf, text='Browse', command=self._browse_file, width=7).pack(side='right')

    def _build_llm_card(self, parent):
        inner = self._card_frame(parent, '🤖  LLM Settings (Ollama — 100% Offline)')

        # Enable toggle
        uf = tk.Frame(inner, bg=C['card']); uf.pack(fill='x', pady=(0, 6))
        tk.Checkbutton(uf, text='Enable LLM analysis', variable=self._use_llm,
                       bg=C['card'], fg=C['accent'], activebackground=C['card'],
                       selectcolor='white', font=('Segoe UI', 9, 'bold')).pack(side='left')

        # Model picker
        mf = tk.Frame(inner, bg=C['card']); mf.pack(fill='x', pady=(0, 4))
        tk.Label(mf, text='Model:', bg=C['card'], fg=C['text'],
                 font=('Segoe UI', 9)).pack(side='left')
        self._model_cb = ttk.Combobox(mf, textvariable=self._llm_model,
                                       font=('Segoe UI', 9), width=24)
        self._model_cb['values'] = [
            'llama3.1:8b', 'llama3.2:3b', 'mistral:7b',
            'gemma2:9b', 'qwen2.5:7b', 'phi3.5:3.8b'
        ]
        self._model_cb.pack(side='left', padx=(6, 0))
        ttk.Button(mf, text='↻', command=self._refresh_models, width=2).pack(side='left', padx=3)

        # Status label
        self._llm_lbl = tk.Label(inner, text='', bg=C['card'], fg=C['muted'],
                                  font=('Segoe UI', 8), wraplength=320, justify='left')
        self._llm_lbl.pack(anchor='w')

        # Pull button
        self._pull_btn = ttk.Button(inner, text='⬇  Pull model from Ollama',
                                     command=self._pull_model)
        self._pull_btn.pack(fill='x', pady=(4, 0))

    def _build_output_card(self, parent):
        inner = self._card_frame(parent, '⚙  Output Settings')

        df = tk.Frame(inner, bg=C['card']); df.pack(fill='x', pady=(0, 8))
        tk.Label(df, text='Save to:', bg=C['card'], fg=C['text'],
                 font=('Segoe UI', 9)).pack(anchor='w')
        df2 = tk.Frame(df, bg=C['card']); df2.pack(fill='x', pady=(3, 0))
        tk.Entry(df2, textvariable=self._out_dir, font=('Segoe UI', 8),
                 bg='#f8f9fa').pack(side='left', fill='x', expand=True, ipady=3)
        ttk.Button(df2, text='…', command=lambda: self._out_dir.set(
            filedialog.askdirectory() or self._out_dir.get()), width=3
                   ).pack(side='right', padx=(4, 0))

        cf = tk.Frame(inner, bg=C['card']); cf.pack(fill='x')
        for var, lbl, col in [
            (self._gen_pdf,  '📄 PDF',  C['danger']),
            (self._gen_html, '🌐 HTML', C['accent']),
            (self._gen_csv,  '📊 CSV',  C['success']),
        ]:
            tk.Checkbutton(cf, text=lbl, variable=var, bg=C['card'], fg=col,
                           activebackground=C['card'], selectcolor='white',
                           font=('Segoe UI', 9)).pack(side='left', padx=(0, 10))

    def _build_run_area(self, parent):
        f = tk.Frame(parent, bg=C['bg']); f.pack(fill='x')
        self._run_btn = tk.Button(f, text='🚀  ANALYZE LOG',
                                   bg=C['accent'], fg='white',
                                   font=('Segoe UI', 12, 'bold'),
                                   relief='flat', cursor='hand2',
                                   activebackground='#1a5a96',
                                   pady=10, command=self._start_analysis)
        self._run_btn.pack(fill='x')
        self._prog = ttk.Progressbar(f, variable=self._progress,
                                      maximum=100, mode='determinate')
        self._prog.pack(fill='x', pady=(5, 0))

        # ── LLM progress panel (hidden until LLM is running) ─────────────────
        self._llm_prog_frame = tk.Frame(parent, bg='#0d1a2a',
                                         highlightbackground='#2c7bb6',
                                         highlightthickness=1)
        # Not packed yet — shown dynamically

        # Phase label  e.g. "🤖 Writing narrative  (1 / 3)"
        self._llm_phase_lbl = tk.Label(self._llm_prog_frame,
                                        text='', bg='#0d1a2a', fg='#90caf9',
                                        font=('Segoe UI', 9, 'bold'))
        self._llm_phase_lbl.pack(anchor='w', padx=10, pady=(8, 2))

        # Token bar  ████████░░░░  312 tokens
        self._llm_token_bar_cv = tk.Canvas(self._llm_prog_frame,
                                            bg='#0d1a2a', height=14,
                                            highlightthickness=0)
        self._llm_token_bar_cv.pack(fill='x', padx=10, pady=(0, 2))

        # Stats row  ⏱ 00:42  |  6.2 tok/s  |  ~2:10 remaining
        self._llm_stats_lbl = tk.Label(self._llm_prog_frame,
                                        text='', bg='#0d1a2a', fg='#80cbc4',
                                        font=('Consolas', 8))
        self._llm_stats_lbl.pack(anchor='w', padx=10, pady=(0, 8))

    def _build_results_card(self, parent):
        outer = tk.Frame(parent, bg=C['card'],
                         highlightbackground=C['border'], highlightthickness=1)
        outer.pack(fill='x', pady=(0, 8))
        tk.Label(outer, text='✅  Generated Reports', bg=C['card'], fg=C['sidebar'],
                 font=('Segoe UI', 9, 'bold')).pack(anchor='w', padx=14, pady=(8, 3))
        ttk.Separator(outer, orient='horizontal').pack(fill='x', padx=14)
        self._res_inner = tk.Frame(outer, bg=C['card'])
        self._res_inner.pack(fill='x', padx=14, pady=8)
        tk.Label(self._res_inner, text='Reports appear here after analysis.',
                 bg=C['card'], fg=C['muted'], font=('Segoe UI', 9)).pack(pady=4)

    def _build_console_card(self, parent):
        outer = tk.Frame(parent, bg=C['card'],
                         highlightbackground=C['border'], highlightthickness=1)
        outer.pack(fill='both', expand=True)
        tk.Label(outer, text='🖥  Analysis Log', bg=C['card'], fg=C['sidebar'],
                 font=('Segoe UI', 9, 'bold')).pack(anchor='w', padx=14, pady=(8, 3))
        ttk.Separator(outer, orient='horizontal').pack(fill='x', padx=14)
        inner = tk.Frame(outer, bg=C['card']); inner.pack(fill='both', expand=True, padx=14, pady=8)
        sb = tk.Scrollbar(inner); sb.pack(side='right', fill='y')
        self._console = tk.Text(inner, height=10, bg=C['chat_bg'], fg=C['chat_fg'],
                                 font=('Consolas', 9), relief='flat', wrap='word',
                                 yscrollcommand=sb.set, state='disabled')
        self._console.pack(fill='both', expand=True)
        sb.config(command=self._console.yview)
        for tag, col in [('ok','#4caf50'),('warn','#ffb74d'),
                          ('err','#ef5350'),('info','#90caf9'),('llm','#ce93d8')]:
            self._console.tag_configure(tag, foreground=col)

    # ── Chat tab ─────────────────────────────────────────────────────────────

    def _build_chat_tab(self, parent):
        # Sub-header
        top = tk.Frame(parent, bg=C['sidebar'], height=38)
        top.pack(fill='x'); top.pack_propagate(False)
        tk.Label(top, text='💬  Chat with your flight log — reasoning powered by local LLM',
                 bg=C['sidebar'], fg='white', font=('Segoe UI', 9)).pack(side='left', padx=14, pady=8)
        ttk.Button(top, text='🗑 Clear', command=self._clear_chat).pack(side='right', padx=10, pady=6)

        # Quick-action row
        qa = tk.Frame(parent, bg=C['bg']); qa.pack(fill='x', padx=10, pady=(8, 4))
        tk.Label(qa, text='Quick:', bg=C['bg'], fg=C['muted'],
                 font=('Segoe UI', 8)).pack(side='left', padx=(0, 6))
        for lbl, q in [
            ('📋 Full Narrative',
             'Write a complete end-to-end analysis of this flight covering timeline, '
             'sensor health, anomalies, and your airworthiness verdict.'),
            ('🔍 Pattern Detection',
             'What subtle patterns or early-warning signs do you see beyond the detected anomalies?'),
            ('🔧 Maintenance Plan',
             'Generate a prioritised maintenance checklist. What must be fixed before the next flight?'),
            ('⚠ Risk Assessment',
             'What was the actual risk level of this flight? What could have gone wrong '
             'and under what conditions would this have become an incident?'),
        ]:
            tk.Button(qa, text=lbl, bg=C['card'], fg=C['accent'],
                      font=('Segoe UI', 8), relief='flat', cursor='hand2',
                      highlightbackground=C['border'], highlightthickness=1,
                      padx=8, pady=3,
                      command=lambda q=q: self._send_chat(q)
                      ).pack(side='left', padx=(0, 5))

        # Anomaly deep-dive row (populated after analysis)
        self._anom_row = tk.Frame(parent, bg=C['bg'])
        self._anom_row.pack(fill='x', padx=10, pady=(0, 4))

        # Chat display
        chat_outer = tk.Frame(parent, bg=C['card'],
                               highlightbackground=C['border'], highlightthickness=1)
        chat_outer.pack(fill='both', expand=True, padx=10, pady=(0, 6))
        sb = tk.Scrollbar(chat_outer); sb.pack(side='right', fill='y')
        self._chat_disp = tk.Text(chat_outer, bg=C['chat_bg'], fg=C['chat_fg'],
                                   font=('Segoe UI', 10), relief='flat',
                                   wrap='word', state='disabled',
                                   yscrollcommand=sb.set, padx=14, pady=10)
        self._chat_disp.pack(fill='both', expand=True)
        sb.config(command=self._chat_disp.yview)
        self._chat_disp.tag_configure('u_name', foreground='#90caf9', font=('Segoe UI', 9, 'bold'))
        self._chat_disp.tag_configure('u_text', foreground='#c8d3e0')
        self._chat_disp.tag_configure('a_name', foreground='#80cbc4', font=('Segoe UI', 9, 'bold'))
        self._chat_disp.tag_configure('a_text', foreground='#e8f5e9')
        self._chat_disp.tag_configure('sys',    foreground='#888888', font=('Segoe UI', 8, 'italic'))
        self._chat_disp.tag_configure('wait',   foreground='#ce93d8', font=('Segoe UI', 9, 'italic'))

        # Input area
        inp = tk.Frame(parent, bg=C['bg']); inp.pack(fill='x', padx=10, pady=(0, 8))
        self._chat_in = tk.Text(inp, height=3, bg='#2a3344', fg=C['chat_fg'],
                                 font=('Segoe UI', 10), relief='flat',
                                 insertbackground='white', wrap='word', padx=10, pady=8)
        self._chat_in.pack(side='left', fill='x', expand=True)
        self._chat_in.bind('<Return>', self._on_enter)

        sf = tk.Frame(inp, bg=C['bg']); sf.pack(side='right', padx=(6, 0))
        self._send_btn = tk.Button(sf, text='Send\n▶',
                                    bg=C['accent'], fg='white',
                                    font=('Segoe UI', 9, 'bold'),
                                    relief='flat', cursor='hand2',
                                    activebackground='#1a5a96',
                                    padx=14, pady=8, command=self._send_chat)
        self._send_btn.pack(fill='both', expand=True)

        self._chat_sys('💡 Load a flight log → run analysis → then ask anything.\n'
                       'Examples:\n'
                       '  "What caused the EKF yaw alignment mid-flight?"\n'
                       '  "Was the vibration level dangerous?"\n'
                       '  "Could this drone safely fly again tomorrow?"')

    # ─── Logic helpers ────────────────────────────────────────────────────────

    def _check_ollama(self):
        def _run():
            running = is_ollama_running()
            if running:
                models = list_models()
                txt, col = f'● Ollama: running', '#4caf50'
                lbl = f'Running. Models: {", ".join(models[:3]) or "none — click Pull"}'
                if models: self._model_cb['values'] = models
            else:
                txt, col = '● Ollama: offline', '#ef5350'
                lbl = ('Ollama not found. Download from https://ollama.com\n'
                       f'Then run:  ollama pull {DEFAULT_MODEL}')
            self._ollama_lbl.configure(text=txt, fg=col)
            self._llm_lbl.configure(text=lbl,
                                    fg=C['success'] if running else C['danger'])
        threading.Thread(target=_run, daemon=True).start()

    def _refresh_models(self):
        m = list_models()
        if m:
            self._model_cb['values'] = m
            self._log(f'Models: {", ".join(m)}', 'info')
        else:
            self._log('No models found — is Ollama running?', 'warn')

    def _pull_model(self):
        model = self._llm_model.get().strip()
        self._pull_btn.configure(state='disabled', text='⏳ Pulling…')
        self._log(f'Pulling {model}… (may take several minutes on first run)', 'llm')

        def _run():
            ok = llm_module.pull_model(model, progress_cb=lambda s: self._log(f'[pull] {s}', 'llm'))
            if ok:
                self._log(f'{model} is ready!', 'ok')
                self.root.after(0, self._refresh_models)
            else:
                self._log(f'Pull failed for {model}', 'err')
            self.root.after(0, lambda: self._pull_btn.configure(
                state='normal', text='⬇  Pull model from Ollama'))

        threading.Thread(target=_run, daemon=True).start()

    def _browse_file(self):
        p = filedialog.askopenfilename(
            title='Select ArduPilot Log',
            filetypes=[('ArduPilot Logs', '*.bin *.tlog *.log'), ('All', '*.*')])
        if p: self._set_file(p)

    def _on_drop(self, e):
        p = e.data.strip().strip('{}')
        if os.path.isfile(p): self._set_file(p)

    def _set_file(self, path):
        self._log_path.set(path)
        self._drop_lbl.configure(text=f'✓  {os.path.basename(path)}', fg=C['success'])
        stem = os.path.splitext(os.path.basename(path))[0]
        self._out_dir.set(os.path.join(os.path.dirname(path), f'{stem}_analysis'))
        self._log(f'Loaded: {path}', 'info')
        self._status.set(f'Ready: {os.path.basename(path)}')

    def _log(self, msg, tag=''):
        ts = datetime.now().strftime('%H:%M:%S')
        self._console.configure(state='normal')
        self._console.insert('end', f'[{ts}] {msg}\n', tag)
        self._console.see('end')
        self._console.configure(state='disabled')

    def _set_status(self, msg):
        self._status.set(msg); self.root.update_idletasks()

    def _set_prog(self, v):
        self._progress.set(v); self.root.update_idletasks()

    # ── Analysis pipeline ────────────────────────────────────────────────────

    def _start_analysis(self):
        p = self._log_path.get().strip()
        if not p:
            messagebox.showwarning('No File', 'Please select a log file first.'); return
        if not os.path.isfile(p):
            messagebox.showerror('Not Found', f'File not found:\n{p}'); return

        self._run_btn.configure(state='disabled', text='⏳  Analysing…')
        self._set_prog(0)
        self._results = {}
        for w in self._res_inner.winfo_children(): w.destroy()
        threading.Thread(target=self._run_pipeline, daemon=True).start()

    def _run_pipeline(self):
        path     = self._log_path.get().strip()
        out_dir  = self._out_dir.get().strip()
        stem     = os.path.splitext(os.path.basename(path))[0]
        plots_d  = os.path.join(out_dir, 'plots')
        csv_d    = os.path.join(out_dir, 'csv')
        os.makedirs(plots_d, exist_ok=True)

        try:
            # 1 — Parse
            self._log('Parsing binary log…', 'info'); self._set_status('Parsing…')
            self._records = parse(path,
                                  progress_cb=lambda p: self._set_prog(int(p * 0.25)))
            total = sum(len(v) for v in self._records.values())
            self._log(f'{total:,} records · {len(self._records)} message types', 'ok')

            # 2 — Analyze
            self._log('Anomaly detection…', 'info'); self._set_status('Analysing…')
            self._set_prog(28)
            self._summary  = analyze(self._records)
            self._timeline = build_timeline(self._records)
            nc = sum(1 for a in self._summary.anomalies if a.severity == 'CRITICAL')
            self._log(f'Flight: {self._summary.flight_duration_s:.1f}s | '
                      f'Alt: {self._summary.max_alt_agl_m:.1f}m | '
                      f'{len(self._summary.anomalies)} anomalies ({nc} critical)',
                      'warn' if nc else 'ok')

            # 3 — Load LLM context
            if self._use_llm.get():
                self._llm.model = self._llm_model.get()
                self._llm.load_flight(self._summary, self._timeline, self._records)
                if is_ollama_running():
                    self._log(f'LLM ready: {self._llm.model}', 'llm')
                else:
                    self._log('Ollama offline — LLM sections will be skipped.', 'warn')

            # 4 — Plots
            self._log('Generating plots…', 'info'); self._set_status('Plotting…')
            self._set_prog(35)
            plot_paths = generate_all_plots(self._records, out_dir=plots_d)
            self._log(f'{len(plot_paths)} plots ready', 'ok')
            self._set_prog(52)

            # 5 — LLM content (streaming with live progress)
            llm_content = {'narrative': '', 'patterns': '', 'maintenance': ''}
            if self._use_llm.get() and self._llm.is_ready():

                # Typical token budgets per task (for ETA estimation)
                token_budgets = {
                    'narrative':   2000,
                    'patterns':    1000,
                    'maintenance': 800,
                }
                tasks = [
                    ('narrative',   self._llm.stream_full_narrative,    'Writing narrative'),
                    ('patterns',    self._llm.stream_pattern_detection, 'Detecting patterns'),
                    ('maintenance', self._llm.stream_maintenance_plan,  'Building maintenance plan'),
                ]

                # Show LLM progress panel
                self.root.after(0, self._show_llm_progress_panel)

                for task_idx, (key, stream_fn, label) in enumerate(tasks):
                    phase_text = f'🤖  {label}   ({task_idx + 1} / {len(tasks)})'
                    self.root.after(0, lambda t=phase_text: self._llm_phase_lbl.configure(text=t))
                    self._log(f'LLM: {label}…', 'llm')
                    self._set_status(f'LLM: {label}…')

                    budget   = token_budgets[key]
                    tokens   = 0
                    full     = ''
                    t_start  = time.time()

                    for token in stream_fn():
                        full   += token
                        tokens += len(token.split())   # word-level approx

                        elapsed  = time.time() - t_start
                        tok_s    = tokens / elapsed if elapsed > 0.5 else 0
                        pct      = min(tokens / budget, 0.97)
                        eta_s    = ((budget - tokens) / tok_s) if tok_s > 1 else 0

                        self.root.after(0,
                            lambda p=pct, n=tokens, s=tok_s, e=elapsed, r=eta_s:
                            self._update_llm_progress(p, n, s, e, r))

                    llm_content[key] = full
                    elapsed_total = time.time() - t_start
                    self._log(
                        f'LLM {label} done — '
                        f'{tokens} tokens in {elapsed_total:.0f}s '
                        f'({tokens/elapsed_total:.1f} tok/s)',
                        'llm'
                    )
                    self._set_prog(self._progress.get() + 9)

                # Hide LLM progress panel
                self.root.after(0, self._hide_llm_progress_panel)

            # 6 — Reports
            fname = os.path.basename(path)
            if self._gen_pdf.get():
                self._log('Building PDF…', 'info'); self._set_status('PDF…')
                pdf = os.path.join(out_dir, f'{stem}_analysis.pdf')
                generate_pdf(self._summary, self._timeline, plot_paths, pdf, fname,
                             llm_content=llm_content)
                self._results['pdf'] = pdf
                self._log(f'PDF: {os.path.getsize(pdf)//1024} KB', 'ok')
            self._set_prog(82)

            if self._gen_html.get():
                self._log('Building HTML…', 'info'); self._set_status('HTML…')
                from core.plots import generate_all_plots as gen_b64
                b64 = gen_b64(self._records, out_dir=None)
                html = os.path.join(out_dir, f'{stem}_analysis.html')
                generate_html(self._summary, self._timeline, b64, html, fname,
                              llm_content=llm_content)
                self._results['html'] = html
                self._log(f'HTML: {os.path.getsize(html)//1024} KB', 'ok')
            self._set_prog(92)

            if self._gen_csv.get():
                self._log('Exporting CSV…', 'info')
                os.makedirs(csv_d, exist_ok=True)
                export_csv(self._records, csv_d, fname)
                t0, t1 = self._summary.arm_time_s, self._summary.disarm_time_s
                if t1 > t0:
                    export_flight_data_csv(self._records, t0, t1,
                                           os.path.join(csv_d, f'{stem}_merged.csv'))
                self._results['csv_dir'] = csv_d
                self._log('CSV done', 'ok')

            self._set_prog(100)
            self._set_status(f'✓ Complete — {out_dir}')
            self._log('Analysis complete! ✓', 'ok')
            self.root.after(0, self._show_results)
            self.root.after(0, self._populate_anomaly_btns)

        except Exception as ex:
            import traceback
            self._log(f'ERROR: {ex}\n{traceback.format_exc()}', 'err')
            self._set_status(f'Error: {ex}')
            self.root.after(0, lambda: messagebox.showerror('Error', str(ex)))
        finally:
            self.root.after(0, lambda: self._run_btn.configure(
                state='normal', text='🚀  ANALYZE LOG'))

    # ── LLM progress panel controls ──────────────────────────────────────────

    def _show_llm_progress_panel(self):
        """Slide the LLM progress panel into view below the progress bar."""
        self._llm_prog_frame.pack(fill='x', pady=(6, 0))
        self._llm_phase_lbl.configure(text='')
        self._llm_stats_lbl.configure(text='')
        self._llm_token_bar_cv.delete('all')

    def _hide_llm_progress_panel(self):
        """Remove the LLM progress panel."""
        self._llm_prog_frame.pack_forget()

    def _update_llm_progress(self, pct: float, tokens: int,
                              tok_s: float, elapsed: float, eta_s: float):
        """
        Redraw the token progress bar and stats label.

        pct     — 0.0 – 1.0 fill fraction
        tokens  — words generated so far (approximation)
        tok_s   — words per second
        elapsed — seconds since this task started
        eta_s   — estimated seconds remaining
        """
        # ── Token bar ─────────────────────────────────────────────────────────
        cv = self._llm_token_bar_cv
        cv.update_idletasks()
        w = cv.winfo_width() or 320
        h = 14

        cv.delete('all')
        # Background track
        cv.create_rectangle(0, 0, w, h, fill='#1e2d3e', outline='')
        # Filled portion — gradient-ish using two rects
        fill_w = int(w * pct)
        if fill_w > 0:
            cv.create_rectangle(0, 0, fill_w, h,     fill='#1565c0', outline='')
            cv.create_rectangle(0, 0, fill_w, h // 2, fill='#1e88e5', outline='')
        # Pulsing "active" edge dot
        if fill_w < w:
            cv.create_rectangle(fill_w, 2, fill_w + 3, h - 2, fill='#90caf9', outline='')
        # Percentage text centred
        cv.create_text(w // 2, h // 2, text=f'{int(pct * 100)}%',
                       fill='white', font=('Consolas', 7, 'bold'))

        # ── Stats label ───────────────────────────────────────────────────────
        def _fmt_t(s):
            s = int(s)
            return f'{s // 60:02d}:{s % 60:02d}'

        speed_str = f'{tok_s:.1f} tok/s' if tok_s > 0 else '…'
        eta_str   = f'~{_fmt_t(eta_s)} left' if eta_s > 5 and tok_s > 0 else 'finishing…'

        self._llm_stats_lbl.configure(
            text=f'⏱ {_fmt_t(elapsed)}   |   {speed_str}   |   {eta_str}   |   {tokens} tokens'
        )

    # ── Results ──────────────────────────────────────────────────────────────

    def _show_results(self):
        for w in self._res_inner.winfo_children(): w.destroy()
        s = self._summary
        if s:
            sf = tk.Frame(self._res_inner, bg=C['card']); sf.pack(fill='x', pady=(0, 8))
            crit = sum(1 for a in s.anomalies if a.severity == 'CRITICAL')
            warn = sum(1 for a in s.anomalies if a.severity == 'WARNING')
            for val, lbl, col in [
                (f'{s.flight_duration_s:.0f}s', 'Duration', C['accent']),
                (f'{s.max_alt_agl_m:.1f}m',     'Max Alt',  C['success']),
                (f'{crit}C/{warn}W', 'Anomalies',
                 C['danger'] if crit else C['warning'] if warn else C['success']),
            ]:
                f = tk.Frame(sf, bg=col, padx=8, pady=5)
                f.pack(side='left', expand=True, fill='x', padx=2)
                tk.Label(f, text=val, bg=col, fg='white',
                         font=('Segoe UI', 12, 'bold')).pack()
                tk.Label(f, text=lbl, bg=col, fg='white', font=('Segoe UI', 7)).pack()

            if s.anomalies:
                tk.Label(self._res_inner, text='Detected:', bg=C['card'], fg=C['text'],
                         font=('Segoe UI', 8, 'bold')).pack(anchor='w')
                for a in s.anomalies[:4]:
                    f = tk.Frame(self._res_inner, bg=C['card']); f.pack(fill='x')
                    col = SEVERITY_FG.get(a.severity, C['muted'])
                    tk.Label(f, text='●', bg=C['card'], fg=col,
                             font=('Segoe UI', 10)).pack(side='left')
                    tk.Label(f, text=f'[{a.severity}] {a.title}',
                             bg=C['card'], fg=col, font=('Segoe UI', 8),
                             wraplength=240, justify='left').pack(side='left')

        bf = tk.Frame(self._res_inner, bg=C['card']); bf.pack(fill='x', pady=(8, 0))
        for lbl, col, cmd in [
            ('📄 Open PDF',        C['danger'],  lambda: self._open(self._results.get('pdf'))),
            ('🌐 Open HTML Report',C['accent'],  lambda: webbrowser.open(f'file://{self._results.get("html")}')),
            ('📊 Open CSV Folder', C['success'], lambda: self._open(self._results.get('csv_dir'))),
            ('📁 Output Folder',   C['muted'],   lambda: self._open(self._out_dir.get())),
        ]:
            if lbl.startswith('📄') and 'pdf' not in self._results: continue
            if lbl.startswith('🌐') and 'html' not in self._results: continue
            if lbl.startswith('📊') and 'csv_dir' not in self._results: continue
            tk.Button(bf, text=lbl, bg=col, fg='white',
                      font=('Segoe UI', 9, 'bold'), relief='flat', cursor='hand2',
                      pady=5, command=cmd).pack(fill='x', pady=2)

    def _populate_anomaly_btns(self):
        for w in self._anom_row.winfo_children(): w.destroy()
        if not self._summary or not self._summary.anomalies: return
        tk.Label(self._anom_row, text='Deep-dive:', bg=C['bg'], fg=C['muted'],
                 font=('Segoe UI', 8)).pack(side='left', padx=(0, 6))
        for a in self._summary.anomalies:
            col = SEVERITY_FG.get(a.severity, C['muted'])
            tk.Button(self._anom_row,
                      text=f'🔍 {a.title[:28]}',
                      bg=C['card'], fg=col,
                      font=('Segoe UI', 8), relief='flat', cursor='hand2',
                      highlightbackground=col, highlightthickness=1,
                      padx=7, pady=3,
                      command=lambda t=a.title: self._send_chat(
                          f'Do a deep-dive investigation of this anomaly: "{t}". '
                          'Cover the exact timeline, which sensors were affected, '
                          'the most likely root cause with evidence, and specific repairs needed.')
                      ).pack(side='left', padx=(0, 5))

    def _open(self, path):
        if not path: return
        os.makedirs(path, exist_ok=True) if os.path.isdir(path) or not os.path.exists(path) else None
        try:
            if sys.platform == 'win32':    os.startfile(path)
            elif sys.platform == 'darwin': subprocess.call(['open', path])
            else:                          subprocess.call(['xdg-open', path])
        except Exception as e:
            messagebox.showerror('Error', str(e))

    # ── Chat ─────────────────────────────────────────────────────────────────

    def _chat_write(self, text, tag):
        self._chat_disp.configure(state='normal')
        self._chat_disp.insert('end', text, tag)
        self._chat_disp.see('end')
        self._chat_disp.configure(state='disabled')

    def _chat_sys(self, msg):
        self._chat_write(msg + '\n\n', 'sys')

    def _clear_chat(self):
        self._chat_hist.clear()
        self._chat_disp.configure(state='normal')
        self._chat_disp.delete('1.0', 'end')
        self._chat_disp.configure(state='disabled')
        self._chat_sys('🗑  Chat cleared.')

    def _on_enter(self, event):
        if event.state & 0x1: return   # Shift+Enter = newline
        self._send_chat()
        return 'break'

    def _send_chat(self, prefill: str = None):
        # Guard checks
        if not self._summary:
            self._chat_sys('⚠  Please load and analyse a flight log first.'); return
        if not self._llm.is_ready():
            if not is_ollama_running():
                self._chat_sys('⚠  Ollama is not running.\n'
                               'Start it: open a terminal and run  ollama serve\n'
                               f'Then pull the model:  ollama pull {self._llm_model.get()}')
            else:
                self._chat_sys('⚠  Flight data not loaded into LLM — re-run analysis.')
            return

        q = prefill or self._chat_in.get('1.0', 'end').strip()
        if not q: return
        self._chat_in.delete('1.0', 'end')

        # Display user message
        self._chat_write('\nYou\n', 'u_name')
        self._chat_write(q + '\n', 'u_text')

        # Thinking indicator
        self._chat_write('\nAnalyst  ⏳\n', 'a_name')
        self._send_btn.configure(state='disabled')

        def _stream():
            import time as _time

            # Remove the ⏳ from the header line and replace with live timer tag
            self._chat_disp.configure(state='normal')
            idx = self._chat_disp.search('⏳', '1.0', 'end')
            if idx:
                self._chat_disp.delete(idx, f'{idx}+2c')
            # Insert a uniquely-named mark we can update
            self._chat_disp.mark_set('llm_timer_start', 'end-1c')
            self._chat_disp.configure(state='disabled')

            full       = ''
            tokens     = 0
            t_start    = _time.time()
            last_ui    = 0.0   # throttle UI updates to ~10 fps

            # ── live timer tag in the header (updated every ~0.1s) ───────────
            # We'll keep a small label just above the streaming text.
            # Easiest: update the a_name line that's already there.
            # We find it by searching backwards for 'Analyst' near the mark.

            def _update_timer():
                """Called periodically to refresh the elapsed/token counter."""
                if not full and not self._send_btn['state'] == 'disabled':
                    return   # already done
                elapsed = _time.time() - t_start
                tok_s   = tokens / elapsed if elapsed > 0.5 else 0
                m, s    = int(elapsed) // 60, int(elapsed) % 60
                speed   = f'{tok_s:.1f} tok/s' if tok_s > 0 else '…'
                label   = f'Analyst  ⏱ {m:02d}:{s:02d}  {tokens} tokens  {speed}'

                # Find and update the 'Analyst' header line in the text widget
                self._chat_disp.configure(state='normal')
                pos = self._chat_disp.search('\nAnalyst', '1.0', 'end',
                                             backwards=True)
                if pos:
                    line_end = f'{pos}+1l'
                    self._chat_disp.delete(f'{pos}+1c', line_end)
                    self._chat_disp.insert(f'{pos}+1c', label, 'a_name')
                self._chat_disp.configure(state='disabled')
                self.root.update_idletasks()

                # Reschedule while still streaming
                if getattr(self, '_chat_streaming', False):
                    self.root.after(250, _update_timer)

            self._chat_streaming = True
            self.root.after(250, _update_timer)

            for token in self._llm.stream_chat(self._chat_hist, q):
                full   += token
                tokens += len(token.split())
                self._chat_write(token, 'a_text')

                # Throttle update_idletasks so GUI stays smooth
                now = _time.time()
                if now - last_ui > 0.05:
                    self.root.update_idletasks()
                    last_ui = now

            self._chat_streaming = False
            elapsed = _time.time() - t_start
            self._chat_write(
                f'\n\n⏱ {int(elapsed)}s  ·  ~{tokens} tokens'
                f'  ·  {tokens/elapsed:.1f} tok/s\n',
                'sys'
            )

            # Save to history (keep last 20 turns)
            self._chat_hist.append({'role': 'user',      'content': q})
            self._chat_hist.append({'role': 'assistant', 'content': full})
            if len(self._chat_hist) > 20:
                self._chat_hist = self._chat_hist[-20:]

            self.root.after(0, lambda: self._send_btn.configure(state='normal'))

        threading.Thread(target=_stream, daemon=True).start()


# ─── Entry ────────────────────────────────────────────────────────────────────

def main():
    root = TkinterDnD.Tk() if DND_AVAILABLE else tk.Tk()
    try: root.iconbitmap(os.path.join(BASE_DIR, 'icon.ico'))
    except Exception: pass
    try:
        s = ttk.Style(); s.theme_use('clam')
    except Exception:
        pass
    App(root)
    root.mainloop()


if __name__ == '__main__':
    main()
