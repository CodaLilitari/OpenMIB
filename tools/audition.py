"""In-memory A/B listening from a verified installation. No audio export."""
from array import array
import ctypes
from io import BytesIO
import time
import wave

from first_run import current, pack_path, TITLES
from hd_audio import read_clip
from media_common import child, edition, inventory, plain, require, sha
from play_media import check_audio, pack_entries


class Bank:
    def __init__(self, home, ed):
        base, info = current(home, ed)
        game = plain(base / 'game')
        require(edition(game) == ed, 'The selected edition has changed.')
        self.sources = {'audio/' + key: path for key, path in
                        inventory(child(game, 'Audio'), {'.wav'}).items()}
        self.packs = {}
        for kind in ('studio', 'restored'):
            if kind in info['packs']:
                root = pack_path(base, info, kind)
                entries = pack_entries(root, ed, 'audio')
                require(entries.keys() == self.sources.keys(), 'Incomplete audio bank or disc files.')
                self.packs[kind] = root, entries
        require(self.packs, 'Build a sound bank in Manage packs first.')

    def master(self, key):
        return ('restored' in self.packs and
                self.packs['restored'][1][key]['processing'] == 'master')

    def matching(self, query, group):
        rows = next(iter(self.packs.values()))[1]
        search = query.strip().lower().replace('\\', '/')
        return [k for k in sorted(self.sources) if search in k[6:] and
                (group == 'All sounds' or group == 'Local masters' and self.master(k)
                 or group == 'Studio only' and not self.master(k)
                 or group == 'Stereo' and rows[k]['channels'] == 2)]

    def clips(self, key):
        require(key in self.sources, 'Select an installed sound.')
        raw = read_clip(self.sources[key])
        original = sha(raw)
        versions = {}
        for root, entries in self.packs.values():
            item = entries[key]
            require(item['source'] == original, 'Original recording changed.')
            label = 'Local master' if item['processing'] == 'master' else 'Studio'
            if label in versions:
                continue
            path = root
            for part in key.split('/'):
                path = plain(path / part)
            data = read_clip(path)
            require(sha(data) == item['sha256'], 'Sound bank changed. Use Verify files.')
            versions['Original'], versions[label] = check_audio(raw, data, key)
        return versions


