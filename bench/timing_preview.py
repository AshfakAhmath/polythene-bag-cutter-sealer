"""Local timing estimates and animation. This module never sends motor commands."""
from dataclasses import dataclass, replace
import math
import time
import tkinter as tk
from tkinter import ttk

from bench.engine import Engine
from bench.view import draw_machine


@dataclass(frozen=True)
class TimingReference:
    # Example geometry only. Replace these with measurements at one crank PWM.
    speed: int = 50
    rotation: float = 4.0
    opens: float = 1.0
    closes: float = 3.0

    def validate(self):
        if isinstance(self.speed, bool) or not isinstance(self.speed, int) or not 1 <= self.speed <= 100:
            raise ValueError("Reference crank speed must be a whole percentage 1–100.")
        if not all(math.isfinite(x) for x in (self.rotation, self.opens, self.closes)):
            raise ValueError("Reference times must be finite numbers.")
        if not 1 <= self.rotation <= 60 or not 0 <= self.opens < self.closes < self.rotation:
            raise ValueError("Use 0 <= head clears < head returns < rotation (1–60 s).")

    def estimate(self, speed):
        self.validate()
        if isinstance(speed, bool) or not isinstance(speed, int) or not 1 <= speed <= 100:
            raise ValueError("Crank speed must be a whole percentage 1–100.")
        scale = self.speed / speed
        return TimingEstimate(self.rotation * scale, self.opens * scale, self.closes * scale)


@dataclass(frozen=True)
class TimingEstimate:
    rotation: float
    opens: float
    closes: float

    def maximum_feed(self, delay):
        return max(0.0, self.closes - max(delay, self.opens))

    def assessment(self, settings):
        if not settings.feed_enabled:
            return "Feed disabled in dashboard."
        start, end = settings.delay / 1000, (settings.delay + settings.feed) / 1000
        if end > self.rotation:
            return "Feed reaches next lower click: preview will stop with FEED_WINDOW."
        if start < self.opens:
            return "Feed starts before the assumed head-clear time. Increase delay."
        if end > self.closes:
            return "Feed overlaps the assumed returning head. Shorten feed or slow crank."
        return "Fits the assumed clear window; verify actual head clearance."


class TimingPlayback:
    """Drive the existing SWITCH engine using a synthetic periodic lower click."""
    def __init__(self, settings, reference):
        self.estimate = reference.estimate(settings.crank_speed)
        rotation = round(self.estimate.rotation * 1000)
        if not 1000 <= rotation <= 60000:
            raise ValueError("Estimated rotation must be 1–60 s for this preview.")
        self.settings = replace(settings, mode="SWITCH", revolution=rotation,
                                timeout=max(settings.timeout, rotation + 1000))
        self.settings.validate()
        self.engine = Engine(self.settings)
        self.engine.start(True)
        self.last_angle = math.pi

    def advance(self, milliseconds):
        if milliseconds < 0:
            raise ValueError("Elapsed time cannot be negative.")
        engine = self.engine
        while milliseconds > 0 and engine.state in ("HOLD", "RUN"):
            holding = engine.state == "HOLD"
            boundary = self.settings.hold if holding else self.settings.revolution
            step = min(milliseconds, boundary - engine.elapsed)
            engine.advance(step, lower=holding)
            milliseconds -= step
            if not holding and engine.state == "RUN" and engine.elapsed >= boundary:
                engine.advance(0, lower=True)
            if engine.state in ("HOLD", "RUN", "COMPLETE"):
                self.last_angle = engine.angle

    def snapshot(self):
        result = self.engine.snapshot()
        if self.engine.state == "ERROR":
            # Preserve the last moving pose rather than jump to the top on fault.
            result["angle"] = round(math.degrees(self.last_angle))
        return result


