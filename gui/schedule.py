"""Service schedules: an ordered list of timed items run back to back on the
countdown timer, with a short buffer between items, so nobody has to reset
the timer by hand and the service keeps to time.
"""
import json
import re
import time
from dataclasses import dataclass, field, asdict
from datetime import datetime, timedelta
from pathlib import Path

from gui.timer_window import format_time

DEFAULT_BUFFER_SECONDS = 5


@dataclass
class ScheduleItem:
    title: str
    seconds: int


@dataclass
class ServiceSchedule:
    name: str
    items: list = field(default_factory=list)
    buffer_seconds: int = DEFAULT_BUFFER_SECONDS
    auto_start: str = ""   # "HH:MM" (optional)
    fullscreen: bool = True  # put the timer fullscreen when the schedule starts

    def offsets(self):
        """Seconds from the start of the service to the start of each item."""
        result, t = [], 0
        for item in self.items:
            result.append(t)
            t += item.seconds + self.buffer_seconds
        return result

    def total_seconds(self):
        if not self.items:
            return 0
        return sum(i.seconds for i in self.items) + self.buffer_seconds * (len(self.items) - 1)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        return cls(
            name=data.get("name", "Service"),
            items=[ScheduleItem(i["title"], int(i["seconds"])) for i in data.get("items", [])],
            buffer_seconds=int(data.get("buffer_seconds", DEFAULT_BUFFER_SECONDS)),
            auto_start=data.get("auto_start", ""),
            fullscreen=bool(data.get("fullscreen", True)),
        )


def sample_schedule():
    return ServiceSchedule("Sunday Service (example)", [
        ScheduleItem("Opening Prayer", 5 * 60),
        ScheduleItem("Praise & Worship", 20 * 60),
        ScheduleItem("Announcements", 5 * 60),
        ScheduleItem("Offering", 10 * 60),
        ScheduleItem("Sermon", 40 * 60),
        ScheduleItem("Closing Prayer", 5 * 60),
    ])


class ScheduleStore:
    """All saved schedules in one JSON file."""

    def __init__(self, path=None):
        self.path = Path(path) if path else Path(__file__).parent.parent / "data" / "schedules.json"

    def load(self):
        """Returns ({name: ServiceSchedule}, last used name)."""
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            schedules = {s["name"]: ServiceSchedule.from_dict(s) for s in data.get("schedules", [])}
            return schedules, data.get("last")
        except FileNotFoundError:
            sample = sample_schedule()
            return {sample.name: sample}, sample.name
        except Exception as e:
            print(f"[Schedule] Could not read {self.path}: {e}")
            return {}, None

    def save(self, schedules, last=None):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"last": last, "schedules": [s.to_dict() for s in schedules.values()]}
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self.path)


def parse_clock(text, now=None):
    """'10:30', '9:05', '10:30am', '6:15 pm' -> today's datetime, or None if invalid."""
    match = re.fullmatch(r'\s*(\d{1,2})[:.](\d{2})\s*([ap]\.?m\.?)?\s*', text.lower())
    if not match:
        return None
    hour, minute = int(match[1]), int(match[2])
    suffix = match[3]
    if suffix:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if suffix.startswith('p') else 0)
    if hour > 23 or minute > 59:
        return None
    now = now or datetime.now()
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0)


