"""Tkinter UI. All rotation decisions belong to core.FavoriteEngine."""
from __future__ import annotations
import tkinter as tk
from tkinter import ttk, messagebox
from .core import FavoriteEngine, RACES, MIN_STAGE, MAX_STAGE, DataError
from .widgets import ModernButton, ModernSelect, CardSlot, ToggleSwitch, BG, TEXT
from .passwords import PasswordWindow
from .connection import GameConnection
from .connection_ui import ConnectionPanel
import queue
import sys
from . import __version__
from .updater import cleanup_after_update
from .update_ui import UpdateController
from .alerts import FavoriteAlert, play_alert_sound

class FavoriteWindow:
    BASE_HEIGHT = 380
    def __init__(self, root: tk.Tk, engine: FavoriteEngine):
        self.root, self.engine = root, engine
        root.title(f"闘獣王5d's FAVツール{__version__}")
        try:
            self.window_icon = tk.PhotoImage(master=root, file=str(engine.data_dir / "app.png"))
            root.iconphoto(True, self.window_icon)
            root.iconbitmap(default=str(engine.data_dir / "app.ico"))
        except (tk.TclError, OSError):
            pass
        root.geometry(f"404x{self.BASE_HEIGHT}")
        root.minsize(404, self.BASE_HEIGHT)
        root.resizable(False, False)
        self.password_window = None
        self.connection_window = None
        self.connection_expanded = False
        self.connection = GameConnection()
        self.auto_enabled = False
        self.live_state = None
        self.target_rank = None
        self.connection_message = "未接続です"
        self.poll_id = None
        self.closed = False
        root.bind("<Destroy>", self._destroyed, add="+")
        root.configure(bg=BG)
        style = ttk.Style(root)
        style.theme_use("clam")
        style.configure(".", font=("Yu Gothic UI", 10))
        style.configure("TFrame", background=BG)
        style.configure("TLabel", background=BG, foreground=TEXT)
        style.configure("Muted.TLabel", foreground="#334155", font=("Yu Gothic UI", 10))
        style.configure("Caption.TLabel", foreground="#334155", font=("Yu Gothic UI", 9))
        self.left = tk.StringVar(value=next(iter(RACES)))
        self.right = tk.StringVar(value=next(iter(RACES)))
        self.stage = tk.StringVar(value="1")
        self.current_stage = 1
        self.images = {}
        self.small_images = {}
        self.image_warnings = set()
        self.alert_monster = tk.StringVar()
        self.alert_enabled = False
        self.alert = FavoriteAlert(engine)
        self.play_sound = self.play_notification_sound

        main = ttk.Frame(root, padding=(2, 6), width=404, height=self.BASE_HEIGHT)
        main.pack(fill="x")
        main.pack_propagate(False)
        controls = ttk.Frame(main, height=84)
        controls.pack(fill="x")
        self.race_selects = []
        for y, (label, variable) in zip((4, 46), (("左F", self.left), ("右F", self.right))):
            ttk.Label(controls, text=label, style="Muted.TLabel").place(x=4, y=y+5)
            selector = ModernSelect(controls, variable, tuple(RACES), self.refresh,
                                    width=116, height=30, show_all=True)
            selector.place(x=34, y=y, width=116, height=30)
            self.race_selects.append(selector)
        self.stage_label = ttk.Label(controls, text="ステージ", style="Caption.TLabel", anchor="center")
        caption_height = max(20, self.stage_label.winfo_reqheight())
        self.stage_label.place(x=156, y=0, width=58, height=caption_height)
        stage_y = caption_height + 2
        arrow_y = stage_y + 32
        controls.configure(height=max(84, arrow_y+28))
        self.stage_combo = ModernSelect(controls, self.stage, range(MIN_STAGE, MAX_STAGE+1), self.refresh,
                                        width=58, height=30)
        self.stage_combo.place(x=156, y=stage_y, width=58, height=30)
        self.prev = ModernButton(controls, text="←", command=lambda: self.move(-1), width=27)
        self.prev.place(x=156, y=arrow_y, width=27, height=28)
        self.next = ModernButton(controls, text="→", command=lambda: self.move(1), width=27)
        self.next.place(x=187, y=arrow_y, width=27, height=28)
        ttk.Label(controls,text="アラート",style="Caption.TLabel").place(x=224,y=0,height=20)
        self.alert_selector = ModernSelect(controls,self.alert_monster,(),self.alert_selection_changed,
                                           width=170,height=30)
        self.alert_selector.place(x=224,y=stage_y,width=170,height=30)
        self.alert_button = ToggleSwitch(controls,command=self.toggle_alert)
        self.alert_button.place(x=224,y=arrow_y,width=80,height=28)
        self.alert_test_button = ModernButton(controls,text="テスト再生",
            command=lambda: self.play_sound(),width=84,height=28,font=("Yu Gothic UI",10))
        self.alert_test_button.place(x=310,y=arrow_y,width=84,height=28)

        footer = ttk.Frame(main, height=30)
        footer.pack(side="bottom", fill="x", pady=(6, 0))
        self.password_button = ModernButton(footer, text="隠しパスワード",
            command=self.open_passwords, width=156, height=28, font=("Yu Gothic UI", 10))
        self.password_button.pack(side="right", padx=4)
        self.connect_button = ModernButton(footer, text="自動取得 ▼",
            command=self.open_connection, width=94, height=28, font=("Yu Gothic UI", 10))
        self.connect_button.pack(side="left", padx=4)
        self.connection_status = ttk.Label(footer, text="手動", style="Caption.TLabel")
        self.connection_status.pack(side="left", padx=2)

        cards = ttk.Frame(main)
        cards.pack(fill="both", expand=True)
        self.slots = []
        self.slot_labels = []
        for index in range(4):
            card = ttk.Frame(cards)
            card.grid(row=0, column=index, sticky="nsew")
            cards.columnconfigure(index, weight=1, uniform="cards")
            label = ttk.Label(card, text=f"{index + 1}巡目", anchor="center",
                              style="Caption.TLabel")
            label.pack(fill="x")
            self.slot_labels.append(label)
            picture = CardSlot(card)
            picture.pack(pady=(2, 0))
            self.slots.append(picture)
        cards.rowconfigure(0, weight=1)
        self.future_panel = ttk.Frame(main,height=120)
        self.future_panel.pack(fill="x")
        self.future_panel.pack_propagate(False)
        ttk.Label(self.future_panel,text="次の8ステージ（通常ローテーション）",
                  style="Caption.TLabel").place(x=4,y=0,height=18)
        self.future_labels, self.future_slots = [], []
        for index in range(8):
            group = ttk.Frame(self.future_panel,width=100,height=50)
            group.place(x=(index%4)*100,y=18+(index//4)*50,width=100,height=50)
            heading=ttk.Label(group,anchor="center",style="Caption.TLabel")
            heading.place(x=0,y=0,width=100,height=18)
            self.future_labels.append(heading)
            slots=[]
            for card_index in range(3):
                slot=tk.Canvas(group,width=32,height=32,bg=BG,bd=0,highlightthickness=0)
                slot.place(x=2+card_index*32,y=18,width=32,height=32)
                slots.append(slot)
            self.future_slots.append(slots)
        self.status = ttk.Label(main, style="Caption.TLabel")
        # Preserve the original threefold, nearest-neighbour pixel scaling.
        for name, filename in engine.images.items():
            try:
                self.images[name] = tk.PhotoImage(master=root,
                    file=str(engine.data_dir / "images" / filename)).zoom(3, 3)
                self.small_images[name] = self.images[name].subsample(3,3)
            except (tk.TclError, OSError):
                self.image_warnings.add(name)
        try:
            self.none = tk.PhotoImage(master=root,
                file=str(engine.data_dir / "images" / "none.png")).zoom(3, 3)
        except (tk.TclError, OSError):
            self.none = tk.PhotoImage(master=root, width=96, height=96)
        self.small_none = self.none.subsample(3,3)
        self.refresh()
        self.poll_id = root.after(100, self.poll_connection)

    def _destroyed(self, event):
        if event.widget is self.root:
            self.closed = True
            self.connection.disconnect()
            if self.poll_id is not None:
                self.root.after_cancel(self.poll_id)
                self.poll_id = None

    def open_connection(self):
        if self.connection_window is None:
            self.connection_window = ConnectionPanel(self, self.root)
        self.connection_expanded = not self.connection_expanded
        if self.connection_expanded:
            self.root.geometry(f"404x{self.BASE_HEIGHT+220}")
            self.connection_window.pack(fill="both", expand=True)
            self.connect_button.text = "自動取得 ▲"
        else:
            self.connection_window.pack_forget()
            self.root.geometry(f"404x{self.BASE_HEIGHT}")
            self.connect_button.text = "自動取得 ▼"
        self.connect_button.draw()

    def set_connection_message(self, message, short):
        self.connection_message = message
        self.connection_status.configure(text=short)
        if self.connection_window is not None and self.connection_window.winfo_exists():
            self.connection_window.set_message(message)

    def set_automatic_controls(self, enabled):
        for selector in (*self.race_selects, self.stage_combo):
            selector.close()
            selector.state(["disabled"] if enabled else ["!disabled"])
        if enabled:
            self.prev.state(["disabled"])
            self.next.state(["disabled"])

    def connect_game(self, pid=None):
        self.auto_enabled = True
        self.live_state = None
        self.set_automatic_controls(True)
        self.render_monsters((), automatic=True)
        self.clear_upcoming()
        self.set_connection_message("ゲームを確認しています…", "接続確認中")
        self.connection.connect(pid)

    def disconnect_game(self):
        self.connection.disconnect()
        self.auto_enabled = False
        self.live_state = None
        self.set_automatic_controls(False)
        self.stage.set(str(max(MIN_STAGE, min(MAX_STAGE, self.current_stage))))
        self.set_connection_message("手動入力に戻しました", "手動")
        self.refresh()

    def poll_connection(self):
        self.poll_id = None
        if self.closed:
            return
        while True:
            try:
                generation, kind, value = self.connection.events.get_nowait()
            except queue.Empty:
                break
            if generation != self.connection.generation or not self.auto_enabled:
                continue
            if kind == "snapshot":
                self.live_state = value
                self.refresh_live()
            else:
                self.live_state = None
                self.render_monsters((), automatic=True)
                self.clear_upcoming()
                self.set_connection_message(value, "接続エラー" if kind == "error" else "取得待ち")
        self.poll_id = self.root.after(100, self.poll_connection)

    def refresh_live(self):
        state = self.live_state
        if not self.auto_enabled or state is None:
            return
        self.current_stage = state.stage
        self.stage.set(str(state.stage))
        player_id = state.player_id(self.target_rank)
        if player_id is None:
            self.render_monsters((), automatic=True)
            self.clear_upcoming()
            self.set_connection_message("観戦中またはゲーム開始前です。表示するプレイヤーを選択してください。", "プレイヤー待ち")
            return
        try:
            left, right = state.race_names(player_id)
            self.left.set(left)
            self.right.set(right)
            result, current_lap = self.engine.predict_live_stage(state, player_id)
            preview = self.engine.next_live_stage_preview(state, player_id)
        except (ValueError, RuntimeError) as exc:
            self.render_monsters((), automatic=True)
            self.clear_upcoming()
            self.set_connection_message(str(exc), "取得待ち")
            return
        self.update_alert_choices(state.table)
        self.render_monsters(result.monsters, automatic=True, current_lap=current_lap, preview=preview)
        self.refresh_upcoming()
        self.check_alert()
        rank = state.ranks[player_id]
        order = "".join(map(str, state.order))
        self.set_connection_message(
            f"PID {state.pid} · プレイヤー{rank} · {state.player_count}人\n"
            f"STAGE {state.stage} · 順番配列 {order} · カウンター {state.counter}\n"
            f"全員の残り取得回数：{state.remaining}回 · "
            + (f"現在{current_lap+1}巡目" if current_lap is not None else "取得終了"),
            f"自動 P{rank} · {state.player_count}人")

    def render_monsters(self, monsters, automatic=False, current_lap=None, preview=None):
        for index, picture in enumerate(self.slots):
            is_preview = index == 3 and preview is not None
            name = preview if is_preview else monsters[index] if index < len(monsters) else None
            picture.configure(image=self.images.get(name, self.none))
            picture.set_current(automatic and not is_preview and index == current_lap and index < len(monsters))
            self.slot_labels[index].configure(
                text="次1巡目(仮)" if is_preview else f"{index + 1}巡目"
                if index < len(monsters) else "")

    def update_alert_choices(self, table=None):
        values=self.engine.available_monsters(self.left.get(),self.right.get(),table)
        if values == self.alert_selector.values:return
        self.alert_selector.close()
        self.alert_selector.values=values
        self.alert_selector.visible_rows=min(8,len(values))
        if self.alert_monster.get() not in values:
            self.alert_monster.set(values[0] if values else "")
            self.alert_enabled=False
            self.alert_button.set_value(False)

    def refresh_upcoming(self):
        predictions=self.engine.upcoming_stages(self.current_stage,self.left.get(),self.right.get())
        self.clear_upcoming()
        for heading,slots,prediction in zip(self.future_labels,self.future_slots,predictions):
            heading.configure(text=f"STAGE {prediction.stage}")
            for slot,name in zip(slots,prediction.monsters):
                slot.create_image(16,16,image=self.small_images.get(name,self.small_none))
                slot.create_rectangle(0.5,0.5,31.5,31.5,outline=TEXT,width=1)

    def clear_upcoming(self):
        for heading,slots in zip(self.future_labels,self.future_slots):
            heading.configure(text="")
            for slot in slots:slot.delete('all')

    def alert_selection_changed(self):
        self.check_alert()

    def toggle_alert(self):
        self.alert_enabled=not self.alert_enabled
        self.alert_button.set_value(self.alert_enabled)
        self.check_alert()

    def check_alert(self):
        if not self.auto_enabled or self.live_state is None:return
        if self.alert.should_notify(self.live_state,self.live_state.player_id(self.target_rank),
                                   self.alert_monster.get(),self.alert_enabled,self.connection.generation):
            self.play_sound()

    def play_notification_sound(self):
        try:
            play_alert_sound()
        except RuntimeError as exc:
            messagebox.showerror('通知音を再生できません',str(exc),parent=self.root)

    def open_passwords(self):
        if self.password_window is not None and self.password_window.winfo_exists():
            self.password_window.lift()
            self.password_window.table.focus_set()
        else:
            self.password_window = PasswordWindow(self.root)

    def move(self, delta: int):
        if self.auto_enabled:
            return
        self.stage.set(str(max(MIN_STAGE, min(MAX_STAGE, self.current_stage + delta))))
        self.refresh()

    def refresh(self, event=None):
        if self.auto_enabled:
            self.refresh_live()
            return
        self.current_stage = int(self.stage.get())
        result = self.engine.predict(self.current_stage, self.left.get(), self.right.get())
        preview = self.engine.next_stage_preview(self.current_stage, self.left.get(), self.right.get())
        self.update_alert_choices()
        self.render_monsters(result.monsters, preview=preview)
        self.refresh_upcoming()
        self.prev.state(["disabled"] if self.current_stage == MIN_STAGE else ["!disabled"])
        self.next.state(["disabled"] if self.current_stage == MAX_STAGE else ["!disabled"])
        if self.image_warnings:
            self.status.configure(text="一部の画像を読み込めません")
            self.status.pack(anchor="w")
        else:
            self.status.pack_forget()

def main(self_test=False):
    root = tk.Tk()
    root.withdraw()
    try:
        window = FavoriteWindow(root, FavoriteEngine())
    except (DataError, ValueError, OSError) as exc:
        messagebox.showerror("起動できません", str(exc), parent=root)
        root.destroy()
        return 1
    if self_test:
        try:
            assert len(window.images) == len(window.engine.images)
            assert not window.image_warnings
            for stage in (1, 2, 10, 11, 20, 21, 23, 29, 30):
                window.stage.set(str(stage))
                for race in RACES:
                    window.left.set(race)
                    window.right.set("精霊")
                    window.refresh()
                    root.update_idletasks()
            return 0
        finally:
            root.destroy()
    root.deiconify()
    cleanup_after_update(sys.argv)
    window.updater = UpdateController(root)
    window.updater.start()
    root.mainloop()
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
