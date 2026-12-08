"""Flat, keyboard-accessible Tk controls; no external runtime dependencies."""
import tkinter as tk

BG = "#f3f5f8"
TEXT = "#172033"
MUTED = "#38465b"
BORDER = "#dce2eb"
BLUE = "#3675dc"

class CardSlot(tk.Canvas):
    """Image with an inset 10px lap marker; marker never changes layout size."""
    def __init__(self, master):
        super().__init__(master,width=96,height=96,bg=BG,highlightthickness=0,bd=0)
        self.image = None
        self.current = False
        self.bind('<Configure>', lambda e: self.redraw())

    def configure(self, cnf=None, **kwargs):
        if 'image' in kwargs:
            self.image = kwargs.pop('image')
            self.redraw()
        if cnf is not None or kwargs:
            return super().configure(cnf, **kwargs)

    config = configure

    def cget(self, key):
        if key == 'image':return (str(self.image),)
        return super().cget(key)

    def set_current(self, current):
        self.current = bool(current)
        self.redraw()

    def redraw(self):
        self.delete('all')
        w,h=self.winfo_width(),self.winfo_height()
        if w<=1:w,h=96,96
        if self.image is not None:self.create_image(w/2,h/2,image=self.image)
        if self.current:
            self.create_rectangle(5,5,w-5,h-5,outline='#ff0000',width=10,tags='current_lap')

class ModernButton(tk.Canvas):
    def __init__(self, master, text="", command=None, width=64, height=28, font=None):
        super().__init__(master, width=width, height=height, bg=BG,
                         highlightthickness=0, bd=0, takefocus=True, cursor="hand2")
        self.text, self.command = text, command
        self.font = font or ("Yu Gothic UI", 11)
        self.disabled = self.hover = self.pressed = self.focused = False
        self.bind("<Configure>", lambda e: self.draw())
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<FocusIn>", lambda e: self._focus(True))
        self.bind("<FocusOut>", lambda e: self._focus(False))
        self.bind("<space>", self._keyboard)
        self.bind("<Return>", self._keyboard)

    def _hover(self, value):
        self.hover = value
        if not value:
            self.pressed = False
        self.draw()

    def _focus(self, value):
        self.focused = value
        self.draw()

    def _press(self, event):
        if not self.disabled:
            self.focus_set()
            self.pressed = True
            self.draw()

    def _release(self, event):
        activate = self.pressed and 0 <= event.x < self.winfo_width() and 0 <= event.y < self.winfo_height()
        self.pressed = False
        self.draw()
        if activate:
            self.invoke()

    def _keyboard(self, event=None):
        self.invoke()
        return "break"

    def state(self, states=None):
        if states is not None:
            if "disabled" in states:
                self.disabled = True
            if "!disabled" in states:
                self.disabled = False
            self.configure(cursor="arrow" if self.disabled else "hand2",
                           takefocus=not self.disabled)
            self.draw()
        return ("disabled",) if self.disabled else ()

    def invoke(self):
        if not self.disabled and self.command:
            return self.command()

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1:
            w, h = int(self.cget("width")), int(self.cget("height"))
        fill = "#e0e9f7" if self.pressed else "#f8fbff" if self.hover else "#ffffff"
        edge = BLUE if self.focused else "#adc5e9" if self.hover else BORDER
        if self.disabled:
            fill, edge = "#edf0f5", "#e5e9f0"
        r, x, y = 6, 1, 1
        self.create_polygon(x+r,y,w-r,y,w-1,y,w-1,y+r,w-1,h-r,w-1,h-1,
                            w-r,h-1,x+r,h-1,x,h-1,x,h-r,x,y+r,x,y,
                            smooth=True, splinesteps=24, fill=fill, outline=edge, width=1)
        self.draw_content(w, h)

    def draw_content(self, w, h):
        self.create_text(w/2, h/2, text=self.text,
                         fill="#8490a3" if self.disabled else TEXT, font=self.font)

class ToggleSwitch(ModernButton):
    """Keyboard-accessible switch: white thumb left/OFF or right/green ON."""
    def __init__(self, master, command=None, value=False, width=80, height=28):
        self.value = bool(value)
        super().__init__(master,command=command,width=width,height=height,
                         font=("Yu Gothic UI",9,"bold"))

    def set_value(self, value):
        self.value = bool(value)
        self.draw()

    def draw(self):
        self.delete('all')
        h = self.winfo_height()
        if h <= 1:h = int(self.cget('height'))
        cy = h/2
        color = '#16a34a' if self.value else '#64748b'
        if self.disabled:color = '#94a3b8'
        elif self.pressed:color = '#15803d' if self.value else '#475569'
        self.create_oval(2,cy-11,24,cy+11,fill=color,outline=color,tags='track')
        self.create_rectangle(13,cy-11,35,cy+11,fill=color,outline=color,tags='track')
        self.create_oval(24,cy-11,46,cy+11,fill=color,outline=color,tags='track')
        cx = 35 if self.value else 13
        self.create_oval(cx-8,cy-8,cx+8,cy+8,fill='white',outline='white',tags='thumb')
        self.create_text(52,cy,text='ON' if self.value else 'OFF',anchor='w',
                         font=self.font,fill='#15803d' if self.value else TEXT,tags='state_label')
        if self.focused:
            self.create_rectangle(0,1,79,h-1,outline=BLUE,dash=(2,2),tags='focus_ring')

