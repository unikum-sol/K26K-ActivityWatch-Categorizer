"""Joyful UI building blocks for Tkinter: palette, easing, animated widgets and confetti.

Design follows the ten "aesthetics of joy" (energy, abundance, freedom, harmony, play, surprise,
transcendence, magic, celebration, renewal): bright saturated colors on a light, airy background,
round shapes everywhere, springy motion, small surprises and a real celebration when work is done.
All motion respects `Motion.enabled` (setting + Windows "show animations"). Animations reward what
the user did (ticking, writing); they never push anyone to write unreviewed suggestions.
"""

import colorsys
import math
import random
import sys
import time
import tkinter as tk
from tkinter import font as tkfont

# ---------------------------------------------------------------- palette
BG = "#FFF8F0"             # warm cream: light, airy
SURFACE = "#FFFFFF"
SURFACE_HOVER = "#F7F3FF"  # pale lilac (must not look like the warning tint)
LINE = "#EFE3D6"
TEXT = "#2B2D42"
MUTED = "#686B82"          # >= 4.5:1 on BG and SURFACE
PRIMARY = "#FF5C8A"        # playful coral-pink, only for Scan and Write
PRIMARY_HOVER = "#FF7BA1"
GOOD = "#2FB36B"
WARN = "#B35C00"           # readable orange-brown (>= 4.5:1 on white)
WARN_LINE = "#F2B266"
DIM = "#E6DCD2"            # "still uncategorized" in the ring
# distinct hues for categories (no two blues or greens that look alike)
CAT_PALETTE = ["#3F8CFF", "#2FB36B", "#FF8A00", "#E2445C", "#8E6CEF", "#14B8A6", "#E8A600", "#C2459C",
               "#7A8B2E", "#8D6E63"]
CONFETTI = ["#FF5C8A", "#FFC93C", "#2FB36B", "#3F8CFF", "#8E6CEF", "#14B8A6", "#FF8A00"]
CONF_COLORS = {"high": GOOD, "medium": "#C99400", "low": "#D9534F", "none": DIM}
CONF_DOTS = {"high": 3, "medium": 2, "low": 1, "none": 0}

WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"

FONT = "Segoe UI"
FONT_BOLD = "Segoe UI Semibold"
FONT_BLACK = "Segoe UI Black"
MONO = "Consolas"
_families = {}


def _system_family(kind: str) -> str:
    """The desktop's own UI (or monospace) font on macOS / Linux, looked up once."""
    if kind not in _families:
        family = "Helvetica"
        try:
            named = "TkFixedFont" if kind == "mono" else "TkDefaultFont"
            family = tkfont.nametofont(named).actual("family")
            if kind == "ui" and not MAC:  # Linux: prefer a modern sans if installed
                have = set(tkfont.families())
                family = next((f for f in ("Inter", "Cantarell", "Ubuntu", "Noto Sans", "DejaVu Sans")
                               if f in have), family)
        except (tk.TclError, RuntimeError):
            pass
        _families[kind] = family
    return _families[kind]


def ft(family, size):
    """Font tuple. Windows: the Segoe UI weights as designed. macOS / Linux: the system font, bold for the
    semibold and black weights."""
    if WIN:
        return (family, size)
    if MAC:  # Tk on macOS draws 1 pt as 1 px; the layout is made for 96 dpi like Windows and Linux
        size = round(size * 96 / 72)
    if family == MONO:
        return (_system_family("mono"), size)
    return (_system_family("ui"), size, "bold" if family in (FONT_BOLD, FONT_BLACK) else "normal")


def _rgb(c):
    c = c.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def mix(c1: str, c2: str, t: float) -> str:
    a, b = _rgb(c1), _rgb(c2)
    t = max(0.0, min(1.0, t))
    return "#%02x%02x%02x" % tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _hue_sat(c):
    r, g, b = (x / 255 for x in _rgb(c))
    h, s, _v = colorsys.rgb_to_hsv(r, g, b)
    return h, s


def _hue_dist(a, b):
    d = abs(a - b)
    return min(d, 1 - d)


