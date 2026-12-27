"""Local setup and play window. The build worker runs outside Tk's event loop."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from brand import INK, PANEL, TILE, EDGE, MUTED, WHITE, ICE, BLUE, AMBER, FONT, BOLD, MONO, rail, window_icon
from update_window import UpdatePanel
from first_run import TITLES, default_home, current, snapshot, atomic
from media_common import ROOT, external
from prepare_windows import VERSION, PACKAGES, environment, prepare, ready

DISPLAY = {'1280 × 960   ·   window': '2', '640 × 480   ·   window': '1', 'Fullscreen': 'full'}
PICTURE = {'Original': 'off', 'Detail   ·   2×': 'detail', 'Lift shadows   ·   2×': 'shadows'}
TEXTURES = {'Original': 'original', 'Filtered pages   ·   2×': 'pages', 'Custom + filtered': 'custom'}
SOUND = {'Original   ·   44.1 kHz': 'original', 'Mixer only   ·   48 kHz': 'mixer',
         'Studio   ·   48 kHz': 'studio', 'Local masters   ·   48 kHz': 'restored'}
MOVIES = {'Original': 'no', 'Cubic   ·   4×': 'yes'}
PACK = {'Studio sound': 'studio', 'Filtered 3D pages': 'pages',
        'Custom artwork': 'custom', 'Local WAV masters': 'restored'}
FIELDS = {'Display': DISPLAY, 'Final picture': PICTURE, 'Movies': MOVIES,
          'Textures': TEXTURES, 'Sound': SOUND}


def by_value(mapping, value):
    return next((k for k, v in mapping.items() if v == value), next(iter(mapping)))


def options(state):
    args = ['--picture', state['Final picture'], '--sound', state['Sound'],
            '--textures', state['Textures']]
    args += ['--scale', '1' if state['Display'] == '1' else '2']
    if state['Display'] == 'full':
        args.append('--fullscreen')
    if state['Movies'] == 'yes':
        args.append('--movies')
    return args


def cache_paths(home, sdk):
    private = home / 'tools' / VERSION[:16]
    return (sdk or private).resolve(), home / 'downloads'


def job_list(action, ed, state, packs, play_after):
    if action == 'install':
        return [('install', None)] + ([('play', None)] if play_after else [])
    if action == 'play':
        missing = [('pack', item) for item in (state['Textures'], state['Sound'])
                   if item in ('pages', 'studio') and item not in packs]
        return missing + [('play', None)]
    return [(action, None)]


class App:
    def __init__(self, root, home, sdk=None):
        self.root = root
        self.home = external(home)
        self.sdk, self.cache = cache_paths(self.home, sdk)
        self.busy = False
        self.updates = UpdatePanel(self)
        self.alerts = queue.Queue()
        self.latest = None
        self.status = tk.StringVar()
        self.source = tk.StringVar()
        self.auto = tk.BooleanVar(value=True)
        self.language = tk.StringVar()
        self.settings = {name: tk.StringVar(value=next(iter(table))) for name, table in FIELDS.items()}
        self.installations = snapshot(self.home)
        try:
            stored = json.loads((self.home / 'choices.json').read_bytes())
            self.preferences = stored if isinstance(stored, dict) else {}
        except (OSError, ValueError):
            self.preferences = {}
        self.ed = self.preferences.get('edition')
        if self.ed not in self.installed():
            self.ed = next(iter(self.installed()), None)
        self.setup = self.ed is None
        root.title('OpenMIB   /   PC 1997')
        root.configure(bg=INK)
        root.geometry('956x646')
        root.resizable(False, False)
        root.protocol('WM_DELETE_WINDOW', self.close)
        root.option_add('*TCombobox*Listbox.font', (FONT, -14))
        style = ttk.Style(root)
        style.theme_use('clam')
        style.configure('TCombobox', foreground=WHITE, fieldbackground=TILE, background=TILE,
                        lightcolor=EDGE, darkcolor=EDGE, bordercolor=EDGE, padding=7, arrowcolor=ICE,
                        selectbackground=TILE, selectforeground=WHITE)
        style.map('TCombobox', fieldbackground=[('readonly', TILE)], foreground=[('readonly', WHITE)],
                  selectbackground=[('readonly', TILE)], selectforeground=[('readonly', WHITE)],
                  bordercolor=[('focus', ICE)])
        style.configure('TProgressbar', troughcolor=EDGE, borderwidth=0, background=ICE, thickness=4)
        self.icon = window_icon(root)
        self.chart = rail(root)
        self.chart.place(x=0,y=0)
        self.body = tk.Frame(root, bg=PANEL)
        self.body.place(x=282, y=0, width=674, height=646)
        self.paint()

    def installed(self):
        return [e for e in TITLES if self.installations.get(e, {}).get('ready')]

    def packs(self):
        return [] if self.setup else self.installations[self.ed]['packs']

    def style_button(self, widget, primary=False, quiet=False):
        normal = ICE if primary else PANEL if quiet else TILE
        fg = INK if primary else MUTED if quiet else WHITE
        hot = '#ccf5ff' if primary else '#25374b'
        widget.configure(font=(BOLD, -15 if primary else -13), borderwidth=0, relief='flat',
                         highlightthickness=0, cursor='hand2', activebackground=hot, fg=fg, bg=normal,
                         activeforeground=INK if primary else ICE, disabledforeground='#6d7e90',
                         takefocus=True)
        widget.bind('<Enter>', lambda e: widget.configure(bg=hot) if widget['state'] != 'disabled' else None)
        widget.bind('<Leave>', lambda e: widget.configure(bg=normal))
        widget.bind('<FocusIn>', lambda e: widget.configure(bg=hot))
        widget.bind('<FocusOut>', lambda e: widget.configure(bg=normal))
        widget.bind('<Return>', lambda e: widget.invoke())
        return widget

    def button(self, x, y, w, h, text, command, primary=False, quiet=False):
        field = self.style_button(tk.Button(self.body, text=text, command=command), primary, quiet)
        field.place(x=x,y=y,width=w,height=h)
        self.interactive.append(field)
        return field

    def label(self, x, y, text, size=14, color=MUTED, font=FONT, **kwargs):
        label = tk.Label(self.body, text=text, font=(font, -size), fg=color, bg=PANEL,
                         anchor='w', padx=0, pady=0, bd=0, justify='left', **kwargs)
        label.place(x=x,y=y)
        return label

    def line(self,y):
        tk.Frame(self.body,bg=EDGE).place(x=34,y=y,width=606,height=1)

    def combo(self, x, y, w, label, values, var, fn=None):
        self.label(x, y, label, 13, MUTED, BOLD)
        box = ttk.Combobox(self.body, values=list(values), state='readonly',
                           font=(FONT,-14), textvariable=var, takefocus=True)
        box.place(x=x, y=y+23, width=w, height=37)
        self.interactive.append(box)
        if fn:
            box.bind('<<ComboboxSelected>>', fn)
        return box

    def values(self):
        return {name: table[self.settings[name].get()] for name, table in FIELDS.items()}

    def apply(self, values):
        for name, table in FIELDS.items():
            label = by_value(table, values.get(name))
            self.settings[name].set(label if label in self.fields[name]['values'] else next(iter(table)))
        self.refresh()

    def preset(self, enhanced):
        state = {'Display': self.values()['Display']}
        if enhanced:
            state.update({'Final picture': 'detail', 'Movies': 'yes', 'Textures': 'pages',
                          'Sound': 'studio'})
        self.apply(state)

    def pick(self, folder):
        path = (filedialog.askdirectory(title='Select the root of your PC disc', mustexist=True)
                if folder else filedialog.askopenfilename(title='Select your PC image',
                  filetypes=[('PC disc image', '*.img *.iso *.bin *.cue *.zip'), ('All files', '*.*')]))
        if path:
            self.source.set(path)
            self.refresh()

    def select(self, *_):
        self.ed = next(k for k in self.installed() if TITLES[k] == self.language.get())
        self.paint()

    def switch(self):
        if not self.busy:
            self.setup = not self.setup
            self.paint()

    def paint(self, notice=None):
        for child in self.body.winfo_children():
            child.destroy()
        self.interactive = []
        self.fields = {}
        self.label(34, 23, '01   /   DISC SETUP' if self.setup else '02   /   FIELD OPERATIONS', 13, ICE, MONO)
        self.button(366,14,120,32,'Updates…',self.updates.show)
        if self.installed():
            self.button(498, 14, 142, 32, '‹   Back to player' if self.setup else '+   Set up a disc', self.switch)
        self.label(32, 46, 'Select your disc' if self.setup else 'Ready to play', 31, WHITE, BOLD)
        if self.setup:
            self.label(34, 98, 'UK English or Italian PC 1.00. Choose an image or the folder containing MiB.exe.', 14)
            entry = tk.Entry(self.body, textvariable=self.source, bg=TILE, fg=WHITE,
                             insertbackground=ICE, selectbackground=BLUE, selectforeground=WHITE,
                             font=(FONT,-14), relief='flat', bd=8)
            entry.place(x=34,y=130,width=410,height=39)
            entry.bind('<KeyRelease>', self.refresh)
            self.interactive.append(entry)
            self.button(452,130,90,39,'Image…', lambda: self.pick(False))
            self.button(550,130,90,39,'Folder…', lambda: self.pick(True))
            self.label(34, 180, 'IMG   /   ISO   /   BIN   /   CUE   /   ZIP', 13, ICE, MONO)
            self.label(455, 179, 'Allow 4 GiB of free space', 13)
        else:
            self.language.set(TITLES[self.ed])
            self.combo(34, 100, 286, 'Installed edition', [TITLES[x] for x in self.installed()],
                       self.language, self.select)
            self.button(338, 123, 144, 37, 'Verify files', lambda: self.start('verify'))
            self.button(490, 123, 150, 37, 'Manage packs…', self.manage)
            self.label(34, 178, 'Each edition keeps its own saves. You can switch enhancements between sessions.', 13)
        self.line(215)
        self.label(34, 233, 'Presentation', 19, WHITE, BOLD)
        self.button(415, 228, 108, 33, 'Original', lambda: self.preset(False))
        self.button(531, 228, 109, 33, 'Enhanced', lambda: self.preset(True))
        for name, x, y, width in [('Display',34,276,192), ('Final picture',240,276,193),
                                  ('Movies',447,276,193), ('Textures',34,354,296),
                                  ('Sound',344,354,296)]:
            table = FIELDS[name]
            values = [k for k, v in table.items() if v not in ('custom', 'restored') or v in self.packs()]
            self.fields[name] = self.combo(x, y, width, name, values, self.settings[name], self.refresh)
        self.label(34, 428, 'Enhanced uses 2× textures, 2× final filtering, 4× movies and a 48 kHz sound bank.', 13)
        self.line(465)
        self.notice = self.label(34, 484, '', 14, AMBER, BOLD, textvariable=self.status, wraplength=600)
        self.bar = ttk.Progressbar(self.body, mode='indeterminate', length=605)
        self.bar.place(x=34, y=528, width=606, height=4)
        self.logs = self.button(34,552,90,43,'Details',self.details)
        if self.setup:
            auto = tk.Checkbutton(self.body,text='Play after setup',variable=self.auto, font=(FONT,-14),
                                  fg=MUTED,bg=PANEL,selectcolor=INK,activebackground=PANEL,
                                  activeforeground=WHITE,highlightthickness=0,anchor='w')
            auto.place(x=140,y=552,width=185,height=43)
            self.interactive.append(auto)
        else:
            self.button(132,552,122,43,'Save folder',self.open_saves)
        self.primary = self.button(367,552,273,43,'',self.main_action,True)
        self.label(34, 612, 'The original files stay untouched. Setup checks the player before activating it.'
                   if self.setup else 'F11   Fullscreen       F12   Scaling       Ctrl + Win   Release mouse', 13)
        values = {} if self.setup else self.preferences.get(self.ed, {})
        self.apply(values if isinstance(values, dict) else {})
        if notice:
            self.status.set(notice)

    def refresh(self, *_):
        if self.busy:
            return
        state = self.values()
        if self.setup:
            self.primary.configure(text='Set up OpenMIB    →')
            if not ready(self.sdk):
                notice = 'Setup needs the Windows tools. You can use a local kit or download them once.'
            else:
                notice = 'Windows tools ready. You can complete setup offline.'
            if self.source.get().strip():
                notice = 'Setup will verify the disc and build your selected options locally.'
            self.status.set(notice)
        else:
            missing = [k for k in ('pages', 'studio') if k in state.values() and k not in self.packs()]
            self.primary.configure(text='Build packs & play    →' if missing else 'Play    ▶')
            self.status.set('Missing packs will be built from your verified local files.' if missing
                            else 'Player installed. Your disc is no longer needed to start the game.')

    def main_action(self):
        if self.setup and not self.source.get().strip():
            self.status.set('Choose an image or folder first.')
            return
        self.start('install' if self.setup else 'play')

    def open_saves(self):
        dest = external(self.home/'saves'/self.ed)
        dest.mkdir(exist_ok=True, parents=True)
        os.startfile(dest)

    def details(self):
        if self.latest and self.latest.is_file():
            os.startfile(self.latest)
        else:
            messagebox.showinfo('OpenMIB', 'Your settings, logs and saves go in\n' + str(self.home) +
                                '\n\nAn original PC disc is required. The built-in HD options are '
                                'created locally. No retail assets are included.\n\n'
                                'OpenMIB by Andrei Kiralv and Coda. The player uses Vespera’s '
                                'mib-recomp and sp00nz’s pcrecomp.', parent=self.root)

    def manage(self):
        dialog = tk.Toplevel(self.root)
        dialog.title('Local HD packs')
        dialog.configure(bg=PANEL)
        dialog.geometry('530x405')
        dialog.resizable(False,False)
        dialog.transient(self.root)
        dialog.grab_set()
        dialog.bind('<Escape>', lambda e: dialog.destroy())
        name = tk.StringVar(value=next(iter(PACK)))
        path = tk.StringVar()
        note = tk.StringVar()
        tk.Label(dialog, text=TITLES[self.ed] + '   /   HD packs', anchor='w', bg=PANEL,
                 fg=WHITE, font=(BOLD, -21)).place(x=24,y=19)
        combo = ttk.Combobox(dialog, textvariable=name, values=list(PACK), state='readonly',font=(FONT,-14))
        combo.place(x=24,y=66,width=482,height=37)
        tk.Label(dialog, textvariable=note, wraplength=475, justify='left', anchor='nw',
                 bg=PANEL, fg=MUTED, font=(FONT, -14)).place(x=24,y=118,width=482,height=75)
        entry = tk.Entry(dialog, textvariable=path, bg=TILE, fg=WHITE, font=(FONT,-14),
                         insertbackground=ICE, disabledbackground=TILE, disabledforeground=MUTED,
                         relief='flat',bd=6)
        entry.place(x=24,y=196,width=370,height=36)
        def browse():
            selected = filedialog.askdirectory(parent=dialog, mustexist=True)
            if selected:
                path.set(selected)
        def button(x,y,w,label,fn,primary=False):
            b = self.style_button(tk.Button(dialog, text=label, command=fn), primary)
            b.place(x=x,y=y,width=w,height=37)
            return b
        select = button(404,196,102,'Folder…',browse)
        def update(*_):
            key = PACK[name.get()]
            note.set({'custom': 'Choose a folder containing Art with PNG or BMP replacements. '
                                'Open the catalog for names and sizes. Missing 3D pages use the filter.',
                      'restored': 'Choose a local folder of 48 kHz WAV masters keyed by original SHA-256. '
                                  'Unmatched voices, music and effects use studio resampling.',
                      'studio': 'Build a complete 48 kHz bank using SoXR. Keep mono, stereo, duration '
                                'and sample loops. No model or GPU is required.',
                      'pages': 'Build 269 filtered texture pages. Keep each original color palette '
                               'and transparent cutout. No external art is required.'}[key])
            state = 'normal' if key in ('custom', 'restored') else 'disabled'
            count = self.installations[self.ed].get('counts', {}).get(key)
            if count:
                note.set(f'Installed · {count:,} files.  ' + note.get())
            path.set('Using verified game files' if state == 'disabled' else '')
            entry.configure(state=state)
            select.configure(state=state)
        def submit():
            key = PACK[name.get()]
            source = path.get().strip().strip('"') if key in ('custom', 'restored') else None
            if key in ('custom', 'restored') and not source:
                note.set('Choose a source folder first.')
                return
            dialog.destroy()
            self.start('pack', key, source)
        def previous():
            if messagebox.askyesno('Use previous player?', 'Switch to the previous verified build? '
                                   'Both installations and your saves will remain.', parent=dialog):
                dialog.destroy()
                self.start('restore')
        def compare():
            import audition
            dialog.destroy()
            audition.show(self)
        combo.bind('<<ComboboxSelected>>', update)
        update()
        button(24,248,168,'Artwork catalog',lambda: os.startfile(current(self.home,self.ed)[0]/'artwork.json'))
        if self.installations[self.ed].get('previous'):
            button(196,248,167,'Previous installation',previous)
        if set(self.packs()).intersection(('studio', 'restored')):
            button(369,248,137,'Compare audio',compare)
        tk.Label(dialog, text='The current pack stays active until its replacement passes verification.',
                 bg=PANEL, fg=MUTED, font=(FONT,-13)).place(x=23,y=300)
        button(24,342,120,'Cancel',dialog.destroy)
        button(316,342,190,'Build pack    →',submit,True)

    def close(self):
        if self.updates.pending == 'install':
            self.status.set('Wait for the launcher update to finish.')
        elif self.busy:
            self.status.set('Wait for setup to finish or close the game first.')
        else:
            self.root.destroy()

    def start(self, action, pack=None, source=None):
        if self.busy:
            return
        download = False
        if not ready(self.sdk):
            missing = [p for p in PACKAGES.values() if not (self.cache / p['file']).is_file()]
            size = sum(p['size'] for p in missing)
            if size:
                download = messagebox.askyesno(
                    'Prepare OpenMIB tools',
                    f'Download {size/1e6:.0f} MB of pinned build tools and libraries? '
                    'This is a one-time step. Setup verifies each download and only reads '
                    'your disc locally.\n\nFor offline setup, place the downloaded tools in\n' + str(self.cache),
                    parent=self.root)
                if not download:
                    return
        if action == 'install':
            source = self.source.get().strip().strip('"')
            if not Path(source).exists():
                self.status.set('This path does not exist. Select an image or disc folder.')
                return
        state = self.values()
        if action == 'verify':
            for field in ('Textures', 'Sound'):
                if state[field] in ('pages', 'studio') and state[field] not in self.packs():
                    state[field] = 'original'
        jobs = job_list(action, self.ed, state, self.packs(), self.auto.get())
        if pack:
            jobs = [('pack', pack)]
        self.latest = self.home/'logs'/(datetime.now().strftime('%Y%m%d-%H%M%S-%f')+'-'+action+'.log')
        self.busy = True
        self.status.set('Preparing local tools…')
        for widget in self.interactive:
            if widget != self.logs:
                widget.configure(state='disabled')
        self.bar.start(14)
        self.primary.configure(text='Working…')
        args = (jobs, None if self.setup else self.ed, state, source, download)
        threading.Thread(target=self.worker, args=args, daemon=False).start()
        self.root.after(120,self.poll)

    def worker(self, jobs, ed, state, source, download):
        def say(message):
            self.alerts.put(('status',message))
        step = 'prepare'
        try:
            self.latest.parent.mkdir(parents=True,exist_ok=True)
            with self.latest.open('x',encoding='utf8') as log:
                if not ready(self.sdk):
                    prepare(self.sdk, self.cache, download, say)
                for step, pack in jobs:
                    error, done = None, None
                    game_error = False
                    argv = [self.sdk/'python/python.exe', '-B', '-u', '-s', ROOT/'tools/first_run.py',
                            step, '--home',self.home,'--sdk', self.sdk,*options(state)]
                    if ed:
                        argv += ['--edition',ed]
                    if pack:
                        argv += ['--pack',pack]
                    if source and step in ('pack', 'install'):
                        argv += ['--source',source]
                    env = environment()
                    if step == 'play':
                        say('Starting the game. Close it to return to the launcher.')
                    with subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT, text=True, encoding='utf8', errors='replace',
                                          env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)) as proc:
                        for line in proc.stdout:
                            log.write(line)
                            if line.startswith('@'):
                                log.flush()
                            text = line.strip()
                            if step == 'play' and ('MessageBoxA(type=0x50035)' in line or 'FATAL' in line):
                                game_error = True
                            if text.startswith('@progress '):
                                say(text[10:])
                            elif text.startswith('@ready '):
                                done = text[7:]
                            elif text.startswith('@error '):
                                error = text[7:]
                        rc = proc.wait()
                    if game_error:
                        raise ValueError('The game reported a file or runtime error. See Details for the log.')
                    if rc != 0 or done not in TITLES or ed and done != ed:
                        raise ValueError(error or f'{step.capitalize()} failed. See Details for the log.')
                    ed = done
                    if pack:
                        state['Sound' if pack in ('studio','restored') else 'Textures'] = pack
                    if step in ('install', 'pack', 'play', 'rebuild'):
                        self.preferences.update({ed: state, 'edition': ed})
                        atomic(self.home / 'choices.json', self.preferences)
            self.alerts.put(('done',(step,ed,None)))
        except Exception as exc:
            self.alerts.put(('done',(step,ed,str(exc))))

    def poll(self):
        while not self.alerts.empty():
            kind, msg = self.alerts.get()
            if kind == 'status':
                self.status.set(msg[:136])
                continue
            step,ed,error = msg
            self.busy = False
            self.bar.stop()
            self.installations = snapshot(self.home)
            if ed in self.installed():
                self.ed, self.setup = ed, False
            elif not self.installed():
                self.setup = True
            notice = {'install':'Installation verified. You can play now.',
                      'rebuild':'New player verified. The previous installation is available in Manage packs.',
                      'play':'Game closed. Your choices have been saved.',
                      'pack':'Pack checked and selected.',
                      'verify':'Game, player and installed packs verified.',
                      'restore':'Previous installation restored.'}
            selection = self.values() if step == 'verify' and not self.setup else None
            self.paint('Could not finish. Your previous installation is still available.'
                       if error and self.installed() else 'Could not finish. See Details for the log.'
                       if error else notice.get(step))
            if selection is not None and not error:
                self.apply(selection)
                self.status.set(notice[step])
            if error:
                messagebox.showerror('OpenMIB', error[:560], parent=self.root)
            return
        self.root.after(150,self.poll)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--home', type=Path, default=default_home())
    parser.add_argument('--check', action='store_true', help='Exercise the window without installing or playing')
    parser.add_argument('--sdk', type=Path)
    parser.add_argument('--source', type=Path, help='Preselect a disc without starting setup')
    args = parser.parse_args()
    root = tk.Tk()
    root.withdraw()
    try:
        app = App(root, args.home, args.sdk)
        if args.check:
            app.setup = True
            app.paint()
            app.preset(True)
            root.update_idletasks()
            if '--movies' not in options(app.values()) or app.values()['Sound'] != 'studio':
                raise RuntimeError('Launcher self-check failed.')
            root.destroy()
            return
        if args.source:
            app.setup = True
            app.source.set(str(args.source))
            app.paint()
    except Exception as e:
        if not args.check:
            messagebox.showerror('OpenMIB', str(e), parent=root)
        root.destroy()
        raise SystemExit(1) from e
    root.deiconify()
    if not args.source:
        root.after(650, app.updates.auto)
    root.mainloop()