class ModernSelect(ModernButton):
    def __init__(self, master, variable, values, on_change, width=190, height=30, large=False, show_all=False):
        self.variable, self.values = variable, tuple(map(str, values))
        self.on_change, self.large = on_change, large
        self.popup = None
        self.visible_rows = len(self.values) if show_all else min(8, len(self.values))
        self._dismiss_on_release = False
        self._outside_binding = None
        super().__init__(master, command=self.toggle, width=width, height=height,
                         font=("Yu Gothic UI", 16, "bold") if large else ("Yu Gothic UI", 10))
        self.trace = variable.trace_add("write", lambda *args: self.draw())
        self.bind("<Down>", lambda e: self.step(1))
        self.bind("<Up>", lambda e: self.step(-1))
        self.bind("<Alt-Down>", lambda e: self._keyboard())
        self.bind("<Escape>", lambda e: self.close())
        self.bind("<Destroy>", self._destroyed)

    def _press(self, event):
        # Capture the open state before focusing the field can dismiss the popup.
        self._dismiss_on_release = self.popup is not None
        super()._press(event)

    def _release(self, event):
        if self._dismiss_on_release:
            self._dismiss_on_release = False
            self.pressed = False
            self.draw()
            self.close(restore_focus=True)
            return
        super()._release(event)

    def _destroyed(self, event):
        if event.widget is self:
            self.close()
            self.variable.trace_remove("write", self.trace)

    def draw_content(self, w, h):
        self.create_text((w-15)/2 if self.large else 12, h/2, text=self.variable.get(),
                         anchor="center" if self.large else "w", fill=TEXT, font=self.font)
        self.create_line(w-19,h/2-2,w-15,h/2+2,w-11,h/2-2,
                         fill=MUTED, width=1.5, capstyle="round", joinstyle="round")

    def step(self, delta):
        if not self.disabled:
            index = self.values.index(self.variable.get())
            self.variable.set(self.values[max(0, min(len(self.values)-1, index+delta))])
            self.on_change()
        return "break"

    def toggle(self):
        if self.popup:
            self.close()
            return
        top = tk.Toplevel(self)
        self.popup = top
        top.withdraw()
        top.overrideredirect(True)
        top.transient(self.winfo_toplevel())
        top.configure(bg=BORDER)
        frame = tk.Frame(top, bg="white")
        frame.pack(fill="both", expand=True, padx=1, pady=1)
        self.listbox = tk.Listbox(frame, font=("Yu Gothic UI", 11),
            height=self.visible_rows, bg="white", fg=TEXT,
            selectbackground="#e5efff", selectforeground="#18427d",
            activestyle="none", relief="flat", bd=0, highlightthickness=0,
            exportselection=False, selectmode="browse")
        self.listbox.pack(side="left", fill="both", expand=True, padx=(6, 0), pady=5)
        scroll = tk.Canvas(frame, width=9, bg="white", highlightthickness=0)
        if self.visible_rows < len(self.values):
            scroll.pack(side="right", fill="y", padx=(0, 2), pady=5)
        def thumb(first, last):
            scroll.delete("all")
            height = max(1, scroll.winfo_height())
            scroll.create_line(4, max(4,float(first)*height), 4,
                min(height-4,max(float(last)*height,float(first)*height+12)),
                fill="#c8d2e2", width=4, capstyle="round")
        self.listbox.configure(yscrollcommand=thumb)
        scroll.bind("<Configure>", lambda e: thumb(*self.listbox.yview()))
        def scroll_to(event):
            self.listbox.yview_moveto(max(0, min(1,event.y/max(1,scroll.winfo_height()))))
        scroll.bind("<Button-1>", scroll_to)
        scroll.bind("<B1-Motion>", scroll_to)
        for value in self.values:
            self.listbox.insert("end", value)
        index = self.values.index(self.variable.get())
        self.listbox.selection_set(index)
        self.listbox.activate(index)
        self.listbox.see(index)
        self.listbox.bind("<ButtonRelease-1>", self.choose)
        self.listbox.bind("<Return>", self.choose)
        self.listbox.bind("<Escape>", lambda e: self.close(restore_focus=True))
        self.listbox.bind("<Tab>", self._tab)
        top.bind("<FocusOut>", lambda e: top.after_idle(self._check_focus))
        top.update_idletasks()
        width, height = max(self.winfo_width(), 120), top.winfo_reqheight()
        x, y = self.winfo_rootx(), self.winfo_rooty()+self.winfo_height()+3
        x = max(0, min(x,self.winfo_screenwidth()-width))
        if y+height > self.winfo_screenheight():
            y = max(0,self.winfo_rooty()-height-3)
        top.geometry(f"{width}x{height}+{x}+{y}")
        def outside(event):
            if self.popup and event.widget is not self and not str(event.widget).startswith(str(top)):
                self.close()
        self._outside_binding = self.winfo_toplevel().bind("<ButtonPress-1>", outside, add="+")
        top.deiconify()
        self.listbox.focus_force()

    def _tab(self, event):
        self.close(restore_focus=True)
        self.tk_focusNext().focus_set()
        return "break"

    def _check_focus(self):
        if not self.popup:
            return
        focused = self.focus_get()
        if focused is self:
            return
        if focused is None or not str(focused).startswith(str(self.popup)):
            self.close()

    def choose(self, event=None):
        if not self.popup:
            return "break"
        selection = self.listbox.curselection()
        if selection:
            self.variable.set(self.values[selection[0]])
            self.on_change()
        self.close(restore_focus=True)
        return "break"

    def close(self, restore_focus=False):
        top, self.popup = self.popup, None
        if self._outside_binding:
            self.winfo_toplevel().unbind("<ButtonPress-1>", self._outside_binding)
            self._outside_binding = None
        if top:
            top.destroy()
        if restore_focus and self.winfo_exists():
            self.focus_set()
