"""Inline expandable connection panel and a filtered process chooser."""
import tkinter as tk
from tkinter import ttk
from .widgets import BG, TEXT
from .game_memory import game_processes, ReadError

class ProcessPicker(tk.Toplevel):
    def __init__(self, panel):
        super().__init__(panel)
        self.panel=panel
        self.title('闘獣王のプロセスを選択')
        self.geometry('370x260');self.resizable(False,False)
        self.transient(panel.winfo_toplevel());self.configure(bg=BG)
        frame=ttk.Frame(self,padding=12);frame.pack(fill='both',expand=True)
        ttk.Label(frame,text='「闘獣王」を含むプロセスだけを表示します。').pack(anchor='w')
        self.table=ttk.Treeview(frame,columns=('pid','name'),show='headings',height=6,selectmode='browse')
        self.table.heading('pid',text='PID');self.table.heading('name',text='プロセス名')
        self.table.column('pid',width=70,stretch=False);self.table.column('name',width=260)
        self.table.pack(fill='both',expand=True,pady=(8,4))
        self.table.bind('<Double-1>',self.choose);self.table.bind('<Return>',self.choose)
        self.message=ttk.Label(frame,style='Caption.TLabel');self.message.pack(anchor='w')
        buttons=ttk.Frame(frame);buttons.pack(fill='x',pady=(6,0))
        ttk.Button(buttons,text='更新',command=self.reload).pack(side='left')
        ttk.Button(buttons,text='選択して接続',command=self.choose).pack(side='right')
        self.reload()

    def reload(self):
        self.table.delete(*self.table.get_children())
        try:processes=game_processes()
        except (ReadError,OSError) as exc:
            self.message.configure(text=str(exc));return
        processes=[(pid,name) for pid,name in processes if '闘獣王' in name]
        for pid,name in processes:
            self.table.insert('', 'end',iid=str(pid),values=(pid,name))
        self.message.configure(text=f'{len(processes)}件' if processes else 'ゲームを起動して「更新」を押してください。')
        if processes:self.table.selection_set(str(processes[0][0]))

    def choose(self,event=None):
        selected=self.table.selection()
        if not selected:return
        self.panel.pid.set(selected[0]);self.panel.connect();self.destroy()

class ConnectionPanel(ttk.Frame):
    def __init__(self, app, parent):
        super().__init__(parent,padding=(12,10))
        self.app=app;self.picker=None
        ttk.Separator(self,orient='horizontal').pack(fill='x',pady=(0,8))
        row=ttk.Frame(self);row.pack(fill='x')
        ttk.Label(row,text='PID').pack(side='left')
        self.pid=tk.StringVar()
        ttk.Entry(row,textvariable=self.pid,state='readonly',width=9).pack(side='left',padx=(6,8))
        ttk.Button(row,text='プロセスを選択',command=self.open_picker).pack(side='left')
        ttk.Button(row,text='再接続',command=self.connect).pack(side='right')
        row=ttk.Frame(self);row.pack(fill='x',pady=(8,6))
        ttk.Label(row,text='表示するプレイヤー').pack(side='left')
        self.target=tk.StringVar(value='自分' if app.target_rank is None else f'プレイヤー{app.target_rank}')
        selector=ttk.Combobox(row,textvariable=self.target,state='readonly',width=13,
                             values=('自分',*(f'プレイヤー{i}' for i in range(1,5))))
        selector.pack(side='right');selector.bind('<<ComboboxSelected>>',self.change_target)
        self.message=ttk.Label(self,text=app.connection_message,wraplength=376,
                               foreground=TEXT,style='Caption.TLabel')
        self.message.pack(fill='x',pady=(4,6))
        row=ttk.Frame(self);row.pack(side='bottom',fill='x',pady=(4,0))
        ttk.Label(row,text='読み取り専用 · 通常の4人プレイ',style='Caption.TLabel').pack(side='left')
        ttk.Button(row,text='手動に戻す',command=app.disconnect_game).pack(side='right')

    def open_picker(self):
        if self.picker is not None and self.picker.winfo_exists():self.picker.lift()
        else:self.picker=ProcessPicker(self)

    def change_target(self,event=None):
        self.app.target_rank=None if self.target.get()=='自分' else int(self.target.get()[-1])
        self.app.refresh_live()

    def connect(self):
        value=self.pid.get()
        if not value:
            self.open_picker();return
        self.app.connect_game(int(value))

    def set_message(self,message):
        self.message.configure(text=message)
