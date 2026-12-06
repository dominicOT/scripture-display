import tkinter as tk
from datetime import datetime, timedelta
from tkinter import ttk, messagebox

from gui.schedule import ScheduleItem, ServiceSchedule, ScheduleRunner, ScheduleStore, parse_clock
from gui.timer_window import format_time


class SchedulePanel:
    """The Schedule tab: build, save and run service schedules on the timer window."""

    def __init__(self, parent, timer_window, log, store=None,
                 toggle_fullscreen=None, enter_fullscreen=None):
        self.timer_window = timer_window
        # Supplied by the Timer tab so the 'Timer screen' choice is respected
        self.toggle_fullscreen = toggle_fullscreen or timer_window.toggle_fullscreen
        self.enter_fullscreen = enter_fullscreen or timer_window.enter_fullscreen
        self.log = log
        self.store = store or ScheduleStore()
        self.schedules, last = self.store.load()
        self.schedule = None
        self.dirty = False
        self.runner = ScheduleRunner(timer_window, log, on_change=self._refresh_status)

        frame = tk.Frame(parent, padx=10, pady=10)
        frame.pack(fill=tk.BOTH, expand=True)
        self._build_file_row(frame)
        self._build_list(frame)
        self._build_editor(frame)
        self._build_settings(frame)
        self._build_run(frame)

        if last in self.schedules:
            self._load(last)
        elif self.schedules:
            self._load(next(iter(self.schedules)))
        else:
            self._new()

    # --- UI ----------------------------------------------------------------

    def _build_file_row(self, frame):
        row = tk.Frame(frame)
        row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(row, text="Schedule:").pack(side=tk.LEFT)
        self.pick_var = tk.StringVar()
        self.pick_combo = ttk.Combobox(row, textvariable=self.pick_var, state="readonly", width=26)
        self.pick_combo.pack(side=tk.LEFT, padx=5)
        self.pick_combo.bind("<<ComboboxSelected>>", lambda e: self._on_pick())
        tk.Label(row, text="Name:").pack(side=tk.LEFT, padx=(10, 0))
        self.name_var = tk.StringVar()
        tk.Entry(row, textvariable=self.name_var, width=22).pack(side=tk.LEFT, padx=5)
        tk.Button(row, text="Save", command=self._save, bg='blue', fg='white',
                  font=('Arial', 9, 'bold')).pack(side=tk.LEFT, padx=2)
        tk.Button(row, text="New", command=self._on_new).pack(side=tk.LEFT, padx=2)
        tk.Button(row, text="Delete", command=self._delete).pack(side=tk.LEFT, padx=2)

    def _build_list(self, frame):
        box = tk.Frame(frame)
        box.pack(fill=tk.X)
        columns = ("num", "starts", "title", "duration")
        self.tree = ttk.Treeview(box, columns=columns, show="headings", height=7, selectmode="browse")
        for col, text, width, anchor in (("num", "#", 30, tk.CENTER), ("starts", "Starts", 80, tk.CENTER),
                                         ("title", "Item", 330, tk.W), ("duration", "Duration", 80, tk.CENTER)):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, anchor=anchor, stretch=(col == "title"))
        self.tree.tag_configure("current", background="#C8F0C8")
        self.tree.tag_configure("done", foreground="gray")
        self.tree.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._on_select())
        self.tree.bind("<Double-1>", lambda e: self._jump_to_selected())
        scroll = ttk.Scrollbar(box, orient=tk.VERTICAL, command=self.tree.yview)
        scroll.pack(side=tk.LEFT, fill=tk.Y)
        self.tree.config(yscrollcommand=scroll.set)

        side = tk.Frame(box)
        side.pack(side=tk.LEFT, padx=(6, 0), fill=tk.Y)
        tk.Button(side, text="▲ Up", width=8, command=lambda: self._move(-1)).pack(pady=2)
        tk.Button(side, text="▼ Down", width=8, command=lambda: self._move(1)).pack(pady=2)
        tk.Button(side, text="Remove", width=8, command=self._remove).pack(pady=2)

        self.total_label = tk.Label(frame, text="", fg='gray', anchor=tk.W)
        self.total_label.pack(fill=tk.X)

    def _build_editor(self, frame):
        row = tk.Frame(frame)
        row.pack(fill=tk.X, pady=(4, 6))
        tk.Label(row, text="Item:").pack(side=tk.LEFT)
        self.item_title_var = tk.StringVar()
        tk.Entry(row, textvariable=self.item_title_var, width=24).pack(side=tk.LEFT, padx=5)
        self.item_min_var = tk.StringVar(value="10")
        self.item_sec_var = tk.StringVar(value="0")
        tk.Spinbox(row, from_=0, to=600, textvariable=self.item_min_var, width=4).pack(side=tk.LEFT)
        tk.Label(row, text="min").pack(side=tk.LEFT, padx=(2, 6))
        tk.Spinbox(row, from_=0, to=59, textvariable=self.item_sec_var, width=4).pack(side=tk.LEFT)
        tk.Label(row, text="sec").pack(side=tk.LEFT, padx=(2, 8))
        tk.Button(row, text="Add", command=self._add, width=7).pack(side=tk.LEFT, padx=2)
        tk.Button(row, text="Update selected", command=self._update).pack(side=tk.LEFT, padx=2)

    def _build_settings(self, frame):
        row = tk.Frame(frame)
        row.pack(fill=tk.X, pady=(0, 6))
        tk.Label(row, text="Buffer between items:").pack(side=tk.LEFT)
        self.buffer_var = tk.StringVar(value="5")
        tk.Spinbox(row, from_=0, to=120, textvariable=self.buffer_var, width=4).pack(side=tk.LEFT, padx=4)
        tk.Label(row, text="sec").pack(side=tk.LEFT, padx=(0, 15))
        self.buffer_var.trace_add("write", lambda *a: self._on_settings_changed())
        tk.Label(row, text="Auto-start at (HH:MM, optional):").pack(side=tk.LEFT)
        self.auto_var = tk.StringVar()
        tk.Entry(row, textvariable=self.auto_var, width=8).pack(side=tk.LEFT, padx=4)
        self.auto_var.trace_add("write", lambda *a: self._on_settings_changed())

    def _build_run(self, frame):
        run = tk.LabelFrame(frame, text="Run Schedule", padx=8, pady=8)
        run.pack(fill=tk.X)
        buttons = tk.Frame(run)
        buttons.pack(fill=tk.X)
        tk.Button(buttons, text="Start now", command=self._start, bg='green', fg='white',
                  font=('Arial', 10, 'bold')).pack(side=tk.LEFT, padx=3, fill=tk.X, expand=True)
        tk.Button(buttons, text="Arm auto-start", command=self._arm, bg='#2E7D32', fg='white',
                  font=('Arial', 10)).pack(side=tk.LEFT, padx=3, fill=tk.X, expand=True)
        tk.Button(buttons, text="Pause / Resume", command=self.runner.pause_resume, bg='orange', fg='white',
                  font=('Arial', 10, 'bold')).pack(side=tk.LEFT, padx=3, fill=tk.X, expand=True)
        tk.Button(buttons, text="◀ Previous", command=self.runner.previous,
                  font=('Arial', 10)).pack(side=tk.LEFT, padx=3, fill=tk.X, expand=True)
        tk.Button(buttons, text="Next ▶", command=self.runner.skip,
                  font=('Arial', 10)).pack(side=tk.LEFT, padx=3, fill=tk.X, expand=True)
        tk.Button(buttons, text="Stop", command=self._stop, bg='red', fg='white',
                  font=('Arial', 10, 'bold')).pack(side=tk.LEFT, padx=3, fill=tk.X, expand=True)
        screen_row = tk.Frame(run)
        screen_row.pack(fill=tk.X, pady=(8, 0))
        tk.Button(screen_row, text="Timer Fullscreen On/Off", command=self.toggle_fullscreen,
                  font=('Arial', 10, 'bold'), bg='#303030', fg='white').pack(side=tk.LEFT, padx=3)
        self.fullscreen_var = tk.BooleanVar(value=True)
        tk.Checkbutton(screen_row, text="Go fullscreen automatically when the schedule starts",
                       variable=self.fullscreen_var).pack(side=tk.LEFT, padx=8)
        self.fullscreen_var.trace_add("write", lambda *a: self._on_settings_changed())
        tk.Label(screen_row, text="(screen: Timer tab > Timer screen)", fg='gray').pack(side=tk.LEFT)

        self.status_label = tk.Label(run, text="Not running", anchor=tk.W, justify=tk.LEFT,
                                     font=('Arial', 10, 'bold'))
        self.status_label.pack(fill=tk.X, pady=(8, 0))
        tk.Label(run, text="Tip: double-click an item to jump to it while running "
                           "(or to start from it if the service is already under way).",
                 fg='gray', anchor=tk.W).pack(fill=tk.X)

    # --- Schedules: load / save -------------------------------------------

    def _refresh_pick_list(self):
        self.pick_combo['values'] = list(self.schedules)
        self.pick_var.set(self.schedule.name if self.schedule and self.schedule.name in self.schedules else "")

    def _load(self, name):
        source = self.schedules[name]
        # Edit a copy so unsaved changes don't leak into the saved version
        self.schedule = ServiceSchedule.from_dict(source.to_dict())
        self._show_schedule()
        self.dirty = False

    def _new(self):
        self.schedule = ServiceSchedule("New Service")
        self._show_schedule()
        self.dirty = False

    def _show_schedule(self):
        s = self.schedule
        self.name_var.set(s.name)
        self._loading = True
        self.buffer_var.set(str(s.buffer_seconds))
        self.auto_var.set(s.auto_start)
        self.fullscreen_var.set(s.fullscreen)
        self._loading = False
        self._refresh_pick_list()
        self._refresh_tree()

    def _confirm_discard(self):
        if not self.dirty:
            return True
        return messagebox.askyesno("Unsaved changes",
                                   f"'{self.schedule.name}' has unsaved changes. Discard them?")

    def _on_pick(self):
        name = self.pick_var.get()
        if self.schedule and name == self.schedule.name and not self.dirty:
            return
        if self.runner.active:
            self.log("Stop the running schedule before switching")
            self._refresh_pick_list()
            return
        if not self._confirm_discard():
            self._refresh_pick_list()
            return
        self._load(name)
        self.log(f"Loaded schedule: {name}")

    def _on_new(self):
        if self.runner.active:
            self.log("Stop the running schedule first")
            return
        if self._confirm_discard():
            self._new()

    def _save(self):
        name = self.name_var.get().strip()
        if not name:
            self.log("Schedule: enter a name before saving")
            return
        self._apply_settings()
        self.schedule.name = name
        self.schedules[name] = ServiceSchedule.from_dict(self.schedule.to_dict())
        try:
            self.store.save(self.schedules, last=name)
        except OSError as e:
            self.log(f"Could not save schedules: {e}")
            return
        self.dirty = False
        self._refresh_pick_list()
        self.log(f"Schedule saved: {name}")

    def _delete(self):
        name = self.pick_var.get()
        if name not in self.schedules:
            return
        if self.runner.active and self.runner.schedule is self.schedule:
            self.log("Stop the running schedule first")
            return
        if not messagebox.askyesno("Delete schedule", f"Delete '{name}'?"):
            return
        del self.schedules[name]
        self.store.save(self.schedules, last=None)
        self.log(f"Schedule deleted: {name}")
        if self.schedules:
            self._load(next(iter(self.schedules)))
        else:
            self._new()

    # --- Items -------------------------------------------------------------

    def _selected_index(self):
        sel = self.tree.selection()
        return self.tree.index(sel[0]) if sel else None

    def _item_from_fields(self):
        title = self.item_title_var.get().strip()
        try:
            seconds = max(0, int(self.item_min_var.get())) * 60 + min(59, max(0, int(self.item_sec_var.get())))
        except ValueError:
            seconds = 0
        if not title or seconds <= 0:
            self.log("Schedule: give the item a name and a duration")
            return None
        return ScheduleItem(title, seconds)

    def _structure_locked(self):
        if self.runner.active and self.runner.schedule is self.schedule:
            self.log("Can't add, remove or reorder while the schedule is running (Update still works)")
            return True
        return False

    def _add(self):
        if self._structure_locked():
            return
        item = self._item_from_fields()
        if not item:
            return
        index = self._selected_index()
        index = len(self.schedule.items) if index is None else index + 1
        self.schedule.items.insert(index, item)
        self._changed(select=index)
        self.item_title_var.set("")

    def _update(self):
        index = self._selected_index()
        if index is None:
            self.log("Schedule: select an item to update")
            return
        item = self._item_from_fields()
        if not item:
            return
        self.schedule.items[index] = item
        self._changed(select=index)

    def _remove(self):
        if self._structure_locked():
            return
        index = self._selected_index()
        if index is None:
            return
        del self.schedule.items[index]
        self._changed(select=min(index, len(self.schedule.items) - 1))

    def _move(self, step):
        if self._structure_locked():
            return
        index = self._selected_index()
        if index is None:
            return
        target = index + step
        if not 0 <= target < len(self.schedule.items):
            return
        items = self.schedule.items
        items[index], items[target] = items[target], items[index]
        self._changed(select=target)

    def _on_select(self):
        index = self._selected_index()
        if index is None:
            return
        item = self.schedule.items[index]
        self.item_title_var.set(item.title)
        self.item_min_var.set(str(item.seconds // 60))
        self.item_sec_var.set(str(item.seconds % 60))

    def _on_settings_changed(self):
        if getattr(self, "_loading", False) or not self.schedule:
            return
        self._apply_settings()
        self.dirty = True
        self._refresh_tree()

    def _apply_settings(self):
        try:
            self.schedule.buffer_seconds = max(0, int(self.buffer_var.get()))
        except ValueError:
            pass
        self.schedule.auto_start = self.auto_var.get().strip()
        self.schedule.fullscreen = bool(self.fullscreen_var.get())

    def _changed(self, select=None):
        self.dirty = True
        self._refresh_tree()
        if select is not None and select >= 0:
            children = self.tree.get_children()
            if select < len(children):
                self.tree.selection_set(children[select])
                self.tree.see(children[select])

    # --- Display -----------------------------------------------------------

    def _start_reference(self):
        """Clock time the plan is measured from, if there is one."""
        if self.runner.active and self.runner.schedule is self.schedule and self.runner.planned_start:
            return self.runner.planned_start
        return parse_clock(self.schedule.auto_start) if self.schedule.auto_start else None

    def _refresh_tree(self):
        selected = self._selected_index()
        self.tree.delete(*self.tree.get_children())
        start = self._start_reference()
        running_this = self.runner.schedule is self.schedule and self.runner.state != ScheduleRunner.IDLE
        for i, (item, offset) in enumerate(zip(self.schedule.items, self.schedule.offsets())):
            if start:
                starts = (start + timedelta(seconds=offset)).strftime("%H:%M:%S")
            else:
                starts = "+" + format_time(offset)
            tags = ()
            if running_this and self.runner.state != ScheduleRunner.WAITING:
                if i == self.runner.index:
                    tags = ("current",)
                elif i < self.runner.index:
                    tags = ("done",)
            self.tree.insert("", tk.END, values=(i + 1, starts, item.title, format_time(item.seconds)), tags=tags)
        if selected is not None and selected < len(self.schedule.items):
            self.tree.selection_set(self.tree.get_children()[selected])

        total = self.schedule.total_seconds()
        text = f"{len(self.schedule.items)} items, total {format_time(total)} including {self.schedule.buffer_seconds}s buffers"
        if start:
            text += f"  -  ends {(start + timedelta(seconds=total)):%H:%M:%S}"
        if self.dirty:
            text += "  (unsaved changes)"
        self.total_label.config(text=text)
        self._last_tree_state = (self.runner.state, self.runner.index)

    def _refresh_status(self):
        r = self.runner
        if (r.state, r.index) != getattr(self, "_last_tree_state", None):
            self._refresh_tree()
        if r.state == r.IDLE:
            self.status_label.config(text="Not running", fg='black')
            return
        if r.state == r.DONE:
            self.status_label.config(text=f"Finished: {r.schedule.name}", fg='black')
            return

        n = len(r.schedule.items)
        if r.state == r.WAITING:
            line = f"Waiting - starts at {r.planned_start:%H:%M}   First: {r.schedule.items[0].title}"
        else:
            item = r.current_item
            nxt = r.next_item
            line = f"Now {r.index + 1}/{n}: {item.title}"
            if r.state == r.BUFFER:
                line += f"  (next in {int(r.buffer_remaining()) + 1}s)"
            if r.paused:
                line += "  [PAUSED]"
            line += f"   Next: {nxt.title}" if nxt else "   (last item)"

        projected, drift = r.projected_end(), r.drift_seconds()
        if projected:
            line += f"\nService ends ~{projected:%H:%M:%S}"
            if r.planned_end():
                line += f" (planned {r.planned_end():%H:%M:%S})"
        colour = 'dark green'
        if drift is not None:
            if drift >= 5:
                line += f"  -  {format_time(drift)} BEHIND"
                colour = '#C05000'
            elif drift <= -5:
                line += f"  -  {format_time(-drift)} ahead"
                colour = '#1050A0'
            else:
                line += "  -  on time"
        self.status_label.config(text=line, fg=colour)

    # --- Run ---------------------------------------------------------------

    def _ready_to_run(self):
        self._apply_settings()
        if not self.schedule.items:
            self.log("Schedule has no items")
            return False
        if self.runner.active:
            self.log("A schedule is already running; press Stop first")
            return False
        return True

    def _start(self):
        if self._ready_to_run():
            self.runner.start(self.schedule)
            self._auto_fullscreen()

    def _arm(self):
        if not self._ready_to_run():
            return
        start_at = parse_clock(self.schedule.auto_start)
        if not start_at:
            self.log("Enter an auto-start time like 10:00 or 9:30am")
            return
        if self.runner.arm(self.schedule, start_at):
            self._auto_fullscreen()

    def _stop(self):
        if self.runner.active and not messagebox.askyesno("Stop schedule", "Stop the running schedule?"):
            return
        self.runner.stop()
        self._refresh_tree()

    def _jump_to_selected(self):
        index = self._selected_index()
        if index is None:
            return
        if self.runner.active and self.runner.schedule is not self.schedule:
            self.log("Another schedule is running; press Stop first")
            return
        self._apply_settings()
        was_running = self.runner.active
        self.runner.start_from(self.schedule, index)
        if not was_running:
            self._auto_fullscreen()

    def _auto_fullscreen(self):
        if self.schedule.fullscreen and self.runner.active:
            self.enter_fullscreen()

    def is_running(self):
        return self.runner.active
