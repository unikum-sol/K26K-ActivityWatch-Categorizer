"""Tkinter user interface, designed after the ten aesthetics of joy (see joy.py)."""

import copy
import gc
import math
import os
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk

from . import __version__, claude_engine, dialogs
from . import joy, update_ui, updater
from .aw import AWClient, AWError, add_app_to_category
from .classify import CONF_ORDER, all_category_choices, describe_evidence
from .config import load_config, save_config
from .i18n import LANGUAGES, Translator
from .joy import (BG, CONF_COLORS, CONF_DOTS, FONT, FONT_BLACK, FONT_BOLD, GOOD, MAC, WIN, ft, LINE, MUTED, PRIMARY,
                  SURFACE, SURFACE_HOVER, TEXT, WARN, WARN_LINE, Motion, PillButton, alive, mix, rounded_rect)
from .pipeline import scan, simulate

NEW_CAT = "\u2795 ..."
ANIMATED_CARDS = 15     # only the first cards fly in / out; the rest appear at once (performance)


def asset_path(name: str) -> Path:
    """assets/<name> from the source tree, or from the unpacked .exe bundle."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / name


def icon_path() -> Path:
    return asset_path("icon.ico")


def fmt_time(seconds: float) -> str:
    m = int(round(seconds / 60))
    return f"{m // 60}:{m % 60:02d} h" if m >= 60 else f"{m} min"


def overview(aw, classes, days):
    """Time per top-level category + uncategorized time, for the donut."""
    tops, unc = {}, 0.0
    for cats in aw.category_time_by_app(classes, days).values():
        for cat, secs in cats.items():
            if cat == ("Uncategorized",):
                unc += secs
            else:
                tops[cat[0]] = tops.get(cat[0], 0.0) + secs
    return sorted(tops.items(), key=lambda kv: -kv[1]), unc


def run_overview(cfg, q):
    try:
        aw = AWClient(cfg["aw_url"])
        classes = aw.get_classes()
        q.put(("overview", *overview(aw, classes, int(cfg["days"])), classes))
    except Exception:
        q.put(("overview_failed",))


def run_scan(cfg, engine, q: "queue.Queue", t):
    """Background worker. Sends ('status'|'progress'|'result'|'error', ...) messages."""
    try:
        results, classes, _used, errors = scan(
            cfg, engine, t,
            status=lambda text: q.put(("status", text)),
            progress=lambda i, n: q.put(("progress", i, n)))
        q.put(("result", results, classes, errors))
        try:
            q.put(("overview", *overview(AWClient(cfg["aw_url"]), classes, int(cfg["days"])), classes))
        except Exception:
            pass
    except AWError as e:
        q.put(("error", t("aw_error", err=e)))
    except Exception as e:  # show every other problem instead of dying silently
        q.put(("error", f"{type(e).__name__}: {e}"))


def run_simulation(cfg, chosen, q, t):
    """Background part of 'Write': fresh categories + effect check (two full AW queries)."""
    try:
        aw = AWClient(cfg["aw_url"])
        current = aw.get_classes()
        _, moves = simulate(aw, current, chosen, int(cfg["days"]))
        q.put(("simulated", chosen, moves))
    except AWError as e:
        q.put(("apply_error", t("aw_error", err=e)))
    except Exception as e:
        q.put(("apply_error", f"{type(e).__name__}: {e}"))


def run_update_search(q):
    """Background search for a new version. Silent when it fails (offline, for example): it is asked again later."""
    try:
        q.put(("update", updater.latest_release()))
    except Exception:
        pass


def pre_tick(s) -> bool:
    return (bool(s.get("category")) and CONF_ORDER[s["confidence"]] >= CONF_ORDER["medium"]
            and not s.get("move_risk"))


def fit(fnt, text, width):
    """Shorten text with an ellipsis so it fits into `width` pixels (binary search)."""
    if width <= 10:
        return ""
    if fnt.measure(text) <= width:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if fnt.measure(text[:mid] + "\u2026") <= width:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo] + "\u2026"


# ====================================================================== card
class Card(tk.Canvas):
    """One uncategorized program: round card with check bubble, category chip and confidence dots."""

    H = 72
    BUBBLE_X = 58  # clicks left of this hit the check bubble

    def __init__(self, app, iid, s, delay_ms=None):
        super().__init__(app.list.inner, height=self.H + 8, bg=BG, highlightthickness=0, bd=0, cursor="hand2")
        self.app, self.iid, self.s = app, iid, s
        self.motion = Motion(self)
        self.appear = 1.0
        self.leaving = False
        self._drawn = None       # (fade bucket, y offset) of the last full draw
        self.check_t = 1.0 if s.get("apply") else 0.0
        self.hover = False
        self.f_name = tkfont.Font(font=ft(FONT_BOLD, 11))
        self.f_small = tkfont.Font(font=ft(FONT, 9))
        self.f_chip = tkfont.Font(font=ft(FONT_BOLD, 9))
        self._width = 0
        self.bind("<Configure>", self._on_resize)
        self.bind("<Enter>", lambda e: self._hover(True))
        self.bind("<Leave>", lambda e: self._hover(False))
        self.bind("<Button-1>", self._click)
        self.bind("<Double-Button-1>", self._double)
        if delay_ms is not None and Motion.enabled:
            self.appear = 0.0
            self.after(delay_ms, lambda: self.motion.tween("appear", 420, self._set_appear,
                                                           easing=joy.ease_out_back))

    @property
    def gone(self):
        return self.leaving or self.iid not in self.app.rows

    FADE_STEPS = 6  # colors fade in 6 steps; the slide itself moves every frame (cheap)

    def _yo(self):
        a = max(0.0, min(1.0, self.appear))
        return 4 - (1 - a) * 22 if self.leaving else 4 + (1 - min(self.appear, 1.0)) * 18

    def _set_appear(self, t):
        self.appear = t
        bucket = round(max(0.0, min(1.0, t)) * self.FADE_STEPS)
        if self._drawn and self._drawn[0] == bucket:
            yo = self._yo()
            self.move("!sparkle", 0, yo - self._drawn[1])
            self._drawn = (bucket, yo)
        else:
            self.draw()

    def _hover(self, on):
        self.hover = on and not self.gone
        self.draw()

    def _click(self, e):
        if self.gone:
            return
        self.app.focus_set()  # list keys (arrows, space) work again after using an input field
        add = bool(e.state & 0x0004)  # Ctrl = add to selection
        if e.x < self.BUBBLE_X:
            if not add:
                self.app.select(self.iid)
            if self.s.get("category"):
                self.app.toggle(self.iid)
            else:
                self.app.need_category()
        else:
            self.app.select(self.iid, add=add)

    def _double(self, e):
        if not self.gone and e.x >= self.BUBBLE_X:  # double-click on the bubble must not untick again
            self.app.toggle(self.iid)

    def animate_check(self):
        if not alive(self):
            return
        on = bool(self.s.get("apply"))
        start = self.check_t

        def step(t):
            self.check_t = start + ((1.0 if on else 0.0) - start) * t
            self.draw_bubble()
        self.motion.tween("check", 380 if on else 200, step, easing=joy.ease_out_back if on else joy.ease_out_cubic)
        if on:
            joy.sparkle(self, 32, self.H / 2 + 4, color=GOOD, radius=20)

    def _on_resize(self, e):
        if e.width != self._width:  # a pure height change (collapse) needs no redraw
            self._width = e.width
            self.draw()

    def fade_out(self, done):
        """Phase 1 of leaving: float upwards and fade, in place (cheap: no relayout)."""
        self.leaving = True
        self.motion.tween("leave", 300, lambda t: self._set_appear(1 - t), done, easing=joy.ease_in_out)

    def draw(self):
        self.delete("!sparkle")
        s = self.s
        w = self.winfo_width()
        if w < 50:
            return
        bucket = round(max(0.0, min(1.0, self.appear)) * self.FADE_STEPS)
        a = bucket / self.FADE_STEPS
        fade = lambda c: mix(BG, c, a)  # noqa: E731 - fade in from the background
        yo = self._yo()
        self._drawn = (bucket, yo)
        self._fade = fade
        selected = self.iid in self.app.selected
        risky = bool(s.get("move_risk"))
        fill = SURFACE_HOVER if self.hover else SURFACE
        outline = PRIMARY if selected else (WARN_LINE if risky else LINE)
        rounded_rect(self, 6, yo, w - 6, yo + self.H, 22, fill=fade(fill), outline=fade(outline),
                     width=2 if selected or risky else 1)

        cy = yo + self.H / 2
        has_cat = bool(s.get("category"))
        self.draw_bubble()

        # right side: confidence dots, category chip, warning
        right = w - 24
        n = CONF_DOTS[s["confidence"]]
        col = CONF_COLORS[s["confidence"]]
        for i in range(3):
            x = right - (2 - i) * 13
            if i < n:
                self.create_oval(x - 4, cy - 4, x + 4, cy + 4, fill=fade(col), outline="")
            else:
                self.create_oval(x - 4, cy - 4, x + 4, cy + 4, fill=fade(SURFACE), outline=fade(mix(LINE, MUTED, 0.3)))
        right -= 3 * 13 + 14

        if has_cat:
            base = self.app.colors(s["category"])
            label = fit(self.f_chip, " > ".join(s["category"]), min(260, max(80, w * 0.32)))
            tw = self.f_chip.measure(label)
            x1 = right - tw - 34
            rounded_rect(self, x1, cy - 13, right, cy + 13, 13, fill=fade(mix(base, "#FFFFFF", 0.84)), outline="")
            self.create_oval(x1 + 10, cy - 4, x1 + 18, cy + 4, fill=fade(base), outline="")
            self.create_text(x1 + 24, cy, text=label, anchor="w", fill=fade(mix(base, TEXT, 0.62)), font=self.f_chip)
        else:
            label = self.app.t("no_suggestion")
            tw = self.f_chip.measure(label)
            x1 = right - tw - 24
            rounded_rect(self, x1, cy - 13, right, cy + 13, 13, fill=fade(BG), outline=fade(mix(LINE, MUTED, 0.3)),
                         dash=(3, 3))
            self.create_text(x1 + 12, cy, text=label, anchor="w", fill=fade(MUTED), font=self.f_chip)
        right = x1 - 10
        if risky:
            self.create_text(right - 2, cy - 10, text="\u26a0", anchor="e", fill=fade(WARN), font=ft(FONT_BOLD, 13))

        # name + reason (or the risk, which matters more)
        avail = right - 62 - (24 if risky else 0)
        self.create_text(62, cy - 10, text=fit(self.f_name, s["app"], avail), anchor="w", fill=fade(TEXT),
                         font=self.f_name)
        if risky:
            sub = fmt_time(s["seconds"]) + "  \u00b7  " + self.app.t("moves_warning", m=self.app.num(s["moved"] / 60))
            color = WARN
        else:
            reason = s.get("reason", "") or ""
            if reason == "manual":
                reason = self.app.t("manual")
            sub = fmt_time(s["seconds"]) + ("  \u00b7  " + reason if reason else "")
            color = MUTED
        self.create_text(62, cy + 11, text=fit(self.f_small, sub, right - 62), anchor="w", fill=fade(color),
                         font=self.f_small)
        self.tag_raise("sparkle")

    def draw_bubble(self):
        """Only the check bubble (the tick animation redraws just this, not the whole card)."""
        if not self._drawn:
            return
        self.delete("bubble")
        fade = self._fade
        cx, cy, r = 32, self._drawn[1] + self.H / 2, 12
        has_cat = bool(self.s.get("category"))
        self.create_oval(cx - r, cy - r, cx + r, cy + r, outline=fade(mix(LINE, MUTED, 0.45) if has_cat else LINE),
                         width=2, dash=() if has_cat else (2, 3), tags="bubble")
        ct = self.check_t
        if ct > 0.02:
            rr = r * max(0.0, ct)
            self.create_oval(cx - rr, cy - rr, cx + rr, cy + rr, fill=fade(GOOD), outline="", tags="bubble")
            if ct > 0.5:
                k = min(1.0, (ct - 0.5) * 2)
                pts = [(cx - 6, cy + 0.5), (cx - 1.5, cy + 5), (cx + 6.5, cy - 5)]
                x1, y1 = pts[1][0] + (pts[2][0] - pts[1][0]) * k, pts[1][1] + (pts[2][1] - pts[1][1]) * k
                self.create_line(*pts[0], *pts[1], x1, y1, fill=fade("#FFFFFF"), width=3,
                                 capstyle=tk.ROUND, joinstyle=tk.ROUND, tags="bubble")
        self.tag_raise("sparkle")


# ================================================================ empty state
class EmptyState(tk.Canvas):
    """Friendly illustration when the list is empty: 'ready'/'scanning' (ring) or 'done' (check badge).
    Moves for a few seconds only, then rests (no endless motion)."""

    IDLE_SECONDS = 4.0

    def __init__(self, master):
        super().__init__(master, bg=BG, highlightthickness=0, bd=0, height=320)
        self.mode = None
        self.title = self.sub = ""
        self.t0 = time.perf_counter()
        self.pop = 1.0
        self.motion = Motion(self)
        self._running = False
        self.bind("<Configure>", lambda e: self.draw())

    def show(self, mode, title, sub):
        changed = mode != self.mode
        self.title, self.sub = title, sub
        if changed:
            self.mode = mode
            self.t0 = time.perf_counter()
            if mode == "done":
                self.pop = 0.0
                self.motion.tween("pop", 700, lambda t: (setattr(self, "pop", t), self.draw()),
                                  easing=joy.ease_out_back)
            self.start()
        self.draw()

    def start(self):
        if self._running or not Motion.enabled:
            return
        self._running = True

        def tick():
            try:
                endless = self.mode == "scanning"
                if (not endless and time.perf_counter() - self.t0 > self.IDLE_SECONDS) or not Motion.enabled \
                        or not self.winfo_ismapped():
                    self._running = False
                    self.draw()
                    return
                self.draw()
                self.after(40, tick)
            except tk.TclError:
                self._running = False
        self.after(40, tick)

    def _clock(self):
        if not Motion.enabled:
            return 0.0
        if self.mode == "scanning":
            return time.perf_counter() - self.t0
        return min(time.perf_counter() - self.t0, self.IDLE_SECONDS)

    def draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 50:
            return
        now = self._clock()
        calm = max(0.0, 1 - now / self.IDLE_SECONDS) if self.mode != "scanning" else 1.0  # motion fades out
        bob = math.sin(now * 1.6) * 6 * calm
        mid = h / 2 - 40  # a bit above the centre: a toast at the bottom never covers the text
        cx, cy = w / 2, mid - 40 + bob
        if self.mode == "done":
            r = 46 * self.pop
            self.create_oval(cx - r - 14, cy - r - 14, cx + r + 14, cy + r + 14, fill=mix(GOOD, BG, 0.8), outline="")
            self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=GOOD, outline="")
            if self.pop > 0.4:
                self.create_line(cx - 20, cy + 1, cx - 6, cy + 15, cx + 22, cy - 15, fill="#FFFFFF", width=8,
                                 capstyle=tk.ROUND, joinstyle=tk.ROUND)
            for i in range(6):  # little dots around the badge, they settle when the motion ends
                ang = now * 0.8 + i * math.pi / 3
                x, y = cx + math.cos(ang) * 82, cy + math.sin(ang) * 82 * 0.55
                c = joy.CONFETTI[i % len(joy.CONFETTI)]
                self.create_oval(x - 5, y - 5, x + 5, y + 5, fill=c, outline="")
        else:
            r, ring = 52, 14
            spin = (now * (90 if self.mode == "scanning" else 25)) % 360
            spans = [100, 80, 70, 55]
            start = 90 + spin
            for c, sp in zip(joy.CAT_PALETTE[:4], spans):
                self.create_arc(cx - r, cy - r, cx + r, cy + r, start=start, extent=-(sp - 8), style=tk.ARC,
                                outline=c, width=ring)
                start -= sp
            self.create_arc(cx - r, cy - r, cx + r, cy + r, start=start, extent=-(55 - 8), style=tk.ARC,
                            outline=joy.DIM, width=ring)
            self.create_line(cx, cy, cx - 16, cy - 14, fill=TEXT, width=5, capstyle=tk.ROUND)
            self.create_line(cx, cy, cx + 20, cy - 12, fill=TEXT, width=4, capstyle=tk.ROUND)
            self.create_oval(cx - 5, cy - 5, cx + 5, cy + 5, fill=TEXT, outline="")
        self.create_text(cx, mid + 60, text=self.title, fill=TEXT, font=ft(FONT_BLACK, 15))
        self.create_text(cx, mid + 82, text=self.sub, fill=MUTED, font=ft(FONT, 10), width=min(520, w - 40),
                         anchor="n",
                         justify="center")


# ====================================================================== toast
class Toast:
    """Rounded message that slides up at the bottom right (above the footer) and disappears again."""

    def __init__(self, root):
        self.root = root
        self.cv = None

    def show(self, title, body, color=GOOD, ms=7000, on_click=None):
        self.hide()
        f_t, f_b = tkfont.Font(font=ft(FONT_BOLD, 11)), tkfont.Font(font=ft(FONT, 9))
        lines = body.splitlines()
        w = max([f_t.measure(title)] + [f_b.measure(x) for x in lines]) + 70
        w = min(w, self.root.winfo_width() - 60)
        h = 46 + 17 * len(lines)
        cv = tk.Canvas(self.root, width=w, height=h, bg=BG, highlightthickness=0, bd=0, cursor="hand2")
        self.cv = cv
        rounded_rect(cv, 2, 2, w - 2, h - 2, 18, fill=TEXT, outline="")
        cv.create_oval(18, 18, 34, 34, fill=color, outline="")
        cv.create_text(46, 26, text=title, anchor="w", fill="#FFFFFF", font=f_t)
        for i, line in enumerate(lines):
            cv.create_text(46, 48 + 17 * i, text=fit(f_b, line, w - 60), anchor="w", fill="#D5D8E8", font=f_b)
        cv.bind("<Button-1>", lambda e: (self.hide(), on_click and self.root.after(10, on_click)))
        rh = self.root.winfo_height()
        bottom = rh - 112  # above the footer buttons

        def place(t):
            cv.place(relx=1.0, x=-(28 + 330 + 24), y=bottom - h * t + 30 * (1 - t), anchor="ne")  # over the list
        Motion(cv).tween("in", 450, place, easing=joy.ease_out_back)
        cv.after(ms, lambda: self.hide(cv))

    def hide(self, only=None):
        if self.cv and (only is None or only is self.cv):
            try:
                self.cv.destroy()
            except tk.TclError:
                pass
            self.cv = None


# ======================================================================= app
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.system_anim = joy.system_animations_enabled()
        Motion.enabled = bool(self.cfg.get("animations", True)) and self.system_anim
        self.t = Translator(self.cfg.get("language", "en"))
        self.colors = joy.CategoryColors()
        self.rows = {}         # iid -> suggestion dict (+ "apply")
        self.cards = {}        # iid -> Card
        self.selected = []     # iids
        self.classes = []
        self.state_ = "ready"  # ready | scanning | results | done | written
        self.written = 0
        self.applying = False
        self.entering_until = 0.0
        self.ov = None         # (segments, uncategorized seconds)
        self.searched = False    # found out about updates since the start
        self.updates_open = False
        self.q = queue.Queue()
        self.worker = None
        try:
            if WIN:
                self.iconbitmap(default=str(icon_path()))  # window, taskbar and dialogs
            else:
                self._icon = tk.PhotoImage(file=str(asset_path("icon.png")))
                self.iconphoto(True, self._icon)
        except (tk.TclError, OSError):
            pass  # no icon is no reason not to start
        self.configure(bg=BG)
        self.geometry("1180x780")
        self.minsize(980, 640)
        self.style()
        self.toast = Toast(self)
        self.build_ui()
        for seq in ("<MouseWheel>", "<Button-4>", "<Button-5>"):  # Button-4/5: mouse wheel on Linux
            self.bind_all(seq, lambda e: self.list.wheel(e))
        keys = [("<Up>", lambda e: self.move_selection(-1)), ("<Down>", lambda e: self.move_selection(1)),
                ("<space>", lambda e: self.toggle_selected()), ("<Control-a>", lambda e: self.select_all()),
                ("<Control-Return>", lambda e: self.apply())]
        if MAC:  # the Mac way as well: Cmd+A, Cmd+Return
            keys += [("<Command-a>", lambda e: self.select_all()), ("<Command-Return>", lambda e: self.apply())]
        for seq, fn in keys:
            self.bind(seq, lambda e, fn=fn: None if self.typing(e) else (fn(e) or "break"))
        self.bind("<Escape>", self.escape)
        threading.Thread(target=run_overview, args=(dict(self.cfg), self.q), daemon=True).start()
        self.after(100, self.poll)
        self.after(1500, self.after_update)
        self.after(4000, self.search_updates)  # once the first animations are over
        gc.disable()  # clean_up does it instead
        self.after(5000, self.clean_up)

    def clean_up(self):
        """Python's clean-up of closed cards and dialogs, always in this thread. The automatic one runs in any thread:
        a search thread has to wait for this window to delete their fonts, and if the window is just waiting for that
        thread, both hang."""
        if not Motion._active:  # it takes a moment: not during an animation
            gc.collect()
        self.after(5000, self.clean_up)

    def style(self):
        st = ttk.Style(self)
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        common = dict(fieldbackground=SURFACE, background=SURFACE, foreground=TEXT, bordercolor=LINE,
                      lightcolor=SURFACE, darkcolor=SURFACE, arrowcolor=PRIMARY, padding=5)
        st.configure("Joy.TCombobox", **common)
        st.configure("Joy.TSpinbox", **common)
        st.map("Joy.TCombobox", fieldbackground=[("readonly", SURFACE)], bordercolor=[("focus", PRIMARY)])
        st.map("Joy.TSpinbox", bordercolor=[("focus", PRIMARY)])
        self.option_add("*TCombobox*Listbox.background", SURFACE)
        self.option_add("*TCombobox*Listbox.foreground", TEXT)
        self.option_add("*TCombobox*Listbox.selectBackground", PRIMARY)
        self.option_add("*TCombobox*Listbox.font", ft(FONT, 10))

    def typing(self, e):
        """True when the key belongs to an input field (or Enter/Space to a focused button)."""
        w = self.focus_get()
        if isinstance(w, PillButton):
            return e.keysym in ("space", "Return")
        return isinstance(w, (tk.Entry, ttk.Entry, tk.Text, tk.Spinbox))

    def escape(self, e):
        """Esc in an input field returns to the list; Esc in the list clears the selection."""
        if self.typing(e) or isinstance(self.focus_get(), PillButton):
            self.focus_set()
        else:
            self.clear_selection()
        return "break"

    def num(self, x, digits=1):
        text = f"{x:.{digits}f}"
        return text.replace(".", ",") if self.t.lang == "de" else text

    # ------------------------------------------------------------------ UI
    def label(self, master, text, size=10, color=TEXT, family=FONT, bg=BG, **kw):
        return tk.Label(master, text=text, fg=color, bg=bg, font=ft(family, size), **kw)

    def build_ui(self):
        for w in self.winfo_children():
            w.destroy()
        self.cards = {}
        t = self.t
        self.title(f'{t("title")} {__version__}')

        # header: logo, name, updates, animations, language
        head = self.head = tk.Frame(self, bg=BG)
        head.pack(fill="x", padx=28, pady=(18, 4))
        try:
            self.logo = tk.PhotoImage(file=str(asset_path("icon.png"))).subsample(5)
            tk.Label(head, image=self.logo, bg=BG).pack(side="left", padx=(0, 12))
        except tk.TclError:
            pass
        names = tk.Frame(head, bg=BG)
        names.pack(side="left")
        self.label(names, "K26K ActivityWatch Categorizer", 17, family=FONT_BLACK).pack(anchor="w")
        self.label(names, t("subtitle"), 10, MUTED).pack(anchor="w")

        right = tk.Frame(head, bg=BG)
        right.pack(side="right", padx=(12, 0))
        seg = tk.Frame(right, bg=BG)
        seg.pack(side="right")
        for code in LANGUAGES:  # segmented control: the active language is dark, not pink
            PillButton(seg, code.upper(), command=lambda c=code: self.change_language(c),
                       kind="dark" if code == self.t.lang else "secondary").pack(side="left", padx=1)
        self.anim_btn = PillButton(right, "", command=self.toggle_animations, kind="secondary")
        self.anim_btn.pack(side="right", padx=(0, 14))
        self.update_anim_button()
        self.update_btn = PillButton(right, "", command=self.open_updates, kind="secondary")
        self.update_btn.pack(side="right", padx=(0, 4))
        self.show_update_button()

        # hero: donut, headline + legend + settings, scan button (packed first, so it is never squeezed)
        hero = tk.Frame(self, bg=BG)
        hero.pack(fill="x", padx=28, pady=(10, 0))
        self.donut = joy.Donut(hero, size=150, ring=20, label=t("donut_label"))
        self.donut.pack(side="left", padx=(0, 26))
        self.scan_btn = PillButton(hero, t("scan"), command=self.start_scan, size="big", icon="star")
        self.scan_btn.pack(side="right", padx=(10, 0))
        if self.ov:
            self.donut.set_data(*self.ov_segments(), animate=False)

        mid = tk.Frame(hero, bg=BG)
        mid.pack(side="left", fill="both", expand=True)
        self.headline = self.label(mid, "", 21, family=FONT_BLACK, anchor="w", justify="left", wraplength=560)
        self.headline.pack(anchor="w", pady=(10, 2), fill="x")
        self.legend = tk.Frame(mid, bg=BG)
        self.legend.pack(anchor="w", pady=(0, 12))
        self.fill_legend()

        sets = tk.Frame(mid, bg=BG)
        sets.pack(anchor="w")
        self.label(sets, t("days"), 10, MUTED).pack(side="left")
        self.days_var = tk.StringVar(value=str(self.cfg["days"]))
        ttk.Spinbox(sets, from_=1, to=3650, width=5, textvariable=self.days_var, style="Joy.TSpinbox",
                    font=ft(FONT, 10)).pack(side="left", padx=(6, 18))
        self.label(sets, t("min_minutes"), 10, MUTED).pack(side="left")
        self.min_var = tk.StringVar(value=str(self.cfg["min_minutes"]))
        ttk.Spinbox(sets, from_=0, to=600, increment=0.5, width=5, textvariable=self.min_var, style="Joy.TSpinbox",
                    font=ft(FONT, 10)).pack(side="left", padx=(6, 18))
        self.label(sets, t("engine"), 10, MUTED).pack(side="left")
        self.engine_names = {"web": t("engine_web"), "claude": t("engine_claude")}
        self.engine_var = tk.StringVar(value=self.engine_names.get(self.cfg["engine"], t("engine_web")))
        ttk.Combobox(sets, textvariable=self.engine_var, state="readonly", width=20, style="Joy.TCombobox",
                     values=list(self.engine_names.values()), font=ft(FONT, 10)).pack(side="left", padx=(6, 0))

        prog = tk.Frame(self, bg=BG)
        prog.pack(fill="x", padx=28, pady=(14, 0))
        self.bar = joy.ShimmerBar(prog)
        self.bar.pack(fill="x")
        self.status = self.label(prog, t("ready"), 9, MUTED, anchor="w")
        self.status.pack(fill="x", pady=(4, 0))

        # footer first, so it keeps its place when the window gets small
        foot = tk.Frame(self, bg=BG)
        foot.pack(side="bottom", fill="x", padx=28, pady=(6, 18))
        PillButton(foot, t("select_good"), command=self.select_good, kind="secondary").pack(side="left")
        PillButton(foot, t("select_none"), command=self.select_none, kind="secondary").pack(side="left", padx=6)
        self.count_lbl = self.label(foot, "", 10, MUTED)
        self.count_lbl.pack(side="left", padx=10)
        self.label(foot, t("keys_hint"), 8, MUTED).pack(side="left", padx=(6, 0))
        self.apply_btn = PillButton(foot, t("apply"), command=self.apply, size="big")
        self.apply_btn.pack(side="right")

        # body: card list + side panel
        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=(22, 28), pady=(8, 0))
        side = tk.Frame(body, bg=SURFACE, highlightthickness=1, highlightbackground=LINE, width=330)
        side.pack(side="right", fill="y", padx=(12, 0))
        side.pack_propagate(False)
        self.build_side(side)

        self.listbox_frame = tk.Frame(body, bg=BG)
        self.listbox_frame.pack(side="left", fill="both", expand=True)
        self.list = joy.ScrollList(self.listbox_frame)
        self.empty = EmptyState(self.listbox_frame)

        self.refresh_categories()
        self.fill_cards(animate=False)
        if self.state_ == "scanning":  # language switched during a scan: keep showing it
            self.scan_btn.set_disabled(True)
            self.donut.start_spin()
            self.bar.set(0.05, ms=0)
            self.bar.start()
            self.status.config(text=t("hero_scanning"))
        self.show_details()
        self.update_header()

    def build_side(self, side):
        t = self.t
        pad = dict(padx=20)
        self.side_title = self.label(side, t("details"), 14, family=FONT_BLACK, bg=SURFACE, anchor="w")
        self.side_title.pack(fill="x", pady=(18, 0), **pad)
        self.side_sub = self.label(side, t("pick_one"), 9, MUTED, bg=SURFACE, anchor="w", justify="left",
                                   wraplength=290)
        self.side_sub.pack(fill="x", pady=(2, 14), **pad)

        self.label(side, t("category"), 9, MUTED, bg=SURFACE, anchor="w").pack(fill="x", **pad)
        self.cat_var = tk.StringVar()
        self.cat_box = ttk.Combobox(side, textvariable=self.cat_var, state="readonly", style="Joy.TCombobox",
                                    font=ft(FONT, 10))
        self.cat_box.pack(fill="x", pady=(4, 8), **pad)
        row = tk.Frame(side, bg=SURFACE)
        row.pack(fill="x", **pad)
        PillButton(row, t("set_category"), command=self.set_category, kind="secondary", bg=SURFACE).pack(side="left")
        PillButton(row, t("ignore"), command=self.ignore_selected, kind="secondary", bg=SURFACE).pack(
            side="left", padx=6)

        tk.Frame(side, bg=LINE, height=1).pack(fill="x", pady=16, **pad)
        self.label(side, t("why"), 9, MUTED, bg=SURFACE, anchor="w").pack(fill="x", **pad)
        self.details = tk.Text(side, wrap="word", font=ft(FONT, 9), bg=SURFACE, fg=TEXT, relief="flat", height=8,
                               highlightthickness=0, bd=0, padx=0, pady=4, takefocus=0, spacing1=1, spacing3=3,
                               cursor="arrow")
        box = tk.Frame(side, bg=SURFACE)
        box.pack(fill="both", expand=True, pady=(4, 14), padx=(20, 8))
        self.details_sb = tk.Scrollbar(box, orient="vertical", command=self.details.yview, width=10)
        self.details.configure(yscrollcommand=self._details_scrolled)
        self.details.pack(in_=box, side="left", fill="both", expand=True)
        self.details.lift(box)  # created before its frame: raise it, or the frame would cover it
        self.illustration = tk.Canvas(side, bg=SURFACE, highlightthickness=0, bd=0)
        self.illustration.bind("<Configure>", lambda e: self.draw_illustration())
        self.details.tag_configure("warn", foreground=WARN, font=ft(FONT_BOLD, 9), spacing3=8)
        self.details.tag_configure("hint", foreground=MUTED, spacing3=8)
        self.details.tag_configure("label", foreground=MUTED, font=ft(FONT_BOLD, 8))
        self.details.tag_configure("value", foreground=TEXT, lmargin1=0, spacing3=6)
        self.details.tag_configure("item", foreground=TEXT, lmargin1=10, lmargin2=18)

    def _details_scrolled(self, first, last):
        """Scrollbar for the evidence only when it does not fit (nothing is cut off silently)."""
        self.details_sb.set(first, last)
        fits = float(first) <= 0.0 and float(last) >= 1.0
        if fits and self.details_sb.winfo_manager():
            self.details_sb.pack_forget()
        elif not fits and not self.details_sb.winfo_manager():
            self.details_sb.pack(side="right", fill="y", before=self.details)

    def fit_header(self):
        """The window never gets so narrow that header buttons are cut off (depends on language and font)."""
        self.update_idletasks()
        self.minsize(max(980, self.head.winfo_reqwidth() + 2 * 28), 640)

    def update_anim_button(self):
        if not self.system_anim:
            text, icon = self.t("anim_off_windows"), "ring"
        elif Motion.enabled:
            text, icon = self.t("anim_on"), "dot"
        else:
            text, icon = self.t("anim_off"), "ring"
        self.anim_btn.set_text(text, icon=icon)
        self.after_idle(self.fit_header)

    def toggle_animations(self):
        self.cfg["animations"] = not self.cfg.get("animations", True)
        save_config(self.cfg)
        Motion.enabled = bool(self.cfg["animations"]) and self.system_anim
        self.update_anim_button()
        if Motion.enabled:
            joy.sparkle(self.anim_btn, 22, self.anim_btn.winfo_height() / 2)

    # -------------------------------------------------------------- updates
    def show_update_button(self):
        """The dot says whether the app looks for updates by itself; a new version gets the star."""
        version = self.cfg.get("update_latest")
        if updater.is_newer(version):
            self.update_btn.set_text(self.t("upd_button_new", v=version), icon="star")
        else:
            off = self.cfg.get("update_check") == "never"
            self.update_btn.set_text(self.t("upd_button"), icon="ring" if off else "dot")
        self.after_idle(self.fit_header)

    def search_updates(self):
        """Look for a new version if the chosen interval says so. Asked again every hour while the app is open."""
        if updater.due(self.cfg, starting=not self.searched):
            threading.Thread(target=run_update_search, args=(self.q,), daemon=True).start()
        self.after(3600 * 1000, self.search_updates)

    def update_result(self, release, announce=False):
        """Remember the answer of a search and show it on the button; announce: found in the background, say so."""
        new = updater.is_newer(release.version)
        if new and release.asset is None and updater.blocked() not in ("source", "system"):
            return  # just published, the download for this system is still being built: ask again later
        self.searched = True
        self.cfg["update_last_check"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        self.cfg["update_latest"] = release.version if new else ""
        self.save_quietly()
        self.show_update_button()
        if new and announce and not self.updates_open:
            self.toast.show(self.t("upd_toast", v=release.version), self.t("upd_toast_body"),
                            color=update_ui.COLOR, ms=12000, on_click=self.open_updates)
            joy.sparkle(self.update_btn, 24, self.update_btn.winfo_height() / 2)

    def set_update_interval(self, code):
        self.cfg["update_check"] = code
        self.save_quietly()
        self.show_update_button()

    def save_quietly(self):
        try:
            save_config(self.cfg)
        except OSError:  # a full or write-protected disk must not get in the way here
            pass

    def open_updates(self):
        if self.updates_open:
            return
        if self.applying:
            self.flash_status(self.t("busy_writing"))
            return
        self.toast.hide()
        self.updates_open = True
        try:
            updated = update_ui.show(self)
        finally:
            self.updates_open = False
        if updated:  # the new version has been started
            self.destroy()

    def after_update(self):
        """The first start of a new version: celebrate it, and delete the replaced program."""
        old = updater.updated_from()
        if old:
            self.toast.show(self.t("upd_done_toast", v=__version__), self.t("upd_done_body", old=old))
            joy.confetti(self, count=60)
        threading.Thread(target=updater.remove_leftovers, daemon=True).start()

    def change_language(self, code):
        if code == self.t.lang:
            return
        if self.applying:
            self.flash_status(self.t("busy_writing"))
            return
        self.header_frozen = False
        self.save_inputs()
        self.cfg["language"] = code
        save_config(self.cfg)
        self.t = Translator(code)
        self.toast.hide()
        self.build_ui()

    def refresh_categories(self):
        self.choices = all_category_choices(self.classes, self.cfg.get("concept_map")) if self.classes else []
        for s in self.rows.values():
            if s.get("category") and tuple(s["category"]) not in self.choices:
                self.choices.append(tuple(s["category"]))
        self.cat_box["values"] = [" > ".join(p) for p in self.choices] + [NEW_CAT]
        extra = [n for n, _ in self.ov[0]] if self.ov else []
        extra += [s["category"][0] for s in self.rows.values() if s.get("category")]
        self.colors.update(self.classes, extra)

    # -------------------------------------------------------------- header
    def ov_segments(self):
        segs, unc = self.ov
        return [(name, self.colors((name,)), secs) for name, secs in segs], unc

    def fill_legend(self):
        for w in self.legend.winfo_children():
            w.destroy()
        if not self.ov:
            return
        segs, unc = self.ov
        total = sum(s for _, s in segs) + unc
        if total <= 0:
            return
        items = [(self.colors((n,)), n, s) for n, s in segs[:4]] + [(joy.DIM, self.t("uncategorized"), unc)]
        for color, name, secs in items:
            cv = tk.Canvas(self.legend, width=12, height=12, bg=BG, highlightthickness=0)
            cv.create_oval(2, 2, 11, 11, fill=color, outline="")
            cv.pack(side="left")
            self.label(self.legend, f"{name} {100 * secs / total:.0f}%", 9, MUTED).pack(side="left", padx=(3, 12))

    def update_header(self):
        t, n = self.t, len(self.rows)
        ticked = [s for s in self.rows.values() if s.get("apply") and s.get("category")]
        k = len(ticked)
        entering = time.perf_counter() < self.entering_until
        self.apply_btn.set_text(t("write_n", k=k) if k else t("apply"))
        self.apply_btn.set_disabled(k == 0 or self.state_ == "scanning" or self.applying or entering)
        self.scan_btn.set_disabled(self.state_ == "scanning" or self.applying)
        if getattr(self, "header_frozen", False):
            return  # a write is just finishing: headline, counter and list wait until the cards are gone
        if self.state_ == "scanning":
            text = t("hero_scanning")
        elif self.state_ == "written":
            text = t("hero_written_left", w=self.written, n=n) if n else t("hero_written", n=self.written)
        elif self.state_ == "results" and n:
            text = t("hero_found_one") if n == 1 else t("hero_found", n=n)
        elif self.state_ in ("done", "results"):
            text = t("hero_done")
        else:
            text = t("hero_ready")
        self.headline.config(text=text)
        self.count_lbl.config(text=t("ticked_of", k=k, n=n) if n else "")
        if self.ov:  # ghost arc: what the ticked suggestions would add
            segs, unc = self.ov
            total = sum(s for _, s in segs) + unc
            share = min(unc, sum(s["seconds"] for s in ticked)) / total if total > 0 else 0.0
            self.donut.set_preview(share)
        if n:
            self.empty.pack_forget()
            self.empty.mode = None
            if not self.list.winfo_ismapped():
                self.list.pack(fill="both", expand=True)
        else:
            self.list.pack_forget()
            if not self.empty.winfo_ismapped():
                self.empty.pack(fill="both", expand=True)
            if self.state_ in ("done", "written", "results"):
                self.empty.show("done", t("empty_done_title"), t("empty_done", m=self.num(float(self.cfg["min_minutes"]))))
            elif self.state_ == "scanning":
                self.empty.show("scanning", t("hero_scanning"), t("empty_scanning"))
            else:
                self.empty.show("ready", t("empty_ready_title"), t("empty_ready"))

    # --------------------------------------------------------------- cards
    def fill_cards(self, animate=True):
        self.list.clear()
        self.cards = {}
        self.selected = [i for i in self.selected if i in self.rows]
        last = 0
        items = list(self.rows.items())
        for n, (iid, s) in enumerate(items[:ANIMATED_CARDS]):
            delay = n * 55 if animate else None
            card = Card(self, iid, s, delay_ms=delay)
            card.pack(fill="x")
            self.cards[iid] = card
            if delay is not None:
                last = delay
        self._fill_job = getattr(self, "_fill_job", 0) + 1
        job, rest = self._fill_job, items[ANIMATED_CARDS:]
        if rest:  # after the entrance animation, so the two never compete for frames
            self.after((last + 450) if animate and Motion.enabled else 0, lambda: self._fill_rest(rest, job))
        if animate and self.rows and Motion.enabled:  # Write becomes active once every card is visible
            wait = last + 450
            self.entering_until = time.perf_counter() + wait / 1000
            self.after(wait + 20, self.update_header)

    def _fill_rest(self, items, job, chunk=10):
        """Create the remaining cards in small portions, so a long list never freezes the window."""
        if job != self._fill_job or not items:
            return
        for iid, s in items[:chunk]:
            if iid in self.rows and iid not in self.cards:
                card = Card(self, iid, s)
                card.pack(fill="x")
                self.cards[iid] = card
        self.after(15, lambda: self._fill_rest(items[chunk:], job, chunk))

    def redraw(self, iid):
        card = self.cards.get(iid)
        if card is not None and alive(card):
            card.draw()

    def select(self, iid, add=False):
        if iid not in self.rows:
            return
        old = list(self.selected)
        if add:
            self.selected = [i for i in self.selected if i != iid] if iid in self.selected else self.selected + [iid]
        else:
            self.selected = [iid]
        for i in set(old) | set(self.selected):
            self.redraw(i)
        self.show_details()

    def select_all(self):
        if self.rows:
            self.selected = list(self.rows)
            for i in self.selected:
                self.redraw(i)
            self.show_details()

    def clear_selection(self):
        old, self.selected = self.selected, []
        for i in old:
            self.redraw(i)
        self.show_details()

    def move_selection(self, step):
        ids = list(self.rows)
        if not ids:
            return
        cur = self.selected[-1] if self.selected and self.selected[-1] in self.rows else None
        nxt = ids[0] if cur is None else ids[max(0, min(len(ids) - 1, ids.index(cur) + step))]
        self.select(nxt)
        if nxt in self.cards:
            self.list.see(self.cards[nxt])

    def show_details(self):
        self.details.delete("1.0", "end")
        self.selected = [i for i in self.selected if i in self.rows]
        if not self.selected:
            self.side_title.config(text=self.t("details"))
            self.side_sub.config(text=self.t("pick_one"))
            self.cat_var.set("")
            self.details_illustration(True)
            return
        self.details_illustration(False)
        if len(self.selected) > 1:
            self.side_title.config(text=self.t("n_selected", n=len(self.selected)))
            self.side_sub.config(text=", ".join(self.rows[i]["app"] for i in self.selected)[:200])
            cats = {tuple(self.rows[i].get("category") or ()) for i in self.selected}
            self.cat_var.set(" > ".join(cats.pop()) if len(cats) == 1 else "")
            return
        s = self.rows[self.selected[0]]
        self.side_title.config(text=fit(tkfont.Font(font=ft(FONT_BLACK, 14)), s["app"], 290))
        self.side_sub.config(text=self.t("time_uncat", time=fmt_time(s["seconds"])))
        if s.get("moved"):
            self.details.insert("end", "\u26a0 " + self.t("moves_detail", m=self.num(s["moved"] / 60)) + "\n",
                                "warn")
        if not s.get("category"):
            self.details.insert("end", self.t("choose_category") + "\n", "hint")
        self.insert_evidence(describe_evidence(s))
        self.cat_var.set(" > ".join(s["category"]) if s.get("category") else "")

    LABELS = {"Name": "name", "Company": "company", "Path": "path", "Window titles": "titles",
              "Searched": "searched", "Scores": "scores", "Reason": "reason"}

    def insert_evidence(self, text):
        """'Label: value' lines become a small muted label above the value; empty values are left out."""
        for line in (text or "").splitlines():
            if line.startswith("  - "):
                self.details.insert("end", "\u2022 " + line[4:].strip() + "\n", "item")
                continue
            label, sep, value = line.partition(": ")
            if line.startswith("[") and "]" in line:
                src, rest = line[1:].split("]", 1)
                label, sep, value = src, ": ", rest.strip().lstrip(":").strip()
            if not sep:
                label, value = line.rstrip(":"), ""
                if line.endswith(":"):  # a heading such as 'Window titles:'
                    name = self.t("ev_" + self.LABELS[label]) if label in self.LABELS else label
                    self.details.insert("end", name.upper() + "\n", "label")
                    continue
            if not value.strip():
                continue
            name = self.t("ev_" + self.LABELS[label]) if label in self.LABELS else label
            self.details.insert("end", name.upper() + "\n", "label")
            self.details.insert("end", value.strip() + "\n", "value")

    def details_illustration(self, show=True):
        """Nothing picked: a light sketch of cards plus a caption, instead of white space."""
        if show:
            self.illustration.place(in_=self.details, x=0, y=0, relwidth=1.0, relheight=1.0)
            self.draw_illustration()
        else:
            self.illustration.place_forget()

    def draw_illustration(self):
        cv = self.illustration
        cv.delete("all")
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 60 or h < 60:
            return
        rows = max(1, min(3, int((h - 40) // 40)))
        line = mix(LINE, SURFACE, 0.3)
        for i in range(rows):
            y = 6 + i * 40
            rounded_rect(cv, 2 + i * 6, y, w - 4 - i * 6, y + 32, 14, fill=SURFACE, outline=line)
            cx = 20 + i * 6
            if i == 0:
                cv.create_oval(cx - 8, y + 8, cx + 8, y + 24, fill=mix(GOOD, SURFACE, 0.35), outline="")
                cv.create_line(cx - 4, y + 16, cx - 1, y + 19, cx + 5, y + 12, fill="#FFFFFF", width=2)
            else:
                cv.create_oval(cx - 8, y + 8, cx + 8, y + 24, outline=line, width=2)
            rounded_rect(cv, cx + 16, y + 12, cx + 100 - i * 14, y + 20, 4, fill=mix(LINE, SURFACE, 0.2), outline="")
            color = (joy.CAT_PALETTE[1], joy.CAT_PALETTE[3], joy.CAT_PALETTE[0])[i]
            rounded_rect(cv, w - 70 - i * 6, y + 9, w - 18 - i * 6, y + 23, 7, fill=mix(color, SURFACE, 0.85),
                         outline="")
        cv.create_text(w / 2, 6 + rows * 40 + 10, text="\u2190 " + self.t("pick_card"), fill=MUTED,
                       font=ft(FONT, 9), anchor="n")

    def need_category(self):
        """Bubble of a card without suggestion: guide the user to the category box."""
        self.flash_status(self.t("choose_category"))
        self.cat_box.focus_set()

    def toggle(self, iid):
        s = self.rows.get(iid)
        if not s or not s.get("category") or self.applying:
            return
        s["apply"] = not s.get("apply")
        self.header_frozen = False  # the user acts: show the true state at once
        if iid in self.cards:
            self.cards[iid].animate_check()
        self.update_header()

    def toggle_selected(self):
        sel = [i for i in self.selected if i in self.rows]
        if len(sel) == 1 and not self.rows[sel[0]].get("category"):
            self.need_category()
            return
        if len(sel) == 1:
            self.toggle(sel[0])
            return
        target = not all(self.rows[i].get("apply") for i in sel if self.rows[i].get("category"))
        for iid in sel:  # several cards: all ticked, or (if all were ticked) all unticked
            if self.rows[iid].get("category") and bool(self.rows[iid].get("apply")) != target:
                self.toggle(iid)

    def _set_all(self, rule):
        if self.applying:
            return
        n = 0
        for iid, s in self.rows.items():
            new = rule(s)
            if bool(s.get("apply")) != new:
                s["apply"] = new
                card = self.cards.get(iid)
                if card is None:   # not created yet: it will be drawn with the new state
                    continue
                if n < ANIMATED_CARDS:
                    self.after(n * 30, card.animate_check)  # ripple through the list
                else:
                    card.check_t = 1.0 if new else 0.0
                    card.draw()
                n += 1
        self.update_header()

    def select_good(self):
        self._set_all(pre_tick)

    def select_none(self):
        self._set_all(lambda s: False)

    def set_category(self):
        if self.applying:
            self.flash_status(self.t("busy_writing"))
            return
        sel = [i for i in self.selected if i in self.rows]
        if not sel:
            self.flash_status(self.t("pick_first"))
            return
        value = self.cat_var.get()
        if not value:
            self.flash_status(self.t("choose_category"))
            return
        if value == NEW_CAT:
            value = dialogs.ask_text(self, self.t("dlg_newcat_title"), self.t("dlg_newcat_body"),
                                     ok_text=self.t("dlg_create"), cancel_text=self.t("dlg_cancel"))
            if not value:
                return
        path = [p.strip() for p in value.split(">") if p.strip()]
        if not path:
            return
        for iid in sel:
            s = self.rows[iid]
            was = s.get("apply")
            s.update(category=path, apply=True)
            if s["confidence"] in ("none", "low"):
                s["confidence"] = "high"  # chosen by the user
            s["reason"] = "manual"
            if not was and iid in self.cards:
                self.cards[iid].animate_check()
            self.redraw(iid)
        self.refresh_categories()
        self.show_details()
        self.update_header()
        self.focus_set()

    def ignore_selected(self):
        if self.applying:
            self.flash_status(self.t("busy_writing"))
            return
        sel = [i for i in self.selected if i in self.rows]
        if not sel:
            self.flash_status(self.t("pick_first"))
            return
        ignored = self.cfg.setdefault("ignored_apps", [])
        names = [self.rows[i]["app"] for i in sel]
        for app in names:
            if app not in ignored:
                ignored.append(app)
        save_config(self.cfg)
        cards = []
        for iid in sel:
            card = self.cards.get(iid)
            self.remove_card(iid, animate=False) if card is None else None
            if card is not None:
                self.rows.pop(iid, None)
                self.cards.pop(iid, None)
                self.selected = [i for i in self.selected if i != iid]
                cards.append(card)
        self.leave_cards(cards[:ANIMATED_CARDS])
        for c in cards[ANIMATED_CARDS:]:
            c.destroy()
        self.show_details()
        self.update_header()
        self.flash_status(self.t("ignored", app=", ".join(names)))

    def remove_card(self, iid, animate=True):
        """The row is gone at once; the card floats away (and ignores clicks meanwhile)."""
        self.rows.pop(iid, None)
        self.selected = [i for i in self.selected if i != iid]
        card = self.cards.pop(iid, None)
        if card is None or not alive(card):
            return
        if animate:
            self.leave_cards([card])
        else:
            card.destroy()

    def leave_cards(self, cards, stagger=45, on_done=None):
        """Cards float up and fade one after another, then all gaps close in ONE shared motion
        (one relayout per frame instead of one per card - each card is a native window)."""
        cards = [c for c in cards if alive(c)]
        if not cards or not Motion.enabled:
            for c in cards:
                c.destroy()
            if on_done:
                on_done()
            return
        for c in cards:
            c.leaving = True
        state = {"left": len(cards)}

        def collapse():
            def step(t):
                h = max(1, int((Card.H + 8) * (1 - t)))
                for c in cards:
                    if alive(c):
                        c.configure(height=h)

            def done():
                for c in cards:
                    if alive(c):
                        c.destroy()
                if on_done:
                    on_done()
            self._collapse_no = getattr(self, "_collapse_no", 0) + 1
            Motion(self).tween(f"collapse{self._collapse_no}", 240, step, done, easing=joy.ease_in_out)

        def one_done():
            state["left"] -= 1
            if state["left"] == 0:
                collapse()
        for n, c in enumerate(cards):
            self.after(n * stagger, lambda c=c: c.fade_out(one_done) if alive(c) else one_done())

    def flash_status(self, text):
        self.status.config(text=text, fg=PRIMARY)
        self.after(2200, lambda: alive(self.status) and self.status.config(fg=MUTED))

    # ---------------------------------------------------------------- scan
    def save_inputs(self):
        try:
            self.cfg["days"] = max(1, int(float(self.days_var.get())))
            self.cfg["min_minutes"] = max(0.0, float(self.min_var.get()))
        except ValueError:
            pass
        rev = {v: k for k, v in self.engine_names.items()}
        self.cfg["engine"] = rev.get(self.engine_var.get(), "web")
        save_config(self.cfg)

    def start_scan(self):
        if (self.worker and self.worker.is_alive()) or self.applying:
            self.flash_status(self.t("busy"))
            return
        self.save_inputs()
        engine = self.cfg["engine"]
        if engine == "claude" and not claude_engine.available():
            dialogs.inform(self, "info", self.t("dlg_claude_title"), self.t("dlg_claude_body"), ok_text=self.t("dlg_ok"))
        self.toast.hide()
        self.rows.clear()
        self.selected = []
        self.fill_cards()
        self.show_details()
        self.state_ = "scanning"
        self.donut.start_spin()
        self.bar.set(0.03)
        self.bar.start()
        self.status.config(text=self.t("connecting"), fg=MUTED)
        self.update_header()
        self.worker = threading.Thread(target=run_scan, args=(dict(self.cfg), engine, self.q, self.t), daemon=True)
        self.worker.start()

    def scan_finished(self):
        self.donut.stop_spin()
        self.bar.stop()
        self.bar.set(1.0)
        self.after(2600, lambda: alive(self.bar) and self.state_ != "scanning" and self.bar.set(0.0, ms=700))

    def poll(self):
        try:
            while not updater.replaced:  # after an update this window only waits to be closed
                msg = self.q.get_nowait()
                try:
                    self.handle(msg)
                except Exception as e:  # never stop reading the queue because of one message
                    if not alive(self):
                        return
                    import traceback
                    traceback.print_exc()
                    if msg[0] in ("simulated", "apply_error"):
                        self.applying = False
                        self.config(cursor="")
                        self.update_header()
                    self.status.config(text=f"{type(e).__name__}: {e}")
        except queue.Empty:
            pass
        except tk.TclError:
            if not alive(self):  # the window was closed while a dialog was open
                return
            raise
        finally:
            if alive(self):
                self.after(60, self.poll)

    def handle(self, msg):
        """One queue message from a worker thread (runs on the main thread)."""
        kind = msg[0]
        if kind == "status":
            if self.state_ == "scanning":
                self.status.config(text=msg[1])
        elif kind == "progress":
            if self.state_ == "scanning":
                self.bar.set(max(0.03, msg[1] / max(msg[2], 1)))
        elif kind == "result":
            self.show_results(msg[1], msg[2])
            if msg[3]:
                dialogs.inform(self, "warning", self.t("dlg_scan_warn_title"), details=list(msg[3]),
                               ok_text=self.t("dlg_ok"))
        elif kind == "overview":
            self.ov = (msg[1], msg[2])
            if not self.classes:
                self.classes = msg[3]
            before = dict(self.colors.map)
            self.refresh_categories()
            self._ov_tries = getattr(self, "_ov_tries", 0) + 1
            if self.donut.segments or self.winfo_viewable() or self._ov_tries > 40:  # ~10 s when minimised
                self.after_idle(lambda: self.donut.set_data(*self.ov_segments()))
            else:  # not painted yet: let the user see the first fill from 0 %
                self.after(250, lambda m=msg: self.q.put(m))
                return
            self.fill_legend()
            self.update_header()
            if self.colors.map != before:
                for iid in self.cards:
                    self.redraw(iid)
        elif kind == "update":
            self.update_result(msg[1], announce=True)
        elif kind == "overview_failed":
            if self.state_ == "ready":
                self.status.config(text=self.t("aw_offline"))
        elif kind == "error":
            self.scan_finished()
            self.bar.set(0.0)
            self.state_ = "ready"
            self.update_header()
            self.status.config(text=msg[1].splitlines()[0])
            lines = msg[1].splitlines() or [""]
            dialogs.inform(self, "error", self.t("dlg_error_title"), lines[0],
                           code="\n".join(lines[1:]).strip() or None, ok_text=self.t("dlg_ok"))
        elif kind == "simulated":
            self.confirm_and_write(msg[1], msg[2])
        elif kind == "apply_error":
            self.applying = False
            self.config(cursor="")
            self.status.config(text=self.t("not_written"))
            self.update_header()
            dialogs.inform(self, "error", self.t("dlg_error_title"), self.t("dlg_not_written"), code=msg[1],
                           ok_text=self.t("dlg_ok"))

    def show_results(self, results, classes):
        self.scan_finished()
        self.classes = classes
        self.rows = {}
        for i, s in enumerate(results):
            s["apply"] = pre_tick(s)
            self.rows[f"r{i}"] = s
        self.state_ = "results" if results else "done"
        self.refresh_categories()
        self.fill_cards()
        self.update_header()
        if not results:
            self.status.config(text=self.t("no_uncat"))
            return
        minutes = int(sum(s["seconds"] for s in results) / 60)
        k = sum(1 for s in results if s["apply"])
        self.status.config(text=self.t("scan_done", n=len(results), minutes=minutes, k=k))

    # --------------------------------------------------------------- apply
    def apply(self):
        if self.applying or self.state_ == "scanning" or time.perf_counter() < self.entering_until:
            return
        chosen = [dict(copy.deepcopy(s), _iid=iid) for iid, s in self.rows.items()
                  if s.get("apply") and s.get("category")]  # a snapshot: what is checked is what is written
        if not chosen:
            self.flash_status(self.t("nothing_selected"))
            return
        self.applying = True
        self.config(cursor="watch")
        self.status.config(text=self.t("simulating"), fg=MUTED)
        self.update_header()
        threading.Thread(target=run_simulation, args=(dict(self.cfg), chosen, self.q, self.t), daemon=True).start()

    def confirm_and_write(self, chosen, moves):
        """Main thread: confirmation dialog, then backup + write (two quick requests)."""
        self.config(cursor="")
        chosen = [c for c in chosen if c["_iid"] in self.rows]
        if not chosen:
            self.applying = False
            self.update_header()
            return
        n = len(chosen)
        moved = sum(m["moved"] for m in moves.values())
        details = details_title = None
        if moved >= 60:
            worst = sorted(moves.items(), key=lambda kv: -kv[1]["moved"])[:5]
            details_title = self.t("dlg_moves", m=self.num(moved / 60))
            details = [f"{app}: {self.num(m['moved'] / 60)} min" for app, m in worst]
        def stop(status=None):
            self.applying = False
            if status:
                self.status.config(text=status)
            self.update_header()
        try:
            title = self.t("dlg_write_title_one") if n == 1 else self.t("dlg_write_title", n=n)
            if not dialogs.confirm(self, "write", title, self.t("dlg_write_body"), details=details,
                                   details_title=details_title, tip=self.t("dlg_tip"), ok_icon="star",
                                   ok_text=self.t("dlg_write_ok", n=n), cancel_text=self.t("dlg_cancel")):
                stop(self.t("not_written"))
                return
            aw = AWClient(self.cfg["aw_url"])
            classes = aw.get_classes()
            backup = aw.backup_classes(classes)
            changed = sum(1 for s in chosen if add_app_to_category(classes, s["category"], s["app"]))
            aw.set_classes(classes)
        except AWError as e:
            stop(self.t("not_written"))
            dialogs.inform(self, "error", self.t("dlg_error_title"), self.t("dlg_aw_body", url=self.cfg["aw_url"]),
                           code=str(e), after=self.t("dlg_not_written"), ok_text=self.t("dlg_ok"))
            return
        except Exception as e:  # e.g. the backup file cannot be written
            stop(self.t("not_written"))
            dialogs.inform(self, "error", self.t("dlg_error_title"), self.t("dlg_not_written"),
                           code=f"{type(e).__name__}: {e}", ok_text=self.t("dlg_ok"))
            return
        self.applying = False
        self.config(cursor="")
        self.classes = classes
        self.written = changed
        gone = [c["_iid"] for c in chosen]
        leaving = []
        for iid in gone:  # rows leave at once, the cards float away one after another
            card = self.cards.pop(iid, None)
            self.rows.pop(iid, None)
            self.selected = [i for i in self.selected if i != iid]
            if card is not None:
                if len(leaving) < ANIMATED_CARDS:
                    card.leaving = True
                    leaving.append(card)
                else:
                    card.destroy()
        self.state_ = "written"
        self.header_frozen = True
        self.donut.set_preview(0.0)  # the ghost arc becomes real; it must not point beyond the new value

        def finished():  # headline and counter change once the cards have actually left
            if self.header_frozen:
                self.header_frozen = False
                self.update_header()
        self.after(len(leaving) * 45 + 1500, finished)  # fallback, should the animation be interrupted
        self.leave_cards(leaving, on_done=finished)
        self.refresh_categories()
        self.show_details()
        everything = not self.rows
        joy.confetti(self, count=160 if everything else min(140, 30 + 15 * changed))
        self.toast.show(self.t("written_toast", n=changed), self.t("written_body", backup=Path(backup).name))
        self.status.config(text=self.t("applied", n=changed, backup=backup).splitlines()[0])
        threading.Thread(target=run_overview, args=(dict(self.cfg), self.q), daemon=True).start()



def precise_timer(on: bool):
    """1 ms timer resolution while the window is open (the Windows default of 15.6 ms makes animation
    frames uneven). Released again when the window closes."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        (ctypes.windll.winmm.timeBeginPeriod if on else ctypes.windll.winmm.timeEndPeriod)(1)
    except Exception:
        pass


def main():
    precise_timer(True)
    try:
        App().mainloop()
    finally:
        precise_timer(False)
    for thread in threading.enumerate():  # closed during an update: let it clean up, or finish the exchange
        if isinstance(thread, updater.Job):
            thread.join()
    if updater.replaced:  # skip Python's own shutdown, which may read from the exchanged program file
        os._exit(0)
