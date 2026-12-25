"""Joyful dialogs: round cards that float over a softly dimmed window, instead of the grey system boxes.
On macOS and Linux (no colour-keyed windows there) the same card opens as a small normal window.

confirm(...) -> bool, inform(...) -> None, ask_text(...) -> str | None. All are modal and keyboard friendly
(Enter = main button, Esc = cancel, Tab between buttons)."""
import math
import os
import time
import tkinter as tk

from . import joy
from .joy import (BG, FONT, FONT_BLACK, FONT_BOLD, GOOD, MONO, WIN, ft, LINE, MUTED, PRIMARY, SURFACE, TEXT, WARN, WARN_LINE,
                  Motion, PillButton, alive, mix, rounded_rect, star)

if WIN:
    import ctypes
    from ctypes import wintypes
    _user32 = ctypes.WinDLL("user32")
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindow.argtypes, _user32.GetWindow.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
    _user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + 4 * [ctypes.c_int] + [wintypes.UINT]
    _set_long = getattr(_user32, "SetWindowLongPtrW", _user32.SetWindowLongW)  # the first one: 64 bit only
    _set_long.argtypes, _set_long.restype = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p], ctypes.c_void_p

KEY = "#010203"          # transparent corners of the card
DIM = "#2B2D42"          # backdrop colour (the app's text colour), shown at low opacity
DIM_ALPHA = 0.32
W = 480                  # card width
PAD = 30
BADGES = {  # kind -> (circle colour, symbol)
    "write": (GOOD, "check"),
    "question": (PRIMARY, "?"),
    "new": (PRIMARY, "plus"),
    "warning": ("#E8A600", "!"),
    "error": ("#E2445C", "!"),
    "info": ("#3F8CFF", "i"),
    "update": ("#8E6CEF", "up"),
}


def _keep_above(window, owner):
    """Windows: from now on `window` is always directly in front of `owner`, also after switching apps, minimizing
    or a click on the taskbar. Tk's transient() does not do this for borderless windows. A card that slips behind
    the window cannot be answered, while the window waits for that answer: the app would seem to hang."""
    hwnd, below = int(window.wm_frame(), 16), int(owner.wm_frame(), 16)
    _set_long(hwnd, -8, below)  # GWLP_HWNDPARENT: Windows keeps an owned window above its owner
    above = _user32.GetWindow(below, 3)  # GW_HWNDPREV: what is in front of the owner now, None: nothing
    if above != hwnd:  # not simply to the top: it must not cover another program the user has switched to
        _user32.SetWindowPos(hwnd, above, 0, 0, 0, 0, 0x0213)  # keep size, place, focus and the owner's position


