"""Hidden passwords supplied by the user, with a click-to-copy list."""
from dataclasses import dataclass
import tkinter as tk
from .widgets import BG, TEXT, BLUE, BORDER

@dataclass(frozen=True)
class PasswordEntry:
    password: str
    monster: str
    recipe: str

PASSWORDS = (
    PasswordEntry("ipsiroll", "ルビードロップ", "（メタルスライム＋フェニクス）"),
    PasswordEntry("detominami", "氷巨人", "（サイクロプス＋ブリザードン）"),
    PasswordEntry("doropanku", "市橋", "（マジシャン＋スリープデビル）"),
    PasswordEntry("bbaspark", "リザリエル", "（リザードウォリア＋メタトロン）"),
    PasswordEntry("sattanko", "ザ・ゴールド", "（壁・ゴルドドラゴン）"),
    PasswordEntry("momotinko", "金グリフォン", "（グリフォン＋光の精＋光の精）"),
    PasswordEntry("bufftamakin", "銀グリフォン", "（グリフォン＋メタスラ＋メタスラ）"),
    PasswordEntry("sitk", "ブーンスライム", "（レッドスライム＋ゾンデット＋ゾンデット）"),
    PasswordEntry("rom_vipvip", "シースライム", "（レッドスライム＋スライム＋スライム）"),
    PasswordEntry("omake_zako", "機械兵", "（ゴブリン＋ゴーレム）"),
    PasswordEntry("kagome886", "Sダンサー", "（ゴーレム＋壁＋スライム）"),
    PasswordEntry("sannitoron", "カオスソード", "（クルセイダー＋地獄兵）"),
)

class PasswordWindow(tk.Toplevel):
    ROW_HEIGHT = 28

    def __init__(self, parent):
        super().__init__(parent)
        self.withdraw()
        self.title("隠しパスワード")
        self.configure(bg=BG)
        self.geometry("620x478")
        self.minsize(620, 330)
        self.resizable(False, False)
        self.transient(parent)
        self.selected = None
        self.hovered = None
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Return>", self.copy_selected)
        self.bind("<space>", self.copy_selected)
        self.bind("<Down>", lambda e: self.move_selection(1))
        self.bind("<Up>", lambda e: self.move_selection(-1))

        heading = tk.Frame(self, bg=BG)
        heading.pack(fill="x", padx=12, pady=(10, 7))
        tk.Label(heading, text="隠しパスワード", bg=BG, fg=TEXT,
                 font=("Yu Gothic UI", 12, "bold")).pack(anchor="w")
        tk.Label(heading, text="行をクリックするとパスワードだけをコピーします。",
                 bg=BG, fg=TEXT, font=("Yu Gothic UI", 9)).pack(anchor="w")

        header = tk.Canvas(self, height=25, bg=BG, highlightthickness=0)
        header.pack(fill="x", padx=12)
        for x, title in ((10, "パスワード"), (145, "モンスター"), (255, "合成方法")):
            header.create_text(x, 12, text=title, anchor="w", fill=TEXT,
                               font=("Yu Gothic UI", 9, "bold"))

        self.feedback = tk.Label(self, text="ゲーム起動後、その都度パスワードを入力してください。",
            bg=BG, fg=TEXT, font=("Yu Gothic UI", 9), anchor="w")
        self.feedback.pack(side="bottom", fill="x", padx=12, pady=(7, 10))
        self.table = tk.Canvas(self, bg="white", bd=0, highlightthickness=1,
            highlightbackground=BORDER, takefocus=True, cursor="hand2")
        self.table.pack(fill="both", expand=True, padx=12)
        self.table.configure(scrollregion=(0, 0, 594, len(PASSWORDS)*self.ROW_HEIGHT))
        self.table.bind("<Configure>", lambda e: self.draw())
        self.table.bind("<Button-1>", self.click_row)
        self.table.bind("<Motion>", self.hover_row)
        self.table.bind("<Leave>", lambda e: self.set_hover(None))
        self.table.bind("<MouseWheel>", self.scroll)
        self.draw()
        parent.update_idletasks()
        x = max(0, min(parent.winfo_rootx(), self.winfo_screenwidth()-620))
        y = max(0, min(parent.winfo_rooty(), self.winfo_screenheight()-478))
        self.geometry(f"620x478+{x}+{y}")
        self.deiconify()
        self.table.focus_set()

    def draw(self):
        self.table.delete("all")
        width = max(594, self.table.winfo_width())
        for i, entry in enumerate(PASSWORDS):
            y = i*self.ROW_HEIGHT
            fill = "#e5efff" if i == self.selected else "#f1f6ff" if i == self.hovered else "white"
            self.table.create_rectangle(0, y, width, y+self.ROW_HEIGHT, fill=fill, outline="")
            self.table.create_line(0, y+self.ROW_HEIGHT, width, y+self.ROW_HEIGHT, fill="#edf0f5")
            for x, value, font in ((10, entry.password, ("Consolas", 10)),
                                   (145, entry.monster, ("Yu Gothic UI", 9)),
                                   (255, entry.recipe, ("Yu Gothic UI", 9))):
                self.table.create_text(x, y+self.ROW_HEIGHT/2, text=value,
                    anchor="w", fill=TEXT, font=font)

    def index_at(self, event):
        index = int(self.table.canvasy(event.y)//self.ROW_HEIGHT)
        return index if 0 <= index < len(PASSWORDS) else None

    def click_row(self, event):
        index = self.index_at(event)
        if index is not None:
            self.selected = index
            self.table.focus_set()
            self.copy_selected()

    def hover_row(self, event):
        self.set_hover(self.index_at(event))

    def set_hover(self, index):
        if self.hovered != index:
            self.hovered = index
            self.draw()

    def copy_selected(self, event=None):
        if self.selected is None:
            return "break"
        entry = PASSWORDS[self.selected]
        try:
            self.clipboard_clear()
            self.clipboard_append(entry.password)
            self.update_idletasks()
            self.feedback.configure(text=f"「{entry.password}」をコピーしました。", fg=BLUE)
        except tk.TclError:
            self.feedback.configure(text="コピーできませんでした。もう一度クリックしてください。", fg="#b42318")
        self.draw()
        return "break"

    def move_selection(self, delta):
        index = (0 if delta > 0 else len(PASSWORDS)-1) if self.selected is None else self.selected+delta
        self.selected = max(0, min(len(PASSWORDS)-1, index))
        top, bottom = self.table.canvasy(0), self.table.canvasy(self.table.winfo_height())
        y = self.selected*self.ROW_HEIGHT
        if y < top:
            self.table.yview_moveto(y/(len(PASSWORDS)*self.ROW_HEIGHT))
        elif y+self.ROW_HEIGHT > bottom:
            self.table.yview_moveto((y+self.ROW_HEIGHT-self.table.winfo_height())/(len(PASSWORDS)*self.ROW_HEIGHT))
        self.draw()
        return "break"

    def scroll(self, event):
        if self.table.winfo_height() < len(PASSWORDS)*self.ROW_HEIGHT:
            self.table.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"
