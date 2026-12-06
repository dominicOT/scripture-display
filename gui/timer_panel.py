import tkinter as tk
from tkinter import ttk


class TimerPanel:
    """Countdown controls, shown in the control panel's Timer tab."""

    def __init__(self, parent, timer_window, list_screens, log):
        self.timer_window = timer_window
        self.list_screens = list_screens
        self.log = log
        self._screens = {}
        self.is_schedule_running = lambda: False  # set by the app

        frame = tk.Frame(parent, padx=10, pady=10)
        frame.pack(fill=tk.BOTH, expand=True)

        # --- Setup ---
        setup = tk.LabelFrame(frame, text="Countdown", padx=10, pady=10)
        setup.pack(fill=tk.X, pady=(0, 10))

        tk.Label(setup, text="Title (optional):").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.title_var = tk.StringVar()
        title_entry = tk.Entry(setup, textvariable=self.title_var, width=35, font=('Arial', 11))
        title_entry.grid(row=0, column=1, columnspan=5, sticky=tk.W, pady=5, padx=5)
        self.title_var.trace_add("write", lambda *a: self.timer_window.set_title(self.title_var.get()))

        tk.Label(setup, text="Duration:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.minutes_var = tk.StringVar(value="30")
        self.seconds_var = tk.StringVar(value="0")
        tk.Spinbox(setup, from_=0, to=600, textvariable=self.minutes_var, width=5,
                   font=('Arial', 11)).grid(row=1, column=1, sticky=tk.W, padx=5)
        tk.Label(setup, text="min").grid(row=1, column=2, sticky=tk.W)
        tk.Spinbox(setup, from_=0, to=59, textvariable=self.seconds_var, width=5,
                   font=('Arial', 11)).grid(row=1, column=3, sticky=tk.W, padx=5)
        tk.Label(setup, text="sec").grid(row=1, column=4, sticky=tk.W)

        tk.Label(setup, text="Turn amber when:").grid(row=2, column=0, sticky=tk.W, pady=5)
        self.warn_var = tk.StringVar(value="2")
        tk.Spinbox(setup, from_=0, to=60, textvariable=self.warn_var, width=5,
                   font=('Arial', 11)).grid(row=2, column=1, sticky=tk.W, padx=5)
        tk.Label(setup, text="min left (0 = no warning)").grid(row=2, column=2, columnspan=4, sticky=tk.W)
        self.warn_var.trace_add("write", lambda *a: self._apply_warning())

        # --- Run controls ---
        run = tk.LabelFrame(frame, text="Run", padx=10, pady=10)
        run.pack(fill=tk.X, pady=(0, 10))

        buttons = tk.Frame(run)
        buttons.pack(fill=tk.X)
        tk.Button(buttons, text="Start / Resume", command=self.start, bg='green', fg='white',
                  font=('Arial', 11, 'bold'), height=2).pack(side=tk.LEFT, padx=4, fill=tk.X, expand=True)
        tk.Button(buttons, text="Pause", command=self.pause, bg='orange', fg='white',
                  font=('Arial', 11, 'bold'), height=2).pack(side=tk.LEFT, padx=4, fill=tk.X, expand=True)
        tk.Button(buttons, text="Reset", command=self.reset, bg='red', fg='white',
                  font=('Arial', 11, 'bold'), height=2).pack(side=tk.LEFT, padx=4, fill=tk.X, expand=True)

        adjust = tk.Frame(run)
        adjust.pack(fill=tk.X, pady=(8, 0))
        for label, delta in (("-5 min", -300), ("-1 min", -60), ("+1 min", 60), ("+5 min", 300)):
            tk.Button(adjust, text=label, command=lambda d=delta: self.adjust(d),
                      font=('Arial', 10)).pack(side=tk.LEFT, padx=4, fill=tk.X, expand=True)

        # Operator's copy of what the minister sees
        readout = tk.Frame(run, bg='black')
        readout.pack(fill=tk.X, pady=(10, 0))
        self.readout_title = tk.Label(readout, text="", font=('Arial', 11), fg='white', bg='black')
        self.readout_title.pack()
        self.readout_time = tk.Label(readout, text="00:00", font=('Arial', 40, 'bold'), fg='white', bg='black')
        self.readout_time.pack()
        self.readout_status = tk.Label(readout, text="Ready", font=('Arial', 10), fg='gray', bg='black')
        self.readout_status.pack(pady=(0, 5))
        self.title_var.trace_add("write", lambda *a: self.readout_title.config(text=self.title_var.get()))

        # --- Timer screen ---
        screen = tk.LabelFrame(frame, text="Timer Window", padx=10, pady=10)
        screen.pack(fill=tk.X)

        tk.Label(screen, text="Timer screen:").grid(row=0, column=0, sticky=tk.W, pady=5)
        self.screen_var = tk.StringVar()
        self.screen_combo = ttk.Combobox(screen, textvariable=self.screen_var, state="readonly",
                                         width=30, postcommand=self.refresh_screens)
        self.screen_combo.grid(row=0, column=1, sticky=tk.W, padx=5, pady=5)
        self.screen_combo.bind("<<ComboboxSelected>>", self._on_screen_selected)

        screen_buttons = tk.Frame(screen)
        screen_buttons.grid(row=1, column=0, columnspan=2, sticky=tk.W, pady=(5, 0))
        tk.Button(screen_buttons, text="Show / Hide Timer Window", command=self.toggle_window,
                  font=('Arial', 10)).pack(side=tk.LEFT, padx=(0, 5))
        tk.Button(screen_buttons, text="Fullscreen On/Off", command=self.toggle_fullscreen,
                  font=('Arial', 10)).pack(side=tk.LEFT, padx=5)

        self.timer_window.listeners.append(self._update_readout)
        self.refresh_screens()
        self._apply_warning()
        self.timer_window.set_duration(self._duration_seconds())

    # --- Helpers -----------------------------------------------------------

    @staticmethod
    def _int(var, default=0):
        try:
            return max(0, int(var.get()))
        except (ValueError, tk.TclError):
            return default

    def _duration_seconds(self):
        return self._int(self.minutes_var) * 60 + min(59, self._int(self.seconds_var))

    def _apply_warning(self):
        self.timer_window.warn_seconds = self._int(self.warn_var, 2) * 60

    def _update_readout(self, text, colour, status):
        self.readout_time.config(text=text, fg=colour)
        self.readout_status.config(text=status, fg=colour if status == "TIME UP" else 'gray')

    # --- Actions -----------------------------------------------------------

    def start(self):
        timer = self.timer_window.timer
        if timer.running:
            return
        if timer.paused:
            self.timer_window.start()
            self.log("Timer resumed")
        elif self.is_schedule_running():
            self.log("A schedule is running - control it from the Schedule tab")
            return
        else:
            seconds = self._duration_seconds()
            if seconds <= 0:
                self.log("Timer: set a duration first")
                return
            self.timer_window.set_duration(seconds)
            self.timer_window.start()
            title = self.title_var.get().strip()
            self.log(f"Timer started: {title + ' - ' if title else ''}{self.minutes_var.get()} min {self.seconds_var.get()} sec")
        if not self.timer_window.is_visible():
            self.timer_window.show()

    def pause(self):
        if self.timer_window.timer.running:
            self.timer_window.pause()
            self.log("Timer paused")

    def reset(self):
        if self.is_schedule_running():
            self.log("A schedule is running - stop it from the Schedule tab first")
            return
        self.timer_window.set_duration(self._duration_seconds())
        self.log("Timer reset")

    def adjust(self, delta):
        self.timer_window.adjust(delta)
        sign = "+" if delta > 0 else "-"
        self.log(f"Timer adjusted {sign}{abs(delta) // 60} min")

    # --- Screen ------------------------------------------------------------

    def refresh_screens(self):
        monitors = self.list_screens()
        self._screens = {m.label: m for m in monitors}
        labels = list(self._screens)
        self.screen_combo['values'] = labels
        if labels and self.screen_var.get() not in self._screens:
            secondary = [m.label for m in monitors if not m.primary]
            self.screen_var.set(secondary[-1] if secondary else labels[0])

    def _selected_screen(self):
        if not self._screens:
            self.refresh_screens()
        return self._screens.get(self.screen_var.get())

    def _on_screen_selected(self, event=None):
        monitor = self._selected_screen()
        if monitor:
            self.timer_window.show()
            self.timer_window.move_to_monitor(monitor)
            self.log(f"Timer moved to {monitor.label}")

    def toggle_window(self):
        visible = self.timer_window.toggle_visible()
        self.log("Timer window shown" if visible else "Timer window hidden")

    def toggle_fullscreen(self):
        if self.timer_window.is_fullscreen():
            self.timer_window.exit_fullscreen()
            self.log("Timer fullscreen off")
            return
        self.enter_fullscreen()

    def enter_fullscreen(self):
        """Fullscreen on the screen chosen in 'Timer screen' (no-op if already fullscreen)."""
        if self.timer_window.is_fullscreen():
            return
        monitor = self._selected_screen()
        self.timer_window.show()
        self.timer_window.enter_fullscreen(monitor)
        self.log(f"Timer fullscreen on {monitor.label if monitor else 'current screen'} (Esc exits)")
