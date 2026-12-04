"""Deterministic, millisecond-based bench model; no GUI or electrical IO."""
from dataclasses import dataclass
import math


@dataclass(frozen=True)
class Settings:
    hold: int = 3000
    delay: int = 1000
    feed: int = 1000
    revolution: int = 4000
    timeout: int = 8000
    target: int = 5
    mode: str = "AUTO"
    feed_enabled: bool = True
    feed_speed: int = 50
    crank_speed: int = 50
    switch_guard: int = 0

    def validate(self):
        if not isinstance(self.feed_enabled,bool):
            raise ValueError("Feed enabled must be true or false.")
        if isinstance(self.feed_speed,bool) or not isinstance(self.feed_speed,int) or not 1<=self.feed_speed<=100:
            raise ValueError("Feed speed must be a whole percentage from 1 to 100.")
        if isinstance(self.crank_speed,bool) or not isinstance(self.crank_speed,int) or not 1<=self.crank_speed<=100:
            raise ValueError("Crank speed must be a whole percentage from 1 to 100.")
        for name in ("hold", "delay", "feed", "revolution", "timeout", "target", "switch_guard"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError("Settings must be whole milliseconds/counts.")
        if not 0 <= self.switch_guard <= 1000:
            raise ValueError("Switch repeat ignore must be 0–1 second.")
        if not (100 <= self.hold <= 30000 and 0 <= self.delay <= 30000 and 100 <= self.feed <= 30000 and 1000 <= self.revolution <= 60000 and 1000 <= self.timeout <= 120000 and 1 <= self.target <= 10000):
            raise ValueError("Settings outside supported bench ranges.")
        if self.mode not in ("AUTO", "SWITCH"):
            raise ValueError("Mode must be AUTO or SWITCH.")
        if self.feed_enabled and self.delay + self.feed >= self.timeout:
            raise ValueError("Feed must finish before the movement timeout.")
        if self.mode == "AUTO":
            if self.timeout <= self.revolution:
                raise ValueError("Timeout must exceed the example revolution time.")
            if self.feed_enabled and (self.delay * 4 < self.revolution or (self.delay + self.feed) * 4 > 3 * self.revolution):
                raise ValueError("AUTO demo feeding must fit within 25–75% of a revolution.")


class Engine:
    ACTIVE = ("SEEK", "HOLD", "RUN", "PAUSED")

    def __init__(self, settings=None):
        self.settings = settings or Settings()
        self.state = "IDLE"
        self.elapsed = 0
        self.feed_elapsed = 0
        self.completed = 0
        self.primed = False
        self.lower = False
        self.armed = True
        self.error = "NONE"
        self.paused_state = None
        self.total = 0
        self.repeat_remaining = self.ignored_switch = self.lower_held = 0

    @property
    def busy(self):
        return self.state in self.ACTIVE

    def configure(self, settings):
        if self.busy or self.state == "ERROR":
            raise ValueError("Stop/reset before applying settings.")
        settings.validate()
        self.settings = settings

    def start(self, lower=False):
        if self.busy or self.state == "ERROR":
            raise ValueError("Stop/reset before starting.")
        self.settings.validate()
        self.__init__(self.settings)
        self.lower = bool(lower)
        if self.settings.mode == "SWITCH" and lower:
            self._hold()
        else:
            self.state = "SEEK"

    def stop(self):
        if self.state != "ERROR":
            self.state = "STOPPED"
            self.paused_state = None

    def reset(self):
        self.__init__(self.settings)

    def fault(self, reason):
        self.state = "ERROR"
        self.error = reason
        self.paused_state = None

    def pause(self):
        if self.state in ("SEEK", "HOLD", "RUN"):
            self.paused_state, self.state = self.state, "PAUSED"

    def resume(self):
        if self.state == "PAUSED":
            self.state, self.paused_state = self.paused_state, None

    @property
    def crank_on(self):
        return self.state in ("SEEK", "RUN")

    @property
    def feed_on(self):
        return self.settings.feed_enabled and self.state == "RUN" and not self.lower and self.elapsed >= self.settings.delay and self.feed_elapsed < self.settings.feed

    @property
    def angle(self):
        phase = self.paused_state if self.state == "PAUSED" else self.state
        if phase == "SEEK":
            duration = self.settings.revolution / 2 if self.settings.mode == "AUTO" else self.settings.timeout
            return math.pi * min(1, self.elapsed / duration)
        if phase == "RUN":
            return (math.pi + math.tau * self.elapsed / self.settings.revolution) % math.tau
        return math.pi if phase in ("HOLD", "COMPLETE") else 0

    def _hold(self):
        self.state, self.elapsed, self.armed = "HOLD", 0, False
        self.lower = True
        self.lower_held = 0
        self.repeat_remaining = self.settings.hold + self.settings.switch_guard

    def advance(self, milliseconds, lower=False):
        if isinstance(milliseconds, bool) or not isinstance(milliseconds, int) or milliseconds < 0:
            raise ValueError("Elapsed time must be non-negative whole milliseconds.")
        if self.settings.mode == "SWITCH":
            if self.state == "PAUSED" and self.lower != bool(lower):
                self.fault("POSITION_CHANGED")
            self.lower = bool(lower)
            if not lower:
                self.armed = True
                self.lower_held = 0
            elif self.armed and self.repeat_remaining and self.state in ("HOLD", "RUN"):
                self.ignored_switch += 1
                self.armed = False
            elif self.armed and self.state in ("SEEK", "RUN"):
                if self.state == "RUN" and self.settings.feed_enabled and self.feed_elapsed < self.settings.feed:
                    self.fault("FEED_WINDOW")
                else:
                    self._hold()
        if self.state not in ("SEEK", "HOLD", "RUN"):
            return
        while milliseconds > 0 and self.state in ("SEEK", "HOLD", "RUN"):
            s = self.settings
            limit = s.hold if self.state == "HOLD" else (s.revolution // 2 if self.state == "SEEK" else s.revolution)
            if self.settings.mode == "SWITCH" and self.state != "HOLD":
                limit = s.timeout
            boundaries = [limit]
            if self.state == "RUN":
                if s.delay > self.elapsed:boundaries.append(s.delay)
                if self.feed_on:boundaries.append(self.elapsed+s.feed-self.feed_elapsed)
                if self.settings.mode == "SWITCH" and self.lower and self.lower_held < 1000:
                    boundaries.append(self.elapsed+1000-self.lower_held)
            step = min(milliseconds, min(boundaries)-self.elapsed)
            if self.feed_on:
                self.feed_elapsed += step
            if self.state == "RUN" and self.lower:self.lower_held += step
            self.repeat_remaining = max(0, self.repeat_remaining-step)
            self.elapsed += step
            self.total += step
            milliseconds -= step
            if self.settings.mode == "SWITCH" and self.state == "RUN" and self.lower and self.lower_held >= 1000:
                self.fault("SWITCH_STUCK")
                break
            if self.elapsed >= limit:
                if self.state == "HOLD":
                    if self.primed:
                        self.completed += 1
                    self.primed = True
                    if self.completed >= s.target:
                        self.state = "COMPLETE"
                    else:
                        self.state, self.elapsed, self.feed_elapsed = "RUN", 0, 0
                        self.lower_held = 0
                elif self.settings.mode == "SWITCH":
                    self.fault("LOWER_TIMEOUT")
                else:
                    self._hold()
            if self.settings.mode == "AUTO":
                self.lower = self.state in ("HOLD", "COMPLETE") or (self.state == "RUN" and self.elapsed < 50)

    def snapshot(self):
        return dict(proto=1, outputs=0, state=self.state, mode=self.settings.mode,
                    elapsed=self.elapsed, feed_elapsed=self.feed_elapsed,
                    completed=self.completed, target=self.settings.target,
                    lower=int(self.lower), feed=int(self.feed_on), crank=int(self.crank_on),
                    fault=self.error, total=self.total, angle=round(math.degrees(self.angle)),
                    switch_guard=self.settings.switch_guard,ignored_switch=self.ignored_switch)
