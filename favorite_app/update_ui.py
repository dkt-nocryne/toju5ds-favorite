"""Startup update prompt and download progress; network work stays off the Tk thread."""
from __future__ import annotations
import queue
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from . import __version__
from . import updater

class UpdateController:
    def __init__(self, root: tk.Tk, fetch=updater.fetch_latest, download=updater.download,
                 exe=updater.running_exe, launch=updater.launch_replacement,
                 ask=messagebox.askyesno, show_error=messagebox.showerror,
                 show_info=messagebox.showinfo):
        self.root = root
        self.fetch, self.download, self.exe, self.launch = fetch, download, exe, launch
        self.ask, self.show_error, self.show_info = ask, show_error, show_info
        self.events: queue.Queue = queue.Queue()
        self.progress_window = None
        self.progress_bar = None
        self.progress_label = None
        self.poll_id = None

    def start(self):
        """Check once in the background. Offline or API failures stay silent."""
        if self.exe() is None:
            return
        self._thread(self._check)
        self._schedule()

    def _thread(self, target, *args):
        threading.Thread(target=target, args=args, daemon=True, name="Favorite update").start()

    def _check(self):
        try:
            self.events.put(("release", self.fetch()))
        except updater.UpdateError:
            self.events.put(("release", None))

    def _download(self, release, folder):
        try:
            path = self.download(release, folder,
                                 lambda done, total: self.events.put(("progress", (done, total))))
            self.events.put(("downloaded", path))
        except updater.UpdateError as exc:
            self.events.put(("failed", str(exc)))

    def _schedule(self):
        if self.root.winfo_exists():
            self.poll_id = self.root.after(100, self.poll)

    def poll(self):
        self.poll_id = None
        try:
            while True:
                kind, value = self.events.get_nowait()
                if not self._handle(kind, value):
                    return
        except queue.Empty:
            pass
        self._schedule()

    def _handle(self, kind, value) -> bool:
        """Return False once no further events are expected."""
        if kind == "release":
            return self._offer(value)
        if kind == "progress":
            done, total = value
            if self.progress_bar is not None:
                self.progress_bar.configure(value=done * 100 / total)
                self.progress_label.configure(text=f"ダウンロード中… {done * 100 // total}%")
            return True
        self._close_progress()
        if kind == "failed":
            self.show_error("アップデートできません", value, parent=self.root)
            return False
        self.show_info("アップデート",
                       "ダウンロードが完了しました。新しいバージョンで再起動します。", parent=self.root)
        try:
            self.launch(value, self.exe())
        except OSError:
            self.show_error("アップデートできません",
                            f"新しいバージョンを起動できません。\n{value} を直接起動してください。",
                            parent=self.root)
            return False
        self.root.destroy()
        return False

    def _offer(self, release) -> bool:
        if release is None:
            return False
        notes = release.notes if len(release.notes) <= 600 else release.notes[:600] + "…"
        message = (f"新しいバージョン {release.version} があります（現在 {__version__}）。\n\n"
                   + (f"{notes}\n\n" if notes else "")
                   + "今すぐアップデートしますか？\n更新後、自動で再起動します。")
        if not self.ask("アップデートの確認", message, parent=self.root):
            return False
        self._open_progress(release.version)
        self._thread(self._download, release, self.exe().parent)
        return True

    def _open_progress(self, version):
        window = tk.Toplevel(self.root)
        window.title("アップデート")
        window.resizable(False, False)
        window.transient(self.root)
        window.protocol("WM_DELETE_WINDOW", lambda: None)  # keep until download ends
        frame = ttk.Frame(window, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"バージョン {version} を取得しています").pack(anchor="w")
        self.progress_bar = ttk.Progressbar(frame, length=280, maximum=100)
        self.progress_bar.pack(pady=(8, 4))
        self.progress_label = ttk.Label(frame, text="ダウンロード中… 0%")
        self.progress_label.pack(anchor="w")
        self.progress_window = window

    def _close_progress(self):
        if self.progress_window is not None and self.progress_window.winfo_exists():
            self.progress_window.destroy()
        self.progress_window = self.progress_bar = self.progress_label = None