class CategoryColors:
    """Stable, distinct color per top-level category.

    Takes the hue of the category's own ActivityWatch color (so 'Work' stays green like in the web UI)
    and maps it to the closest still unused palette color; categories without a color get the next free one."""

    def __init__(self):
        self.map = {}

    def update(self, classes, extra_names=()):
        own = {}
        names = []
        for c in classes or []:
            name = c.get("name") or []
            if not name:
                continue
            names.append(name[0])
            color = (c.get("data") or {}).get("color")
            if len(name) == 1 and isinstance(color, str) and color.startswith("#"):
                try:
                    own[name[0].lower()] = _hue_sat(color)
                except ValueError:
                    pass
        names += [n for n in extra_names if n]
        self.map = {}
        free = list(CAT_PALETTE)
        unique = sorted({n.lower(): n for n in names}.values(), key=lambda n: (n.lower() not in own, n.lower()))
        for n in unique:
            key = n.lower()
            if not free:
                free = list(CAT_PALETTE)
            if key in own and own[key][1] > 0.15:  # a real hue, not grey/black/white
                best = min(free, key=lambda p: _hue_dist(_hue_sat(p)[0], own[key][0]))
            else:
                best = free[0]
            free.remove(best)
            self.map[key] = best

    def __call__(self, path) -> str:
        if not path:
            return DIM
        key = str(path[0]).lower()
        if key not in self.map:
            used = set(self.map.values())
            self.map[key] = next((p for p in CAT_PALETTE if p not in used), CAT_PALETTE[len(self.map) % 10])
        return self.map[key]


# ---------------------------------------------------------------- easing
def ease_out_cubic(t):
    return 1 - (1 - t) ** 3


def ease_out_back(t, s=1.70158):
    t -= 1
    return t * t * ((s + 1) * t + s) + 1


def ease_in_out(t):
    return 0.5 - math.cos(math.pi * t) / 2