class TimingPreview:
    def __init__(self, parent, get_settings):
        self.get_settings = get_settings
        self.playback = None
        self.timer = None
        self.last = time.monotonic()
        self.window = tk.Toplevel(parent)
        self.window.title("Timing preview — NO motor commands")
        width = min(1040, max(400, parent.winfo_screenwidth() - 60))
        height = min(850, max(350, parent.winfo_screenheight() - 120))
        self.window.geometry(f"{width}x{height}")
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        shell = ttk.Frame(self.window, padding=10)
        shell.pack(fill="both", expand=True)
        shell.rowconfigure(0, weight=1)
        shell.columnconfigure(0, weight=1)
        scroll_canvas = tk.Canvas(shell, highlightthickness=0)
        scroll_canvas.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(shell, orient="vertical", command=scroll_canvas.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        scroll_canvas.configure(yscrollcommand=scroll.set)
        body = ttk.Frame(scroll_canvas)
        body_id = scroll_canvas.create_window(0, 0, window=body, anchor="nw")
        body.bind("<Configure>", lambda event: scroll_canvas.configure(scrollregion=scroll_canvas.bbox("all")))
        scroll_canvas.bind("<Configure>", lambda event: scroll_canvas.itemconfigure(body_id, width=event.width))
        labels = []
        def label(text="", **kwargs):
            widget = ttk.Label(body, text=text, wraplength=850, **kwargs)
            widget.pack(anchor="w", fill="x", pady=4)
            labels.append(widget)
            return widget
        body.bind("<Configure>", lambda event: [x.configure(wraplength=max(250, event.width - 20)) for x in labels], add="+")
        label("SPEED + FEED TIMING PREVIEW", font=("Segoe UI", 15, "bold"))
        label("Timing baseline: 70% crank, 4.4 s click-to-click with 2 s hold = 2.4 s movement. "
              "Head-clear times below are EXAMPLE assumptions, not measured clearance. "
              "All reference times start at crank restart, after the hold. Other speeds use an approximate inverse-PWM estimate; "
              "actual RPM/clearance can differ. This window cannot start or configure Arduino motors.", foreground="#a33120")
        reference = ttk.LabelFrame(body, text="Movement baseline + assumed clearance times", padding=8)
        reference.pack(fill="x", pady=5)
        self.variables = {}
        for index, (key, title, value) in enumerate((
            ("speed", "Reference crank PWM (%)", "70"),
            ("rotation", "Restart → next lower click (s)", "2.4"),
            ("opens", "Head clears film at (s) — assumed", "0.6"),
            ("closes", "Head returns at (s) — assumed", "1.8"),
        )):
            group = ttk.Frame(reference, padding=5)
            group.grid(row=index // 2, column=index % 2, sticky="ew")
            reference.columnconfigure(index % 2, weight=1)
            ttk.Label(group, text=title).pack(anchor="w")
            self.variables[key] = tk.StringVar(value=value)
            ttk.Entry(group, textvariable=self.variables[key]).pack(fill="x", pady=3)
        self.summary = label()
        self.result = label()
        self.table = ttk.Treeview(body, columns=("speed", "rotation", "window", "feed"), show="headings", height=5)
        for key, title in (("speed", "Crank PWM"), ("rotation", "Est. rotation"),
                           ("window", "Est. clear window"), ("feed", "Window width / max feed*")):
            self.table.heading(key, text=title)
            self.table.column(key, width=160, stretch=True)
        self.table.pack(fill="x", pady=4)
        label("*Max feed assumes delay = head-clear start, with ZERO extra margin. "
              "A longer chosen delay reduces this allowance. These estimates do not prove clearance.")
        self.canvas = tk.Canvas(body, bg="#102638", height=310, highlightthickness=0)
        self.canvas.pack(fill="x", pady=5)
        self.timeline = tk.Canvas(body, bg="#f0f2f4", height=85, highlightthickness=0)
        self.timeline.pack(fill="x", pady=4)
        self.state_label = label()
        controls = ttk.Frame(shell)
        controls.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        ttk.Button(controls, text="Read dashboard + preview", command=self.start).pack(side="left")
        ttk.Button(controls, text="Stop preview", command=self.stop).pack(side="left", padx=8)
        self.message = ttk.Label(controls, wraplength=440)
        self.message.pack(side="left", fill="x", expand=True)
        self.start()
        self.timer = self.window.after(25, self.tick)

    def start(self):
        try:
            reference = TimingReference(speed=int(self.variables["speed"].get()),
                                        **{key: float(self.variables[key].get()) for key in ("rotation", "opens", "closes")})
            settings = self.get_settings()
            playback = TimingPlayback(settings, reference)
            self.playback = playback
            estimate = playback.estimate
            self.summary.configure(text=f"Dashboard: hold {settings.hold/1000:g} s | crank {settings.crank_speed}% | "
                                   f"feed {settings.feed_speed}% | delay {settings.delay/1000:g} s | feed {settings.feed/1000:g} s. "
                                   f"Estimated movement {estimate.rotation:.2f} s + hold {settings.hold/1000:g} s "
                                   f"= {estimate.rotation+settings.hold/1000:.2f} s click-to-click. Chosen delay leaves "
                                   f"{estimate.maximum_feed(settings.delay/1000):.2f} s before assumed head return.")
            self.result.configure(text=estimate.assessment(settings), foreground="#a33120")
            self.table.delete(*self.table.get_children())
            for speed in sorted({25, 50, 65, 80, 100, settings.crank_speed}):
                row = reference.estimate(speed)
                self.table.insert("", "end", values=(f"{speed}%", f"{row.rotation:.2f} s",
                                  f"{row.opens:.2f} – {row.closes:.2f} s", f"{row.closes-row.opens:.2f} s"))
            self.last = time.monotonic()
            self.message.configure(text="Preview only — no motor commands.", foreground="#20394b")
            self.draw()
        except (ValueError, OverflowError, TypeError) as error:
            self.stop()
            self.message.configure(text=str(error), foreground="#a33120")

    def stop(self):
        if self.playback:
            self.playback.engine.stop()
            self.draw()

    def draw(self):
        if not self.playback:
            return
        playback = self.playback
        settings, estimate = playback.settings, playback.estimate
        status = playback.snapshot()
        draw_machine(self.canvas, status, settings)
        self.state_label.configure(text=f"PREVIEW {status['state']} | movement {status['elapsed']/1000:.2f} s | "
                                   f"feed delivered {status['feed_elapsed']/1000:.2f} s | cycles {status['completed']}/{status['target']}"
                                   + (f" | {status['fault']}" if status['fault'] != "NONE" else ""))
        canvas = self.timeline
        canvas.delete("all")
        width = max(500, canvas.winfo_width())
        start, end = settings.delay/1000, (settings.delay+settings.feed)/1000
        extent = max(estimate.rotation, end) * 1.08
        def x(seconds):
            return 130 + seconds/extent*(width-150)
        for title, y in (("Assumed clear", 18), ("Feed command", 48)):
            canvas.create_text(8, y+7, text=title, anchor="w")
        canvas.create_rectangle(x(estimate.opens), 18, x(estimate.closes), 32, fill="#98d9c3", outline="")
        if settings.feed_enabled:
            canvas.create_rectangle(x(start), 48, x(end), 62, fill="#e9ae62", outline="")
        canvas.create_line(x(estimate.rotation), 8, x(estimate.rotation), 65, fill="#b03025", dash=(4, 3))
        canvas.create_text(x(estimate.rotation), 75, text=f"Next click {estimate.rotation:.2f}s")
        if status["state"] == "RUN":
            canvas.create_line(x(status["elapsed"]/1000), 5, x(status["elapsed"]/1000), 65, fill="#20394b", width=2)

    def tick(self):
        now = time.monotonic()
        if self.playback:
            self.playback.advance(max(0, round((now-self.last)*1000)))
            self.draw()
        self.last = now
        self.timer = self.window.after(25, self.tick)

    def close(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        self.window.destroy()
