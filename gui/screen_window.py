import tkinter as tk
from gui.monitors import list_monitors


class ScreenWindowMixin:
    """Window placement shared by the scripture display and the timer.

    Needs self.window (a Toplevel). Call _init_screen_window() in __init__ and
    override _on_screen_resized() to rescale contents.

    Fullscreen is done by hand (borderless window sized to a monitor) because
    Tk's '-fullscreen' on Windows keeps jumping back to the main screen.
    """

    def _init_screen_window(self, screen_fraction=0.6, min_size=(800, 600)):
        self._fullscreen = False
        self._windowed_geometry = None
        self._resize_after_id = None
        self._last_size = None

        # Start at a size proportional to the screen rather than a fixed size
        width = max(min_size[0], int(self.window.winfo_screenwidth() * screen_fraction))
        height = max(min_size[1], int(self.window.winfo_screenheight() * screen_fraction))
        self.window.geometry(f"{width}x{height}")
        self.window.minsize(300, 200)
        # Closing the window must only hide it; destroying it breaks later use
        self.window.protocol("WM_DELETE_WINDOW", self.hide)

        self.window.bind("<F11>", lambda e: self.toggle_fullscreen())
        self.window.bind("<Double-Button-1>", lambda e: self.toggle_fullscreen())
        self.window.bind("<Escape>", lambda e: self.exit_fullscreen())
        self.window.bind("<Configure>", self._on_configure)

    def _on_screen_resized(self):
        pass

    def _on_configure(self, event):
        if event.widget is not self.window:
            return
        size = (event.width, event.height)
        if size == self._last_size:
            return
        self._last_size = size
        # Resizing fires many events; rescale once it settles
        if self._resize_after_id:
            self.window.after_cancel(self._resize_after_id)
        self._resize_after_id = self.window.after(100, self._resized)

    def _resized(self):
        self._resize_after_id = None
        self._on_screen_resized()

    # --- Showing / hiding ---------------------------------------------------

    def show(self):
        self.window.deiconify()

    def hide(self):
        self.window.withdraw()

    def is_visible(self):
        return self.window.state() != 'withdrawn'

    def toggle_visible(self):
        if self.is_visible():
            self.hide()
        else:
            self.show()
        return self.is_visible()

    # --- Fullscreen ---------------------------------------------------------

    def is_fullscreen(self):
        return self._fullscreen

    def current_monitor(self):
        """The monitor containing the centre of the window."""
        monitors = list_monitors(self.window)
        if not monitors:
            return None
        self.window.update_idletasks()
        cx = self.window.winfo_rootx() + self.window.winfo_width() // 2
        cy = self.window.winfo_rooty() + self.window.winfo_height() // 2
        for monitor in monitors:
            if monitor.contains(cx, cy):
                return monitor
        return monitors[0]

    def toggle_fullscreen(self, monitor=None):
        if self._fullscreen:
            self.exit_fullscreen()
        else:
            self.enter_fullscreen(monitor)

    def enter_fullscreen(self, monitor=None):
        monitor = monitor or self.current_monitor()
        if monitor is None:
            return
        if not self._fullscreen:
            self._windowed_geometry = self.window.geometry()
        self._fullscreen = True
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.geometry(f"{monitor.width}x{monitor.height}+{monitor.x}+{monitor.y}")
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()
        self.window.after(50, self._on_screen_resized)

    def exit_fullscreen(self):
        if not self._fullscreen:
            return
        self._fullscreen = False
        self.window.withdraw()
        self.window.overrideredirect(False)
        if self._windowed_geometry:
            self.window.geometry(self._windowed_geometry)
        self.window.deiconify()
        self.window.after(50, self._on_screen_resized)

    def move_to_monitor(self, monitor):
        """Put the window in the middle of the given monitor (or fill it if fullscreen)."""
        if self._fullscreen:
            self.enter_fullscreen(monitor)
            return
        self.window.update_idletasks()
        width = min(self.window.winfo_width(), monitor.width)
        height = min(self.window.winfo_height(), monitor.height)
        x = monitor.x + (monitor.width - width) // 2
        y = monitor.y + (monitor.height - height) // 2
        self.window.geometry(f"{width}x{height}+{x}+{y}")