def system_animations_enabled() -> bool:
    """Windows setting 'Show animations in Windows' (SPI_GETCLIENTAREAANIMATION)."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        val = ctypes.c_bool(True)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(val), 0)
        return bool(val.value)
    except Exception:
        return True


def alive(widget) -> bool:
    try:
        return bool(widget.winfo_exists())
    except tk.TclError:
        return False


class Motion:
    """Global switch + tiny tween engine. All running tweens share ONE frame clock (one after() loop
    for the whole app), so every frame steps all animations together and Tk repaints once.

    Each entry keeps its Motion object alive, so the (id(owner), key) pair stays unique while it runs."""
    enabled = True
    FRAME_MS = 16
    _active = {}      # (id(owner), key) -> [start, duration_s, step, done, easing, owner]
    _job = None
    _root = None

    def __init__(self, widget):
        self.w = widget

    def tween(self, key, duration_ms, step, done=None, easing=ease_out_cubic):
        self.cancel(key)
        if not Motion.enabled or duration_ms <= 0:
            try:
                step(1.0)
            except tk.TclError:
                return
            if done:
                done()
            return
        try:
            step(easing(0.0))
        except tk.TclError:
            return
        if Motion._root is None or not alive(Motion._root):
            Motion._root = self.w._root()  # the Tk root, never a dialog that may be destroyed mid-frame
            Motion._job = None
        Motion._active[(id(self), key)] = [None, duration_ms / 1000, step, done, easing, self]
        Motion._schedule()

    def cancel(self, key):
        Motion._active.pop((id(self), key), None)

    @classmethod
    def _schedule(cls, delay=None):
        if cls._job is None and cls._active and cls._root is not None:
            try:
                cls._job = cls._root.after(cls.FRAME_MS if delay is None else delay, cls._frame)
            except tk.TclError:
                cls._job = None

    @classmethod
    def _frame(cls):
        cls._job = None
        begin = time.perf_counter()
        finished = []
        for k, entry in list(cls._active.items()):
            if cls._active.get(k) is not entry:   # cancelled or replaced by an earlier step in this frame
                continue
            start, dur, step, done, easing, _owner = entry
            if start is None:  # the clock starts with the first frame that is really drawn
                entry[0] = start = begin
            t = min(1.0, (begin - start) / dur)
            try:
                step(easing(t))
            except tk.TclError:                    # widget destroyed meanwhile
                cls._active.pop(k, None)
                continue
            except Exception:                      # a bug in one animation must not freeze all others
                cls._active.pop(k, None)
                import traceback
                traceback.print_exc()
                continue
            if t >= 1.0:
                if cls._active.get(k) is entry:
                    cls._active.pop(k, None)
                if done:
                    finished.append(done)
        for done in finished:
            try:
                done()
            except Exception:
                import traceback
                traceback.print_exc()
        # a done() above may already have scheduled the next frame - never run two loops
        spent = (time.perf_counter() - begin) * 1000
        cls._schedule(max(1, int(cls.FRAME_MS - spent)))


def rounded_rect(cv, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
           x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def star(cv, cx, cy, r, angle=0.0, **kw):
    """Four-point sparkle star (drawn, because emoji glyphs render poorly in Tk)."""
    pts = []
    for i in range(8):
        rr = r if i % 2 == 0 else r * 0.38
        a = angle + i * math.pi / 4 - math.pi / 2
        pts += [cx + math.cos(a) * rr, cy + math.sin(a) * rr]
    return cv.create_polygon(pts, **kw)


# ---------------------------------------------------------------- pill button
class PillButton(tk.Canvas):
    """Round, springy button: grows on hover, squishes on press, bounces back. Keyboard: Tab, Enter, Space.

    kind: primary (pink, main actions), secondary (white), dark (active segment). icon: star, dot, ring."""

    def __init__(self, master, text, command=None, kind="primary", size="normal", bg=BG, icon=None, **kw):
        self.kind, self.command, self._text, self.icon = kind, command, text, icon
        self.font = tkfont.Font(font=ft(FONT_BOLD, 13 if size == "big" else 10))
        self.h = 50 if size == "big" else 34
        self.padx = 28 if size == "big" else 16
        super().__init__(master, height=self.h + 8, highlightthickness=0, bd=0, bg=bg, cursor="hand2",
                         takefocus=1, **kw)
        self.motion = Motion(self)
        self.scale = 1.0
        self.spin = 0.0
        self.hover = False
        self.focused = False
        self.disabled = False
        self._last_fire = 0.0
        self._resize()
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<FocusIn>", lambda e: self._focus(True))
        self.bind("<FocusOut>", lambda e: self._focus(False))
        self.bind("<Return>", lambda e: self.invoke())
        self.bind("<space>", lambda e: self.invoke())

    def _icon_w(self):
        return (self.h * 0.42 + 8) if self.icon else 0

    def _colors(self):
        if self.disabled:
            return "#EDE4DA", "#8F8880", ""
        if self.kind == "primary":
            return (PRIMARY_HOVER if self.hover else PRIMARY), "#FFFFFF", ""
        if self.kind == "dark":
            return (mix(TEXT, "#FFFFFF", 0.12) if self.hover else TEXT), "#FFFFFF", ""
        return (SURFACE_HOVER if self.hover else SURFACE), TEXT, LINE

    def _resize(self):
        self.w = self.font.measure(self._text) + 2 * self.padx + self._icon_w()
        self.configure(width=self.w + 8)
        self.draw()

    def draw(self):
        self.delete("!sparkle")  # keep running sparkle effects
        fill, fg, outline = self._colors()
        cx, cy = (self.w + 8) / 2, (self.h + 8) / 2
        hw, hh = self.w / 2 * self.scale, self.h / 2 * self.scale
        if self.focused:  # own soft focus ring (no dotted system rectangle); still clearly visible
            ring = mix(PRIMARY, BG, 0.45) if self.kind != "dark" else mix(TEXT, BG, 0.4)
            rounded_rect(self, cx - hw - 3, cy - hh - 3, cx + hw + 3, cy + hh + 3, hh + 3, fill="",
                         outline=ring, width=2)
        if self.kind == "primary" and not self.disabled:  # soft shadow = lightness, "lifted"
            rounded_rect(self, cx - hw + 2, cy - hh + 4, cx + hw - 2, cy + hh + 3, hh,
                         fill=mix(PRIMARY, BG, 0.65), outline="")
        rounded_rect(self, cx - hw, cy - hh, cx + hw, cy + hh, hh, fill=fill, outline=outline or fill, width=1)
        iw = self._icon_w()
        left = cx - (self.font.measure(self._text) + iw) / 2
        accent = fg if self.kind != "secondary" else PRIMARY
        if self.disabled:
            accent = fg
        if self.icon == "star":
            r = self.h * 0.21 * self.scale
            star(self, left + r, cy, r, angle=self.spin, fill=accent, outline="")
            if self.hover and not self.disabled:
                star(self, left + r * 2.1, cy - r * 0.9, r * 0.4, angle=-self.spin, fill=accent, outline="")
        elif self.icon in ("dot", "ring"):
            r = 5 * self.scale
            if self.icon == "dot":
                self.create_oval(left + 2, cy - r, left + 2 + 2 * r, cy + r, fill=GOOD, outline="")
            else:
                self.create_oval(left + 2, cy - r, left + 2 + 2 * r, cy + r, outline=MUTED, width=2)
        self.create_text(cx + iw / 2, cy, text=self._text, fill=fg, font=self.font)
        self.tag_raise("sparkle")

    def set_text(self, text, icon="keep"):
        changed = text != self._text
        if icon != "keep" and icon != self.icon:
            self.icon = icon
            changed = True
        if changed:
            self._text = text
            self._resize()

    def set_kind(self, kind):
        if kind != self.kind:
            self.kind = kind
            self.draw()

    def set_disabled(self, disabled: bool):
        if disabled != self.disabled:
            self.disabled = disabled
            self.hover = self.hover and not disabled
            self.configure(cursor="arrow" if disabled else "hand2")
            self.draw()

    def _fire(self):
        now = time.perf_counter()
        if self.disabled or not self.command or now - self._last_fire < 0.4:  # no double fire
            return
        self._last_fire = now
        self.after(60, lambda: (not self.disabled) and self.command())

    def invoke(self):
        if self.disabled:
            return
        self._animate_scale(0.93, 80, ease_out_cubic,
                            done=lambda: self._animate_scale(1.04 if self.hover else 1.0, 300))
        self._fire()

    def _focus(self, on):
        self.focused = on
        self.draw()

    def _animate_scale(self, target, ms=180, easing=ease_out_back, done=None):
        start = self.scale

        def step(t):
            self.scale = start + (target - start) * t
            self.draw()
        self.motion.tween("scale", ms, step, done, easing=easing)

    def _set_hover(self, on):
        self.hover = on and not self.disabled
        self._animate_scale(1.04 if self.hover else 1.0)
        if self.hover and self.icon == "star":  # the star twinkles once
            self.motion.tween("spin", 520, lambda t: (setattr(self, "spin", t * math.pi / 2), self.draw()),
                              easing=ease_out_back)

    def _press(self, _e):
        if not self.disabled:
            self._animate_scale(0.93, 90, ease_out_cubic)

    def _release(self, e):
        if self.disabled:
            return
        self._animate_scale(1.04 if self.hover else 1.0, 320)
        if 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._fire()


# ---------------------------------------------------------------- donut
MIN_ARC = 3.0  # degrees; Windows draws a whole circle when an arc's start and end meet in one pixel


class Donut(tk.Canvas):
    """Ring of category shares; grows as more time gets sorted (renewal).

    Each segment tweens from its old to its new share, '+N%' floats up when the sorted share grows, and a
    dashed 'ghost' arc previews what the ticked suggestions would add - before anything is written."""

    UNC = "\0uncategorized"

    def __init__(self, master, size=150, ring=20, bg=BG, label="sorted"):
        super().__init__(master, width=size, height=size + 6, highlightthickness=0, bd=0, bg=bg)
        self.size, self.ring, self.label = size, ring, label
        self.motion = Motion(self)
        self.segments = []       # [(key, color, share)] as currently drawn
        self.percent = None      # number as currently shown
        self.preview = 0.0       # share the ticked suggestions would add
        self.spin = 0.0
        self._spinning = False
        self.draw()

    def set_data(self, segments, uncategorized, animate=True):
        """segments: [(key, color, seconds)]"""
        total = sum(s for _, _, s in segments) + uncategorized
        if total <= 0:
            self.segments, self.percent = [], None
            self.draw()
            return
        new = [(k, c, s / total) for k, c, s in segments] + [(self.UNC, DIM, uncategorized / total)]
        new_pct = 100.0 * (total - uncategorized) / total
        if not animate or not Motion.enabled:
            self.segments, self.percent = new, new_pct
            self.draw()
            return
        old = {k: s for k, _, s in self.segments}
        old_pct = self.percent if self.percent is not None else 0.0
        first = not self.segments
        keys = [k for k, _, _ in new] + [k for k, _, _ in self.segments if k not in {n[0] for n in new}]
        colors = {k: c for k, c, _ in self.segments}
        colors.update({k: c for k, c, _ in new})
        target = {k: s for k, _, s in new}

        def step(t):
            self.segments = [(k, colors[k], old.get(k, 0.0) + (target.get(k, 0.0) - old.get(k, 0.0)) * t)
                             for k in keys]
            if first:  # sweep in: only the categorized part grows, the grey rest follows
                self.segments = [(k, c, s if k != self.UNC else target[k] * t) for k, c, s in self.segments]
            self.percent = old_pct + (new_pct - old_pct) * t
            self.draw()
        self.motion.tween("fill", 1400, step, easing=ease_in_out)
        gain = round(new_pct) - round(old_pct)  # the same numbers the ring shows
        if not first and gain >= 1:
            self.float_text(f"+{gain}%")

    def set_preview(self, share):
        share = max(0.0, share)
        if abs(share - self.preview) > 1e-6:
            self.preview = share
            self.draw()

    def float_text(self, text):
        """A small label rises from the ring and fades away (transcendence)."""
        if not Motion.enabled:
            return
        c = self.size / 2
        tid = self.create_text(c, self.ring + 4, text=text, fill=GOOD, font=ft(FONT_BLACK, 13), tags="floating")

        def step(t):
            self.coords(tid, c, self.ring + 4 - 22 * t)
            self.itemconfigure(tid, fill=mix(GOOD, self.cget("bg"), t ** 2))
        self.motion.tween(f"float{tid}", 1700, step, lambda: self.delete(tid), easing=ease_out_cubic)

    def start_spin(self):
        if self._spinning:
            return
        self._spinning = True

        def tick():
            if not self._spinning:
                return
            try:
                self.spin = (self.spin + 6) % 360 if Motion.enabled else 0.0
                self.draw()
                self.after(30 if Motion.enabled else 300, tick)
            except tk.TclError:
                self._spinning = False
        tick()

    def stop_spin(self):
        self._spinning = False
        self.spin = 0.0
        self.draw()

    def draw(self):
        self.delete("ring")
        p = self.ring / 2 + 4
        box = (p, p + 6, self.size - p, self.size - p + 6)
        self.create_oval(*box, outline=mix(DIM, BG, 0.4), width=self.ring, tags="ring")
        start = 90 - self.spin
        unc_start = None
        for key, color, share in self.segments:
            ext = 360 * share
            if key == self.UNC:
                unc_start = start
            if ext - 1.5 >= MIN_ARC:
                self.create_arc(*box, start=start, extent=-(ext - 1.5), style=tk.ARC,
                                outline=color, width=self.ring, tags="ring")
            start -= ext
        show_preview = 360 * self.preview - 1.5 >= MIN_ARC and unc_start is not None and not self._spinning
        if show_preview:  # light, slimmer arc: "this is what your ticks would add"
            self.create_arc(*box, start=unc_start, extent=-(360 * self.preview - 1.5), style=tk.ARC,
                            outline=mix(GOOD, BG, 0.55), width=self.ring - 8, tags="ring")
        if self._spinning and Motion.enabled:  # shimmering highlight while scanning (magic)
            self.create_arc(*box, start=90 - self.spin * 2, extent=-40, style=tk.ARC,
                            outline="#FFFFFF", width=max(4, self.ring // 3), tags="ring")
        c, cy = self.size / 2, self.size / 2 + 6
        txt = "\u2013" if self.percent is None else f"{self.percent:.0f}%"
        self.create_text(c, cy - 9, text=txt, fill=TEXT, font=ft(FONT_BLACK, int(self.size / 6.8)), tags="ring")
        if show_preview and self.percent is not None:
            self.create_text(c, cy + 18, text=f"\u2192 {min(100.0, self.percent + 100 * self.preview):.0f}%",
                             fill="#1E8A50", font=ft(FONT_BOLD, 10), tags="ring")
        else:
            self.create_text(c, cy + 18, text=self.label, fill=MUTED, font=ft(FONT, 9), tags="ring")
        self.tag_raise("floating")


# ---------------------------------------------------------------- shimmer bar
class ShimmerBar(tk.Canvas):
    """Thin rainbow progress bar with a moving shine."""

    def __init__(self, master, bg=BG, height=6):
        super().__init__(master, height=height, highlightthickness=0, bd=0, bg=bg)
        self.value = 0.0
        self.shown = 0.0
        self.phase = 0.0
        self.active = False
        self.motion = Motion(self)
        self.bind("<Configure>", lambda e: self.draw())

    def set(self, value, ms=250):
        start = self.shown
        self.value = max(0.0, min(1.0, value))

        def step(t):
            self.shown = start + (self.value - start) * t
            self.draw()
        self.motion.tween("v", ms, step)

    def start(self):
        if self.active:
            return
        self.active = True

        def tick():
            if not self.active:
                return
            try:
                self.phase = (self.phase + 0.02) % 1.0
                self.draw()
                self.after(30 if Motion.enabled else 500, tick)
            except tk.TclError:
                self.active = False
        tick()

    def stop(self):
        self.active = False
        self.draw()

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), int(self.cget("height"))
        if w <= 2:
            return
        rounded_rect(self, 0, 0, w, h, h / 2, fill=LINE, outline="")
        fw = w * self.shown
        if fw < 2:
            return
        n = len(CONFETTI)
        seg = max(fw / n, 1)
        for i in range(n):
            x1, x2 = i * seg, min((i + 1) * seg, fw)
            if x1 >= fw:
                break
            self.create_rectangle(x1, 0, x2, h, fill=CONFETTI[i], outline="")
        if self.active and Motion.enabled:
            sx = (self.phase * (fw + 80)) - 40
            a, b = max(0, sx), min(fw, sx + 30)
            if MAC:  # no stipple patterns on macOS: lighten each colour band under the glint instead
                for i in range(n):
                    x1, x2 = max(a, i * seg), min(b, (i + 1) * seg, fw)
                    if x2 > x1:
                        self.create_rectangle(x1, 0, x2, h, fill=mix(CONFETTI[i], "#FFFFFF", 0.5), outline="")
            elif b > a:
                self.create_rectangle(a, 0, b, h, fill="#FFFFFF", outline="", stipple="gray50")


# ---------------------------------------------------------------- confetti & sparkles
def confetti(root, count=110, max_seconds=3.0):
    """Confetti burst over the window (celebration), in a transparent overlay that a click dismisses."""
    if not Motion.enabled or count <= 0 or not WIN:  # needs a colour-keyed overlay (Windows only)
        return
    key = "#010203"
    try:
        top = tk.Toplevel(root)
        top.overrideredirect(True)
        top.attributes("-topmost", True)
        top.attributes("-transparentcolor", key)
    except tk.TclError:
        return
    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    top.geometry(f"{w}x{h}+{root.winfo_rootx()}+{root.winfo_rooty()}")
    cv = tk.Canvas(top, width=w, height=h, bg=key, highlightthickness=0, bd=0)
    cv.pack()
    cv.bind("<Button-1>", lambda e: top.destroy())  # never block the window
    parts = []
    for _ in range(count):
        side = random.choice((-1, 1))
        x = w / 2 + side * random.uniform(0, w * 0.15)
        p = {"x": x, "y": h * 0.6, "vx": side * random.uniform(2, 11) + random.uniform(-2, 2),
             "vy": -random.uniform(10, 20), "rot": random.uniform(0, math.pi), "vr": random.uniform(-0.3, 0.3),
             "s": random.uniform(5, 10), "c": random.choice(CONFETTI), "shape": random.choice(("rect", "rect", "dot"))}
        p["id"] = cv.create_polygon(0, 0, 0, 0, 0, 0, fill=p["c"], outline="") if p["shape"] == "rect" \
            else cv.create_oval(0, 0, 0, 0, fill=p["c"], outline="")
        parts.append(p)
    start = last = time.perf_counter()

    def tick():
        nonlocal last
        try:
            now = time.perf_counter()
            k = min(3.0, (now - last) / 0.016)  # physics per elapsed time, not per frame
            last = now
            visible = 0
            for p in parts:
                p["vy"] += 0.45 * k
                p["vx"] *= 0.985 ** k
                p["x"] += p["vx"] * k
                p["y"] += p["vy"] * k
                p["rot"] += p["vr"] * k
                s = p["s"]
                if p["y"] < h + 20:
                    visible += 1
                if p["shape"] == "rect":
                    ca, sa = math.cos(p["rot"]), math.sin(p["rot"]) * 0.6  # flutter
                    pts = []
                    for dx, dy in ((-s, -s / 2), (s, -s / 2), (s, s / 2), (-s, s / 2)):
                        pts += [p["x"] + dx * ca - dy * sa, p["y"] + dx * sa + dy * ca]
                    cv.coords(p["id"], *pts)
                else:
                    cv.coords(p["id"], p["x"] - s / 2, p["y"] - s / 2, p["x"] + s / 2, p["y"] + s / 2)
            if visible == 0 or now - start > max_seconds:
                top.destroy()
                return
            top.after(16, tick)
        except tk.TclError:
            pass
    tick()


def sparkle(cv, x, y, color=None, n=8, radius=22):
    """Small star burst on a canvas (surprise); fades into the canvas background. Items are tagged
    'sparkle' so a widget redraw (delete('!sparkle')) does not erase them."""
    if not Motion.enabled or not alive(cv):
        return
    bg = cv.cget("bg")
    color = color or random.choice(CONFETTI)
    ids = [cv.create_line(x, y, x, y, fill=color, width=2, capstyle=tk.ROUND, tags="sparkle") for _ in range(n)]
    angles = [2 * math.pi * i / n + random.uniform(-0.2, 0.2) for i in range(n)]
    motion = Motion(cv)

    def step(t):
        r1, r2 = radius * 0.35 + radius * 0.6 * t, radius * 0.5 + radius * 0.9 * t
        col = mix(color, bg, t ** 1.5)
        for i, a in zip(ids, angles):
            cv.coords(i, x + math.cos(a) * r1, y + math.sin(a) * r1, x + math.cos(a) * r2, y + math.sin(a) * r2)
            cv.itemconfigure(i, fill=col)

    def done():
        if alive(cv):
            for i in ids:
                cv.delete(i)
    motion.tween(f"sparkle{ids[0]}", 520, step, done)


# ---------------------------------------------------------------- scrollable list
class ScrollList(tk.Frame):
    """Vertical list of widgets; the scrollbar only shows when the content does not fit.
    The owner forwards mouse wheel events to `wheel()` (one global binding instead of one per list)."""

    def __init__(self, master, bg=BG):
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.sb = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview, width=10)
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.win = self.canvas.create_window(0, 0, window=self.inner, anchor="nw")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner.bind("<Configure>", lambda e: self._update())
        self.canvas.bind("<Configure>", lambda e: (self.canvas.itemconfigure(self.win, width=e.width),
                                                   self._update()))

    def _update(self):
        self.canvas.configure(scrollregion=(0, 0, self.inner.winfo_reqwidth(), self.inner.winfo_reqheight()))
        fits = self.inner.winfo_reqheight() <= self.canvas.winfo_height() + 1
        if fits and self.sb.winfo_ismapped():
            self.sb.pack_forget()
            self.canvas.yview_moveto(0)
        elif not fits and not self.sb.winfo_ismapped():
            self.sb.pack(side="right", fill="y", before=self.canvas)

    def wheel(self, e):
        try:
            w = self.winfo_containing(e.x_root, e.y_root)
        except (tk.TclError, KeyError):
            return
        while w is not None:
            if w is self:
                if self.sb.winfo_ismapped():
                    if getattr(e, "num", None) in (4, 5):  # Linux (X11): Button-4 up, Button-5 down
                        step = -2 if e.num == 4 else 2
                    elif MAC:  # macOS: small deltas, one per notch / trackpad step
                        step = -e.delta
                    else:
                        step = int(-e.delta / 120) * 2
                    if step:
                        self.canvas.yview_scroll(step, "units")
                return
            w = getattr(w, "master", None)

    def see(self, widget):
        """Scroll so that `widget` (a child of inner) is visible."""
        self.update_idletasks()
        total = max(1, self.inner.winfo_reqheight())
        top, bottom = widget.winfo_y(), widget.winfo_y() + widget.winfo_height()
        view_top = self.canvas.canvasy(0)
        if top < view_top:
            self.canvas.yview_moveto(top / total)
        elif bottom > view_top + self.canvas.winfo_height():
            self.canvas.yview_moveto((bottom - self.canvas.winfo_height()) / total)

    def clear(self):
        for c in self.inner.winfo_children():
            c.destroy()
        self.canvas.yview_moveto(0)