def playable(clip):
    """Wrap the identical PCM in a canonical header, with sample loops disabled for audition."""
    buffer = BytesIO()
    with wave.open(buffer, 'wb') as out:
        out.setparams((clip.channels, clip.bits//8, clip.rate, 0, 'NONE', 'PCM'))
        out.writeframes(clip.data)
    return buffer.getvalue()


class Output:
    def __init__(self):
        library = ctypes.WinDLL('winmm', winmode=0x800)
        self.sound = library.PlaySoundW
        self.sound.argtypes = (ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint)
        self.sound.restype = ctypes.c_int
        self.buffer = None

    def stop(self):
        if self.buffer is not None:
            self.sound(None, None, 0)
            self.buffer = None

    def start(self, clip):
        self.stop()
        self.buffer = ctypes.create_string_buffer(playable(clip))
        # SND_ASYNC | SND_NODEFAULT | SND_MEMORY. Retain the buffer until stop.
        if not self.sound(self.buffer, None, 1 | 2 | 4):
            self.stop()
            raise OSError('Windows could not start audio. Check your output device.')


def peaks(clip, bars):
    samples = array('B' if clip.bits == 8 else 'h', clip.data)
    if clip.bits == 16:
        import sys
        if sys.byteorder != 'little':
            samples.byteswap()
    center, scale = (128, 128) if clip.bits == 8 else (0, 32768)
    count = len(samples)
    for k in range(bars):
        lo = k * count // bars
        block = samples[lo:max(lo+1, (k+1)*count//bars)]
        yield max(center-min(block), max(block)-center) / scale


def show(app):
    import tkinter as tk
    from tkinter import ttk, messagebox
    from brand import PANEL, TILE, MUTED, WHITE, ICE, BLUE, BOLD, MONO, FONT, AMBER

    try:
        bank = Bank(app.home, app.ed)
        output = Output()
    except Exception as exc:
        messagebox.showerror('Compare audio', str(exc)[:290], parent=app.root)
        return

    win = tk.Toplevel(app.root)
    win.title('Compare audio')
    win.configure(bg=PANEL)
    win.geometry('640x528')
    win.resizable(False, False)
    win.transient(app.root)
    win.grab_set()
    query, group = tk.StringVar(), tk.StringVar(value='All sounds')
    clips, rows, buttons = {}, [], {}
    timer = None

    def label(x, y, text, color=MUTED, font=FONT, size=14):
        w = tk.Label(win, text=text, fg=color, bg=PANEL, font=(font,-size), anchor='w')
        w.place(x=x,y=y)
        return w

    def button(x, y, width, text, fn, primary=False):
        b = app.style_button(tk.Button(win, text=text, command=fn), primary)
        b.place(x=x,y=y,width=width,height=37)
        return b

    label(22,15,TITLES[app.ed].upper()+'   /   LOCAL AUDIO',ICE,MONO,13)
    label(21,40,'Compare recordings',WHITE,BOLD,22)
    label(22,84,'Find a filename',MUTED,BOLD,13)
    count = label(456,84,'',ICE,MONO,12)
    find = tk.Entry(win, textvariable=query, bg=TILE, fg=WHITE, font=(FONT,-14),
                    insertbackground=ICE, relief='flat', bd=5)
    find.place(x=24,y=108,width=361,height=35)
    groups = ['All sounds', 'Stereo']
    if 'restored' in bank.packs:
        groups += ['Local masters', 'Studio only']
    combo = ttk.Combobox(win, values=groups, textvariable=group, state='readonly',font=(FONT,-14))
    combo.place(x=396,y=108,width=220,height=35)
    names = tk.Listbox(win, bg=TILE, fg=WHITE, borderwidth=0, selectbackground=BLUE,
                       selectforeground=ICE, activestyle='none', exportselection=False,
                       highlightthickness=0, font=(MONO,-14))
    scroll = ttk.Scrollbar(win, command=names.yview)
    names.configure(yscrollcommand=scroll.set)
    names.place(x=24,y=156,width=574,height=116)
    scroll.place(x=598,y=156,width=18,height=116)
    info = label(22,284,'',WHITE,BOLD)
    graph = tk.Canvas(win,bg=TILE,bd=0,highlightthickness=0)
    graph.place(x=24,y=316,width=592,height=67)
    status = label(22,396,'',AMBER,FONT,13)

    def plot(clip):
        graph.delete('all')
        for i, level in enumerate(peaks(clip, 194)):
            x, height = i*3+6, max(1, round(level*31))
            graph.create_line(x,33-height,x,33+height,width=2,fill=ICE)

    def stop():
        nonlocal timer
        if timer is not None:
            win.after_cancel(timer)
            timer = None
        output.stop()
        graph.delete('time')
        if clips:
            status.configure(text='Each button starts at the beginning. Samples play once, including loops.')

    def play(kind):
        nonlocal timer
        stop()
        clip = clips[kind]
        duration = clip.frames / clip.rate
        plot(clip)
        try:
            output.start(clip)
        except OSError as exc:
            status.configure(text=str(exc)[:85])
            return
        start = time.monotonic()

        def tick():
            nonlocal timer
            elapsed = time.monotonic()-start
            if elapsed >= duration+.3:
                timer = None
                stop()
                return
            x = 6+int(min(1.,elapsed/duration)*580)
            graph.delete('time')
            graph.create_line(x,0,x,67,width=2,fill=AMBER,tags='time')
            status.configure(text=f'{kind}    ·    {clip.rate:,} Hz    ·    {clip.bits} bit    ·    '
                             f'{min(duration,elapsed):.1f} / {duration:.1f} s')
            timer = win.after(45,tick)
        tick()

    def choose(*_):
        stop()
        clips.clear()
        graph.delete('all')
        selected = names.curselection()
        info.configure(text='No files match.' if not rows else 'Choose a file.')
        status.configure(text='')
        if selected:
            key = rows[selected[0]]
            try:
                clips.update(bank.clips(key))
                original = clips['Original']
                flag = 'Mono' if original.channels == 1 else 'Stereo'
                info.configure(text=f'{key[6:]}    ·    {flag}    ·    {original.rate:,} Hz'
                                    f'    ·    {original.frames/original.rate:.2f} s')
                plot(original)
                stop()
                if not bank.master(key):
                    status.configure(text='This recording uses Studio resampling in the enhanced bank.')
            except (OSError, KeyError, ValueError) as exc:
                status.configure(text=str(exc)[:84])
        for kind, b in buttons.items():
            b.configure(state='normal' if kind in clips else 'disabled')

    def search(*_):
        rows[:] = bank.matching(query.get(), group.get())
        names.delete(0, 'end')
        count.configure(text=f'{len(rows):,} / {len(bank.sources):,} files')
        if rows:
            names.insert('end', *('  '+key[6:] for key in rows))
            names.selection_set(0)
            names.activate(0)
            names.yview_moveto(0)
        choose()

    def close(*_):
        stop()
        win.destroy()

    for x, kind in [(24,'Original'),(147,'Studio'),(270,'Local master')]:
        buttons[kind] = button(x,444,114,kind,lambda k=kind: play(k))
    button(396,444,100,'Stop',stop)
    button(506,444,110,'Done',close,True)
    names.bind('<<ListboxSelect>>',choose)
    query.trace_add('write',search)
    combo.bind('<<ComboboxSelected>>',search)
    win.protocol('WM_DELETE_WINDOW',close)
    win.bind('<Escape>',close)
    search()
    find.focus_set()