def _in_use():
    """Is the user working in this program right now, not in another one? (Windows only, elsewhere: yes)"""
    if not WIN:
        return True
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(_user32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value == os.getpid()


class _Dialog(tk.Toplevel):
    def __init__(self, app, **content):
        super().__init__(app)
        self.app, self.result, self.closing = app, None, False
        self._opened = float("inf")   # set when shown; confirming is "armed" ARM_SECONDS later
        self._last_key = 0.0
        self.withdraw()
        if app.state() == "iconic":  # a dialog needs the window: bring it back first (no update() here:
            app.deiconify()          # running the event loop mid-construction could start other dialogs)
        self._focus_tries, self._waiting = 0, False
        if WIN:  # borderless round card with transparent corners over a dimmed window; see _keep_above
            self.overrideredirect(True)
            self.configure(bg=KEY)
            self.attributes("-transparentcolor", KEY)
            self.backdrop = self._make_backdrop()
        else:  # macOS / Linux: a normal window (keeps keyboard focus reliable there), no backdrop
            self.transient(app)  # stays above the window
            self.resizable(False, False)
            self.configure(bg=SURFACE)
            self.backdrop = None

        self.cv = tk.Canvas(self, bg=KEY if WIN else SURFACE, highlightthickness=0, bd=0, width=W)
        self.cv.pack()
        self.content = None
        self._fill(**content)
        self.bind("<Return>", self._enter)
        self.bind("<KP_Enter>", lambda e: self._enter(e, keypad=True))
        self.bind("<Escape>", lambda e: self.cancel())
        self.protocol("WM_DELETE_WINDOW", self.cancel)
        self._last_area = None
        self.show()
        if WIN:
            self.after(200, self._follow)

    def _fill(self, kind, title, body="", details=None, details_title=None, tip=None, ok_text="OK",
              cancel_text=None, ok_icon=None, entry=False, code=None, after=None, extra=None):
        """Build the content of the card. extra(frame) adds more widgets above the buttons."""
        if self.content is not None:
            self.content.destroy()
        self.cv.delete("all")
        f = self.content = tk.Frame(self.cv, bg=SURFACE)
        inner = W - 2 * PAD
        if not WIN:
            self.title(title)

        head = tk.Frame(f, bg=SURFACE)
        head.pack(fill="x")
        self.badge = tk.Canvas(head, width=76, height=72, bg=SURFACE, highlightthickness=0, bd=0)
        self.badge.pack(side="left", anchor="n")
        self.kind = kind
        self.pop = 0.0
        self._draw_badge()
        tk.Label(head, text=title, font=ft(FONT_BLACK, 14), fg=TEXT, bg=SURFACE, justify="left", anchor="w",
                 wraplength=inner - 90).pack(side="left", fill="x", expand=True, padx=(10, 0))  # centred on the badge

        if body:
            tk.Label(f, text=self._cap(body), font=ft(FONT, 10), fg=TEXT, bg=SURFACE, justify="left", anchor="w",
                     wraplength=inner).pack(fill="x", pady=(14, 0))
        if code:  # raw technical text (an error message): small, muted, out of the way
            box = self._box(f, mix(LINE, SURFACE, 0.55), LINE)
            box.configure(padx=12, pady=8)
            tk.Label(box, text=self._cap(code, 6), font=ft(MONO, 9), fg=MUTED, bg=box["bg"], justify="left",
                     anchor="w", wraplength=inner - 30).pack(fill="x")
        if after:
            tk.Label(f, text=after, font=ft(FONT, 10), fg=TEXT, bg=SURFACE, justify="left", anchor="w",
                     wraplength=inner).pack(fill="x", pady=(14, 0))
        if details:
            box = self._box(f, mix(WARN_LINE, SURFACE, 0.78), mix(WARN_LINE, SURFACE, 0.35))
            if details_title:
                tk.Label(box, text=details_title, font=ft(FONT_BOLD, 9), fg=WARN, bg=box["bg"], justify="left",
                         anchor="w", wraplength=inner - 32).pack(fill="x")
            for line in details[:10]:
                tk.Label(box, text="\u2022  " + line, font=ft(FONT, 9), fg=TEXT, bg=box["bg"], justify="left",
                         anchor="w", wraplength=inner - 32).pack(fill="x", pady=(3, 0))
            if len(details) > 10:
                tk.Label(box, text=f"\u2026 +{len(details) - 10}", font=ft(FONT, 9), fg=MUTED, bg=box["bg"],
                         anchor="w").pack(fill="x", pady=(3, 0))
        self.entry = None
        if entry:
            wrap = tk.Frame(f, bg=SURFACE, highlightthickness=2, highlightbackground=LINE, highlightcolor=PRIMARY)
            wrap.pack(fill="x", pady=(14, 0))
            self.var = tk.StringVar()
            self.entry = tk.Entry(wrap, textvariable=self.var, font=ft(FONT, 11), relief="flat", bd=0, bg=SURFACE,
                                  fg=TEXT, insertbackground=PRIMARY, highlightthickness=0)  # pink frame only
            self.entry.pack(fill="x", padx=10, pady=7)
        if tip:
            self._tip(f, tip)
        if extra:
            extra(f)

        buttons = tk.Frame(f, bg=SURFACE)
        buttons.pack(fill="x", pady=(22, 0))
        self.ok_btn = self.cancel_btn = None
        if ok_text:
            self.ok_btn = PillButton(buttons, ok_text, self.ok, kind="primary", bg=SURFACE, icon=ok_icon)
            self.ok_btn.pack(side="right")
        if cancel_text:
            self.cancel_btn = PillButton(buttons, cancel_text, self.cancel, kind="secondary", bg=SURFACE)
            self.cancel_btn.pack(side="right", padx=(0, 8))
        if self.entry is not None:
            self.ok_btn.set_disabled(True)
            self.var.trace_add("write", lambda *a: self.ok_btn.set_disabled(not self.var.get().strip()))

        self.cv.create_window(PAD, PAD - 4, anchor="nw", window=f, width=inner)
        f.update_idletasks()
        self.h = f.winfo_reqheight() + 2 * PAD - 8
        self.cv.configure(height=self.h)
        if WIN:
            rounded_rect(self.cv, 1, 1, W - 1, self.h - 1, 24, fill=SURFACE, outline=LINE, width=1)

        # Guard: Enter/Space do nothing until the dialog has been visible for a moment, and a key that is
        # being held (auto-repeat, e.g. Ctrl+Enter from the main window) never confirms.
        guard = f"JoyDlgGuard{id(self)}"
        for seq in ("<KeyPress-Return>", "<KeyPress-KP_Enter>", "<KeyPress-space>"):
            self.bind_class(guard, seq, self._guard)
        for w in (self, self.ok_btn, self.cancel_btn, self.entry):
            if w is not None:
                w.bindtags((guard,) + tuple(t for t in w.bindtags() if t != guard))
        if self.entry is not None:  # typing a space in the entry stays possible
            self.entry.bindtags(tuple(t for t in self.entry.bindtags() if t != guard))
            self.entry.bind("<KeyPress-Return>", self._guard_entry, add="+")

    def replace(self, **content):
        """Show something else in the open card. Its buttons are armed a moment later, like in a new dialog."""
        self._fill(**content)
        self._opened = time.perf_counter()
        if WIN:
            self._place()
        else:  # a normal window stays where the user has put it
            self.geometry(f"{W}x{self.h}")

        def step(t):
            self.pop = t
            self._draw_badge()
        self._in.tween("pop", 300, step, easing=lambda t: t)
        self._main_widget().focus_set()

    # ------------------------------------------------------------ helpers
    @staticmethod
    def _cap(text, lines=14):
        parts = str(text).splitlines()
        return "\n".join(parts[:lines] + (["\u2026"] if len(parts) > lines else []))

    @staticmethod
    def _box(parent, fill, border):
        outer = tk.Frame(parent, bg=border, padx=1, pady=1)
        outer.pack(fill="x", pady=(14, 0))
        box = tk.Frame(outer, bg=fill, padx=14, pady=10)
        box.pack(fill="x")
        return box

    def _tip(self, parent, text):
        """Quiet box with a small star."""
        box = self._box(parent, mix(BG, SURFACE, 0.2), LINE)
        row = tk.Frame(box, bg=box["bg"])
        row.pack(fill="x")
        icon = tk.Canvas(row, width=18, height=18, bg=box["bg"], highlightthickness=0, bd=0)
        star(icon, 9, 9, 7, fill=PRIMARY, outline="")
        icon.pack(side="left", anchor="n", pady=(1, 0))
        tk.Label(row, text=text, font=ft(FONT, 9), fg=MUTED, bg=box["bg"], justify="left", anchor="w",
                 wraplength=W - 2 * PAD - 58).pack(side="left", fill="x", expand=True, padx=(8, 0))

    def _make_backdrop(self):
        b = tk.Toplevel(self.app)
        b.overrideredirect(True)
        b.configure(bg=DIM)
        b.attributes("-alpha", 0.0)
        return b

    def _area(self):
        a = self.app
        return a.winfo_rootx(), a.winfo_rooty(), a.winfo_width(), a.winfo_height()

    def _place(self, rise=0.0):
        if not alive(self) or (WIN and not alive(self.backdrop)):
            return
        x, y, w, h = self._area()
        if self.backdrop is not None:
            self.backdrop.geometry(f"{w}x{h}+{x}+{y}")
        cx = x + (w - W) // 2
        cy = y + max(20, int((h - self.h) * 0.42)) + int(rise)
        self.geometry(f"{W}x{self.h}+{cx}+{cy}")

    def _follow(self):
        """Stay centred over the window if it is moved or resized while the dialog is open."""
        if self.closing or not alive(self):
            return
        if self._waiting and _in_use():  # opened while the user was in another program: now they are back
            self._waiting = False
            if not f"{self.tk.call('focus')}.".startswith(f"{self}."):  # unless they clicked something on the card
                self._take_keyboard()
        area = self._area()
        if area != self._last_area and Motion._active.get((id(self._in), "in")) is None:
            self._last_area = area
            self._place()
        self.after(200, self._follow)

    def _draw_badge(self):
        cv = self.badge
        cv.delete("all")
        color, sym = BADGES.get(self.kind, BADGES["question"])
        s = joy.ease_out_back(self.pop) if self.pop < 1 else 1.0
        cx, cy = 34, 36
        calm = self.kind in ("error", "warning")  # bad news gets a quiet halo, no festive dots
        for i in range(0 if calm else 5):  # a small orbit of colourful dots (abundance), popping in with the badge
            ang = math.radians(-60 + i * 72)
            d = 31 + 3 * (i % 2)
            rr = (3.2 if i % 2 == 0 else 2.6) * max(0.0, s)
            px, py = cx + d * math.cos(ang), cy + d * math.sin(ang)
            cv.create_oval(px - rr, py - rr, px + rr, py + rr, fill=joy.CAT_PALETTE[(i * 3 + 1) % 10], outline="")
        r = 26 * max(0.0, s)
        cv.create_oval(cx - r - 0, cy - r, cx + r, cy + r, fill=mix(color, SURFACE, 0.82), outline="")
        r2 = 19 * max(0.0, s)
        cv.create_oval(cx - r2, cy - r2, cx + r2, cy + r2, fill=color, outline="")
        if s < 0.35:
            return
        if sym == "check":
            cv.create_line(cx - 8 * s, cy + 1, cx - 2 * s, cy + 7 * s, cx + 9 * s, cy - 6 * s, fill="#FFFFFF",
                           width=4, capstyle="round", joinstyle="round")
        elif sym == "up":
            cv.create_line(cx, cy + 9 * s, cx, cy - 8 * s, fill="#FFFFFF", width=4, capstyle="round")
            cv.create_line(cx - 7 * s, cy - 1 * s, cx, cy - 8 * s, cx + 7 * s, cy - 1 * s, fill="#FFFFFF",
                           width=4, capstyle="round", joinstyle="round")
        elif sym == "plus":
            cv.create_line(cx - 8 * s, cy, cx + 8 * s, cy, fill="#FFFFFF", width=4, capstyle="round")
            cv.create_line(cx, cy - 8 * s, cx, cy + 8 * s, fill="#FFFFFF", width=4, capstyle="round")
        else:
            cv.create_text(cx, cy + 1, text=sym, fill="#FFFFFF", font=ft(FONT_BLACK, int(17 * min(s, 1.2))))

    # ---------------------------------------------------------------- life
    def show(self):
        self._opened = time.perf_counter()
        self._in = Motion(self)
        self._place(14 if WIN else 0)
        if WIN and Motion.enabled:
            self.attributes("-alpha", 0.0)  # before it appears, so it cannot flash up
        self.deiconify()
        if self.backdrop is not None:  # window < backdrop < card
            _keep_above(self.backdrop, self.app)
            _keep_above(self, self.backdrop)
        if Motion.enabled:
            self.attributes("-alpha", 0.0)

            def step(t):
                if not alive(self):
                    return
                if self.backdrop is not None:
                    self.backdrop.attributes("-alpha", DIM_ALPHA * min(1.0, joy.ease_out_cubic(t / 0.6)))
                k = max(0.0, (t - 0.2) / 0.8)  # the card follows once the backdrop is mostly there
                self.attributes("-alpha", min(1.0, k * 6))  # ~40 ms fade: never see-through for long
                if WIN:  # a borderless card can rise; a normal window is not moved around
                    self._place(14 * (1 - joy.ease_out_back(k)))
                self.pop = min(1.0, max(0.0, (k - 0.1) / 0.9))
                self._draw_badge()
            self._in.tween("in", 380, step, easing=lambda t: t)
        else:
            if self.backdrop is not None:
                self.backdrop.attributes("-alpha", DIM_ALPHA)
            self.pop = 1.0
            self._draw_badge()
        self.after(10, self._focus)

    def _focus(self):
        if not alive(self):
            return
        if self._focus_tries == 0:
            self._prev_grab = self.app.grab_current()  # a dialog below this one (should they ever stack)
        try:
            self.grab_set()
        except tk.TclError:  # not mapped yet (window managers on Linux take a moment): try again shortly
            self._focus_tries += 1
            if self._focus_tries < 40 and not self.closing:
                self.after(50, self._focus)
                return
        self._waiting = not _in_use()
        if self._waiting:  # do not jump in front of another program; _follow notices when the user comes back
            self._main_widget().focus_set()
        else:
            self._take_keyboard()

    def _main_widget(self):
        return self.entry or self.ok_btn or self.cancel_btn or self

    def _take_keyboard(self):
        self.focus_force()
        self._main_widget().focus_set()

    ARM_SECONDS = 0.35
    REPEAT_GAP = 0.15

    def _blocked(self):
        now = time.perf_counter()
        repeat = now - self._last_key < self.REPEAT_GAP
        self._last_key = now
        return now - self._opened < self.ARM_SECONDS or repeat

    def _guard(self, e):
        if self._blocked():
            return "break"

    def _guard_entry(self, e):
        return "break" if self._blocked() else None

    def _enter(self, e, keypad=False):
        """Enter = main button, unless a button has the focus: then that button decides (Tab to Cancel + Enter
        must cancel). The button fires itself on Return; KP_Enter is passed on to it here."""
        w = self.focus_get()
        if isinstance(w, PillButton):
            if keypad:  # Windows may report keypad Enter as "Return": go by the binding, not the keysym
                w.invoke()
            return "break"
        self.ok()
        return "break"

    def _armed(self):
        """Also a stray double click on the main window's button cannot confirm unseen."""
        return time.perf_counter() - self._opened >= self.ARM_SECONDS

    def ok(self):
        if self.closing or self.ok_btn is None or not self._armed():
            return
        if self.entry is not None:
            value = self.var.get().strip()
            if not value:
                self.entry.focus_set()
                return
            self.result = value
        else:
            self.result = True
        self.close()

    def cancel(self):
        if not self.closing:
            self.result = None if self.entry is not None else False
            self.close()

    def close(self):
        self.closing = True
        try:
            self.grab_release()
        except tk.TclError:
            pass

        prev = getattr(self, "_prev_grab", None)

        def gone():
            for w in (self, self.backdrop):
                if w is not None and alive(w):
                    w.destroy()
            if prev is not None and alive(prev) and prev is not self:
                try:  # give modality and focus back to the dialog underneath
                    prev.grab_set()
                    prev.focus_force()
                except tk.TclError:
                    pass
            elif alive(self.app):
                self.app.focus_set()
        if not Motion.enabled:
            gone()
            return

        def step(t):
            if alive(self):
                self.attributes("-alpha", 1 - t)
                if self.backdrop is not None and alive(self.backdrop):
                    self.backdrop.attributes("-alpha", DIM_ALPHA * (1 - t))
        Motion(self).tween("out", 140, step, gone)


def _run(app, dialog=_Dialog, **kw):
    if not alive(app):
        return None
    d = dialog(app, **kw)
    app.wait_window(d)
    if d.backdrop is not None and alive(d.backdrop):
        d.backdrop.destroy()
    return d.result if alive(app) else None  # window closed meanwhile: treat as cancelled


def confirm(app, kind, title, body="", ok_text="OK", cancel_text="Cancel", **kw) -> bool:
    return bool(_run(app, kind=kind, title=title, body=body, ok_text=ok_text, cancel_text=cancel_text, **kw))


def inform(app, kind, title, body="", ok_text="OK", **kw) -> None:
    _run(app, kind=kind, title=title, body=body, ok_text=ok_text, cancel_text=None, **kw)


def ask_text(app, title, body="", ok_text="OK", cancel_text="Cancel", **kw):
    return _run(app, kind="new", title=title, body=body, ok_text=ok_text, cancel_text=cancel_text, entry=True, **kw)
