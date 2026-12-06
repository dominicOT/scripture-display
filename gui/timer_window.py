import math
import time
import tkinter as tk
from tkinter import font
from gui.screen_window import ScreenWindowMixin


class CountdownTimer:
    """Countdown state, kept separate from the window so it is easy to reason about.

    Uses the monotonic clock, so it stays accurate even if Tk ticks late.
    """

    def __init__(self):
        self.duration = 0
        self._remaining = 0.0
        self._end = None        # monotonic end time while running
        self.started = False    # True once started since the last set()

    def set(self, seconds):
        self.duration = max(0, int(seconds))
        self._remaining = float(self.duration)
        self._end = None
        self.started = False

    @property
    def running(self):
        return self._end is not None

    def start(self):
        if not self.running and self._remaining > 0:
            self._end = time.monotonic() + self._remaining
            self.started = True

    def pause(self):
        if self.running:
            self._remaining = self.remaining()
            self._end = None

    def remaining(self):
        if self.running:
            left = self._end - time.monotonic()
            if left <= 0:
                self._end = None
                self._remaining = 0.0
            else:
                return left
        return self._remaining

    def adjust(self, delta):
        """Add (or with a negative delta, remove) time."""
        if self.running:
            self._end = max(time.monotonic(), self._end + delta)
        else:
            self._remaining = max(0.0, self._remaining + delta)

    @property
    def finished(self):
        return self.started and self.remaining() <= 0

    @property
    def paused(self):
        return self.started and not self.running and self.remaining() > 0


def format_time(seconds):
    # Round up, so it reads 10:00 at the start and hits 00:00 exactly at the end
    total = int(math.ceil(max(0.0, seconds) - 1e-6))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


class TimerWindow(ScreenWindowMixin):
    NORMAL_COLOUR = 'white'
    WARNING_COLOUR = '#FFB000'   # amber
    FINISHED_COLOUR = '#FF2020'  # red
    TICK_MS = 100
    FLASH_MS = 500

    def __init__(self):
        self.window = tk.Toplevel()
        self.window.title("Countdown Timer  (F11 / double-click: fullscreen, Esc: exit fullscreen)")
        self.window.configure(bg='black')
        self._init_screen_window(screen_fraction=0.4, min_size=(500, 300))

        self.timer = CountdownTimer()
        self.warn_seconds = 120
        self.listeners = []  # called with (text, colour, status) on every change

        self.title_font = font.Font(family='Arial', size=-40, weight='bold')
        self.time_font = font.Font(family='Arial', size=-200, weight='bold')
        self.next_font = font.Font(family='Arial', size=-30)

        self.title_label = tk.Label(self.window, text="", font=self.title_font, fg='white', bg='black')
        self.time_label = tk.Label(self.window, text=format_time(0), font=self.time_font,
                                   fg=self.NORMAL_COLOUR, bg='black')
        # "Next: ..." line, used when a service schedule is running
        self.next_label = tk.Label(self.window, text="", font=self.next_font, fg='#A0A0A0', bg='black')
        self.time_label.pack(expand=True)

        self._last_render = None
        self._tick()

    # --- Controls ----------------------------------------------------------

    def set_title(self, title):
        title = title.strip()
        self.title_label.config(text=title)
        if title and not self.title_label.winfo_manager():
            self.title_label.pack(side=tk.TOP, before=self.time_label, pady=(20, 0))
        elif not title and self.title_label.winfo_manager():
            self.title_label.pack_forget()
        self._on_screen_resized()

    def set_next(self, text):
        text = text.strip()
        self.next_label.config(text=text)
        if text and not self.next_label.winfo_manager():
            self.next_label.pack(side=tk.BOTTOM, before=self.time_label, pady=(0, 20))
        elif not text and self.next_label.winfo_manager():
            self.next_label.pack_forget()
        self._on_screen_resized()

    def set_duration(self, seconds):
        """Load a new duration (stops the timer and any flashing)."""
        self.timer.set(seconds)
        self._render(force=True)

    def start(self):
        self.timer.start()
        self._render(force=True)

    def pause(self):
        self.timer.pause()
        self._render(force=True)

    def adjust(self, seconds):
        self.timer.adjust(seconds)
        self._render(force=True)

    # --- Rendering ---------------------------------------------------------

    def _tick(self):
        self._render()
        self.window.after(self.TICK_MS, self._tick)

    def _state(self):
        remaining = self.timer.remaining()
        text = format_time(remaining)
        if self.timer.finished:
            # Flash between red and black until reset
            flash_on = int(time.monotonic() * 1000 / self.FLASH_MS) % 2 == 0
            return text, (self.FINISHED_COLOUR if flash_on else 'black'), "TIME UP"
        if self.timer.started and remaining <= self.warn_seconds:
            colour = self.WARNING_COLOUR
        else:
            colour = self.NORMAL_COLOUR
        if self.timer.running:
            status = "Running"
        elif self.timer.paused:
            status = "Paused"
        else:
            status = "Ready"
        return text, colour, status

    def _render(self, force=False):
        state = self._state()
        if state == self._last_render and not force:
            return
        text, colour, status = state
        resize = self._last_render is None or len(text) != len(self._last_render[0])
        self._last_render = state
        self.time_label.config(text=text, fg=colour)
        if resize:
            self._on_screen_resized()
        # Listeners (the control panel readout) never see the black flash phase
        shown_colour = self.FINISHED_COLOUR if status == "TIME UP" else colour
        for listener in self.listeners:
            listener(text, shown_colour, status)

    def _on_screen_resized(self):
        width = max(self.window.winfo_width(), 1)
        height = max(self.window.winfo_height(), 1)
        has_title = bool(self.title_label.cget('text'))
        has_next = bool(self.next_label.cget('text'))
        self.title_font.configure(size=-max(12, int(height * 0.09)))
        self.next_font.configure(size=-max(10, int(height * 0.06)))
        # Make the digits as large as the window allows (bold digits ~0.62em wide)
        chars = max(len(self.time_label.cget('text')), 5)
        usable_height = height * (0.75 - (0.15 if has_title else 0) - (0.1 if has_next else 0))
        size = min(width * 0.92 / (chars * 0.62), usable_height)
        self.time_font.configure(size=-max(20, int(size)))
