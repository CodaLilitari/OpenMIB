"""The release checker has no timer outside an open launcher."""
from queue import Queue
import os
import subprocess
import time
import tkinter as tk
from tkinter import messagebox
from threading import Thread
from urllib.error import URLError

from brand import INK, PANEL, TILE, WHITE, MUTED, ICE, FONT, MONO, BOLD
from first_run import TITLES, current
import updates


class UpdatePanel:
    def __init__(self, app):
        self.app = app
        self.home = app.home
        self.dialog = None
        self.pending = None
        self.notify = False
        self.offer = None
        self.results = Queue()
        self.last_message = 'Check for an official Windows release on GitHub.'

    def auto(self):
        if not self.app.setup and not self.pending and not self.dialog and updates.due(self.home, time.time()):
            self.start('check')

    def show(self):
        if self.dialog:
            self.dialog.lift()
            return
        if self.app.busy:
            return
        win = self.dialog = tk.Toplevel(self.app.root)
        win.configure(bg=PANEL)
        win.title('OpenMIB updates')
        win.geometry('582x462')
        win.resizable(False, False)
        win.transient(self.app.root)
        win.protocol('WM_DELETE_WINDOW', self.close)
        win.bind('<Escape>', lambda _: self.close())
        win.grab_set()

        def label(text, y, color=MUTED, size=14, font=FONT, **opts):
            w = tk.Label(win, text=text, fg=color, bg=PANEL, font=(font,-size), anchor='w',
                         justify='left', wraplength=530, **opts)
            w.place(x=24, y=y)
            return w

        def button(text, x, y, width, fn, primary=False):
            b = self.app.style_button(tk.Button(win, text=text, command=fn), primary)
            b.place(x=x, y=y, width=width, height=37)
            return b

        label('03   /   LAUNCHER UPDATES', 18, ICE, 13, MONO)
        label('OpenMIB   ·   ' + updates.CURRENT, 42, WHITE, 22, BOLD)
        self.enabled = tk.BooleanVar(value=updates.settings(self.home)[0])
        tk.Checkbutton(win, text='Check automatically on launch, at most once a day', variable=self.enabled,
                       bg=PANEL, selectcolor=INK, activebackground=PANEL, activeforeground=ICE,
                       font=(BOLD,-14), fg=WHITE, command=self.toggle, anchor='w',
                       highlightthickness=0).place(x=22,y=88,width=530,height=29)
        label('Only release information is requested. You choose each download. '
              'Your game, packs and saves stay on this computer.', 124)
        self.status = label('', 179, ICE, 14, BOLD)
        self.check_button = button('Check now',24,238,126,lambda: self.start('check'))
        self.details_button = button('Details',161,238,115,self.details)
        self.install_button = button('Install and open',360,238,198,lambda: self.start('install'),True)
        tk.Frame(win,bg=TILE).place(x=24,y=297,height=2,width=534)
        if self.app.setup:
            label('Set up a disc to build a player. After an update you can rebuild it from '
                  'your installed files.', 319)
        else:
            ed = self.app.ed
            version = current(self.home, ed)[1].get('launcher', 'earlier build')
            label(TITLES[ed] + ' player   ·   ' + version, 314, WHITE, 15, BOLD)
            label('After updating, open the new launcher and rebuild to apply player changes. '
                  'Your previous installation and saves are kept.', 341)
            button('Rebuild player',24,402,152,self.rebuild)
        if (self.home / 'updates').is_dir():
            button('Versions folder',188,402,150,lambda: os.startfile(self.home/'updates'))
        self.back = button('Back',430,402,128,self.close)
        self.refresh()

    def toggle(self):
        try:
            updates.save_settings(self.home, self.enabled.get())
        except OSError:
            self.enabled.set(updates.settings(self.home)[0])
            messagebox.showerror('Updates', 'Could not save the update preference.', parent=self.dialog)

    def close(self):
        if self.pending == 'install':
            return
        self.notify = False
        self.dialog.destroy()
        self.dialog = None

    def rebuild(self):
        if self.pending == 'install':
            return
        if messagebox.askyesno('Rebuild the selected player?',
                'Use the installed originals with this launcher? Allow 4 GiB. '
                'This tests a new player before switching. Your saves and verified imports stay local.',
                parent=self.dialog):
            self.close()
            self.app.start('rebuild')

    def details(self):
        item = self.offer
        if item:
            messagebox.showinfo('Release details',
                f'{updates.SITE}/tag/{item.tag}\n\n{updates.ASSET} · {item.size:,} bytes\n'
                f'GitHub SHA-256\n{item.digest}\n\nNew installation\n'
                f'{self.home / "updates" / item.tag}\n\n'
                'Unsigned launcher. Verification relies on GitHub and the project account. '
                'Keep the old launcher for rollback. Use the new copy for future starts.',
                parent=self.dialog)

    def refresh(self):
        if self.dialog:
            self.status.configure(text=self.last_message)
            self.check_button.configure(state='disabled' if self.pending else 'normal')
            for control in (self.details_button, self.install_button):
                control.configure(state='normal' if self.offer and not self.pending else 'disabled')
            self.install_button.configure(bg=ICE if self.offer and not self.pending else TILE)
            self.back.configure(state='disabled' if self.pending == 'install' else 'normal')

    def start(self, task):
        if self.pending or (task == 'install' and (not self.offer or not self.dialog)):
            return
        self.pending = task
        self.notify = task == 'check' and not self.dialog
        self.last_message = ('Rechecking the release and verifying the download…'
                             if task == 'install' else 'Checking GitHub releases…')
        self.refresh()
        Thread(target=self.worker, args=(task, self.offer), daemon=task=='check').start()
        self.app.root.after(120, self.poll)

    def worker(self, task, offer):
        try:
            result = updates.latest() if task == 'check' else updates.install(self.home, offer)
            self.results.put((result, None))
        except (URLError, TimeoutError):
            self.results.put((None, 'GitHub is unavailable. You can keep playing offline.'))
        except Exception as exc:
            self.results.put((None, 'Update stopped. ' + str(exc)[:114]))

    def poll(self):
        if self.results.empty():
            self.app.root.after(120, self.poll)
            return
        result, error = self.results.get()
        task, self.pending = self.pending, None
        self.offer = None
        if error:
            self.last_message = error
        elif task == 'check':
            try:
                updates.save_settings(self.home, now=time.time())
            except OSError:
                pass
            self.offer = result
            self.last_message = (f'{result.tag} is available. Install a separate copy '
                                 f'({result.size/1024:,.0f} KiB) and keep this one for rollback.'
                                 if result else 'No newer compatible Windows release is available.')
            if (result and self.notify and not self.dialog and not self.app.busy
                    and not self.app.setup and not self.app.root.grab_current()):
                self.show()
        else:
            self.last_message = 'Update verified. Use the new copy for future starts.'
            try:
                subprocess.Popen([result], cwd=result.parent, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError:
                self.last_message = 'Saved the new version. Open it from the versions folder.'
            if self.dialog:
                self.close()
                self.show()
        self.refresh()