class ScheduleRunner:
    """Runs a schedule on the TimerWindow. Polled every 100 ms."""

    IDLE = "idle"
    WAITING = "waiting"    # armed, counting down to the auto-start time
    RUNNING = "running"    # an item is counting down
    BUFFER = "buffer"      # gap between items
    DONE = "done"

    TICK_MS = 100

    def __init__(self, timer_window, log, on_change=None):
        self.timer_window = timer_window
        self.log = log
        self.on_change = on_change
        self.schedule = None
        self.state = self.IDLE
        self.index = -1
        self.paused = False
        self.planned_start = None     # datetime the service was meant to start
        self._buffer_end = None
        self._buffer_left = 0.0
        self.timer_window.window.after(self.TICK_MS, self._tick)

    # --- Status ------------------------------------------------------------

    @property
    def active(self):
        return self.state in (self.WAITING, self.RUNNING, self.BUFFER)

    @property
    def current_item(self):
        if self.schedule and 0 <= self.index < len(self.schedule.items):
            return self.schedule.items[self.index]
        return None

    @property
    def next_item(self):
        if not self.schedule:
            return None
        nxt = 0 if self.state == self.WAITING else self.index + 1
        return self.schedule.items[nxt] if nxt < len(self.schedule.items) else None

    def buffer_remaining(self):
        if self.state != self.BUFFER:
            return 0.0
        if self.paused:
            return self._buffer_left
        return max(0.0, self._buffer_end - time.monotonic())

    def planned_end(self):
        if not self.planned_start or not self.schedule:
            return None
        return self.planned_start + timedelta(seconds=self.schedule.total_seconds())

    def projected_end(self):
        """When the service will end at the current pace (pauses and +/- time included)."""
        if not self.active or not self.schedule:
            return None
        items = self.schedule.items
        buffer = self.schedule.buffer_seconds
        now = datetime.now()
        if self.state == self.WAITING:
            left = self.timer_window.timer.remaining() + self.schedule.total_seconds()
        else:
            if self.state == self.RUNNING:
                left = self.timer_window.timer.remaining()
            else:
                left = self.buffer_remaining() - buffer  # the buffer is counted below
            later = items[self.index + 1:]
            left += sum(i.seconds for i in later) + buffer * len(later)
        return now + timedelta(seconds=left)

    def drift_seconds(self):
        """Positive = running behind the plan."""
        planned, projected = self.planned_end(), self.projected_end()
        if not planned or not projected:
            return None
        return (projected - planned).total_seconds()

    # --- Control -----------------------------------------------------------

    def start(self, schedule):
        if not schedule.items:
            self.log("Schedule has no items")
            return
        self.schedule = schedule
        self.planned_start = datetime.now()
        self.log(f"Schedule started: {schedule.name}")
        self._start_item(0)

    def arm(self, schedule, start_at):
        """Count down to start_at, then start the schedule automatically."""
        if not schedule.items:
            self.log("Schedule has no items")
            return False
        seconds = (start_at - datetime.now()).total_seconds()
        if seconds <= 0:
            self.log(f"Auto-start time {start_at:%H:%M} has already passed today")
            return False
        self.schedule = schedule
        self.state = self.WAITING
        self.paused = False
        self.index = -1
        self.planned_start = start_at
        tw = self.timer_window
        tw.set_title("Service starts in")
        tw.set_next(f"First: {schedule.items[0].title}")
        tw.set_duration(seconds)
        tw.start()
        tw.show()
        self.log(f"Schedule '{schedule.name}' will start automatically at {start_at:%H:%M}")
        self._changed()
        return True

    def pause_resume(self):
        tw = self.timer_window
        if self.state == self.RUNNING:
            if tw.timer.running:
                tw.pause()
                self.paused = True
                self.log("Schedule paused")
            else:
                tw.start()
                self.paused = False
                self.log("Schedule resumed")
        elif self.state == self.BUFFER:
            if self.paused:
                self._buffer_end = time.monotonic() + self._buffer_left
                self.paused = False
                self.log("Schedule resumed")
            else:
                self._buffer_left = self.buffer_remaining()
                self.paused = True
                self.log("Schedule paused")
        elif self.state == self.WAITING:
            self.log("Waiting for the start time; use 'Start now' or 'Stop' instead")
        self._changed()

    def skip(self):
        """End the current item now and go straight to the next one."""
        if self.state == self.WAITING:
            self.planned_start = datetime.now()
            self._start_item(0)
        elif self.state in (self.RUNNING, self.BUFFER):
            if self.index + 1 < len(self.schedule.items):
                self._start_item(self.index + 1)
            else:
                self._finish()

    def previous(self):
        """Go back to the previous item (or restart the first one)."""
        if self.state == self.DONE:
            self._start_item(self.index)          # run the last item again
        elif self.state in (self.RUNNING, self.BUFFER):
            self._start_item(max(0, self.index - 1))

    def start_from(self, schedule, index):
        """Jump to an item (e.g. the service is already under way)."""
        if not (0 <= index < len(schedule.items)):
            return
        if not self.active or schedule is not self.schedule:
            self.schedule = schedule
            # Plan as if the service started on time and is now at this item
            self.planned_start = datetime.now() - timedelta(seconds=schedule.offsets()[index])
        self._start_item(index)

    def stop(self):
        if self.state == self.IDLE:
            return
        self.state = self.IDLE
        self.index = -1
        self.paused = False
        tw = self.timer_window
        tw.set_next("")
        tw.set_title("")
        tw.set_duration(0)
        self.log("Schedule stopped")
        self._changed()

    # --- Internals ---------------------------------------------------------

    def _start_item(self, index):
        self.index = index
        self.state = self.RUNNING
        self.paused = False
        item = self.schedule.items[index]
        tw = self.timer_window
        tw.set_title(item.title)
        nxt = self.next_item
        tw.set_next(f"Next: {nxt.title}" if nxt else "Last item")
        tw.set_duration(item.seconds)
        tw.start()
        if not tw.is_visible():
            tw.show()
        self.log(f"Schedule {index + 1}/{len(self.schedule.items)}: {item.title} ({format_time(item.seconds)})")
        self._changed()

    def _finish(self):
        self.state = self.DONE
        self.paused = False
        self.timer_window.set_next("End of schedule")
        self.log(f"Schedule finished: {self.schedule.name}")
        self._changed()

    def _tick(self):
        try:
            timer = self.timer_window.timer
            if self.state == self.WAITING and timer.finished:
                self.log("Auto-start time reached")
                self._start_item(0)
            elif self.state == self.RUNNING and timer.finished:
                if self.index + 1 >= len(self.schedule.items):
                    self._finish()
                elif self.schedule.buffer_seconds <= 0:
                    self._start_item(self.index + 1)
                else:
                    # Keep 00:00 flashing for the buffer, then move on by itself
                    self.state = self.BUFFER
                    self._buffer_end = time.monotonic() + self.schedule.buffer_seconds
                    self.timer_window.set_next(f"Next: {self.next_item.title} - starting shortly")
                    self._changed()
            elif self.state == self.BUFFER and not self.paused and time.monotonic() >= self._buffer_end:
                self._start_item(self.index + 1)
            if self.active and self.on_change:
                self.on_change()
        except Exception as e:
            print(f"[Schedule] {e}")
        self.timer_window.window.after(self.TICK_MS, self._tick)

    def _changed(self):
        if self.on_change:
            self.on_change()
