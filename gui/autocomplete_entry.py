import tkinter as tk


class AutocompleteEntry:
    """Adds a suggestion dropdown under an Entry.

    suggest(text) -> list of objects with .label and .completion
    on_choose(suggestion, via_enter) is called when one is picked.

    Keys: Down/Up move, Tab completes, Enter picks, Esc closes.
    """

    def __init__(self, entry, suggest, on_choose=None, on_enter_without_choice=None, rows=10,
                 var=None, min_width=520):
        self.min_width = min_width
        self.entry = entry
        self.suggest = suggest
        self.on_choose = on_choose
        self.on_enter_without_choice = on_enter_without_choice
        self.rows = rows
        self.suggestions = []
        self._suppress = False

        self.popup = tk.Toplevel(entry)
        self.popup.withdraw()
        self.popup.overrideredirect(True)
        self.popup.attributes('-topmost', True)
        self.listbox = tk.Listbox(self.popup, font=('Arial', 10), activestyle='none',
                                  selectbackground='#2060C0', selectforeground='white',
                                  exportselection=False, bd=1, relief=tk.SOLID)
        self.listbox.pack(fill=tk.BOTH, expand=True)
        self.listbox.bind("<ButtonRelease-1>", self._on_click)

        self.var = var or tk.StringVar(master=entry)
        entry.config(textvariable=self.var)
        self.var.trace_add("write", lambda *a: self._on_text_changed())

        entry.bind("<Down>", lambda e: self._move(1))
        entry.bind("<Up>", lambda e: self._move(-1))
        entry.bind("<Tab>", self._on_tab)
        entry.bind("<Return>", self._on_enter)
        entry.bind("<KP_Enter>", self._on_enter)
        entry.bind("<Escape>", lambda e: self.close())
        entry.bind("<FocusOut>", lambda e: entry.after(200, self._close_if_unfocused))
        # Moving/resizing the control panel would leave the list floating elsewhere
        toplevel = entry.winfo_toplevel()
        toplevel.bind("<Configure>", lambda e: self.close() if e.widget is toplevel else None, add="+")

    # --- Public ------------------------------------------------------------

    def get(self):
        return self.var.get()

    def set(self, text, refresh=True):
        self._suppress = not refresh
        self.var.set(text)
        self._suppress = False
        self.entry.icursor(tk.END)

    def is_open(self):
        return self.popup.state() != 'withdrawn'

    def close(self):
        self.popup.withdraw()

    def refresh(self):
        self._on_text_changed()

    # --- Internals ---------------------------------------------------------

    def _on_text_changed(self):
        if self._suppress:
            return
        text = self.var.get()
        try:
            self.suggestions = self.suggest(text) if text.strip() else []
        except Exception as e:
            print(f"[Autocomplete] {e}")
            self.suggestions = []
        if not self.suggestions:
            self.close()
            return
        self.listbox.delete(0, tk.END)
        for s in self.suggestions:
            self.listbox.insert(tk.END, s.label)
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(0)
        self.listbox.activate(0)
        self._open()

    def _open(self):
        self.entry.update_idletasks()
        rows = min(len(self.suggestions), self.rows)
        self.listbox.config(height=rows)
        x = self.entry.winfo_rootx()
        y = self.entry.winfo_rooty() + self.entry.winfo_height()
        width = max(self.entry.winfo_width(), self.min_width)
        height = self.listbox.winfo_reqheight()
        self.popup.geometry(f"{width}x{height}+{x}+{y}")
        self.popup.deiconify()
        self.popup.lift()

    def _selected(self):
        if not self.is_open() or not self.suggestions:
            return None
        sel = self.listbox.curselection()
        return self.suggestions[sel[0] if sel else 0]

    def _move(self, step):
        if not self.is_open():
            self._on_text_changed()
            return "break"
        sel = self.listbox.curselection()
        index = (sel[0] if sel else -1) + step
        index = max(0, min(len(self.suggestions) - 1, index))
        self.listbox.selection_clear(0, tk.END)
        self.listbox.selection_set(index)
        self.listbox.activate(index)
        self.listbox.see(index)
        return "break"

    def _choose(self, suggestion, via_enter):
        self.set(suggestion.completion)
        if self.on_choose:
            self.on_choose(suggestion, via_enter)

    def _on_tab(self, event):
        suggestion = self._selected()
        if suggestion:
            self._choose(suggestion, via_enter=False)
            return "break"   # keep focus here while completing
        return None          # no list: normal Tab moves to the next field

    def _on_enter(self, event):
        suggestion = self._selected()
        if suggestion:
            self._choose(suggestion, via_enter=True)
        elif self.on_enter_without_choice:
            self.on_enter_without_choice()
        return "break"

    def _on_click(self, event):
        index = self.listbox.nearest(event.y)
        if 0 <= index < len(self.suggestions):
            self._choose(self.suggestions[index], via_enter=True)
        self.entry.focus_set()

    def _close_if_unfocused(self):
        focused = self.entry.focus_get()
        if focused is not self.entry and focused is not self.listbox:
            self.close()
