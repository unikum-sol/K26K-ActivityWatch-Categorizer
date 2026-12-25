"""The update card: look for a new version, see what is new, install it - and choose how often to look."""

import threading
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

from . import __version__, updater
from .dialogs import BADGES, PAD, W, _Dialog, _run
from .joy import FONT, FONT_BOLD, MUTED, SURFACE, TEXT, ShimmerBar, alive, ft, mix

COLOR = BADGES["update"][0]
INK = mix(COLOR, TEXT, 0.4)  # the same purple, dark enough for text
INNER = W - 2 * PAD


class UpdateDialog(_Dialog):
    """One card whose content follows the step: idle -> looking -> newest / soon / page / news, and
    news -> loading -> restarting; failed can follow looking and loading. result is True when the new version has
    been started, so this one has to close."""

    MIN_LOOK = 0.7  # seconds; an answer that flashes by would look like a glitch

    def __init__(self, app):
        self.t, self.release, self.job = app.t, None, None
        self.mode, self.main = "", None  # current step, and what its main button does
        if app.cfg.get("update_check") == "never":  # nothing leaves this computer without a click
            super().__init__(app, **self._idle())
        else:
            super().__init__(app, **self._looking())
            self._search()

    # ------------------------------------------------------- content per step
    def _idle(self):
        self.mode, self.main = "idle", self.look
        return dict(kind="update", title=self.t("upd_idle_title"), body=self.t("upd_idle_body", v=__version__),
                    extra=self._interval, ok_text=self.t("upd_look"), cancel_text=self.t("upd_close"))

    def _looking(self):
        self.mode, self.main = "looking", None
        return dict(kind="update", title=self.t("upd_looking_title"), body=self.t("upd_looking_body"),
                    extra=self._bar, ok_text=None, cancel_text=self.t("upd_close"))

    def _newest(self):
        self.mode, self.main = "newest", self.cancel
        return dict(kind="write", title=self.t("upd_newest_title"), body=self.t("upd_newest_body", v=__version__),
                    extra=self._interval, ok_text=self.t("dlg_ok"))

    def _soon(self):
        self.mode, self.main = "soon", self.cancel
        return dict(kind="update", title=self.t("upd_soon_title", v=self.release.version),
                    body=self.t("upd_not_ready_body"), extra=self._interval, ok_text=self.t("dlg_ok"))

    def _news(self):
        self.mode, self.main = "news", self.install

        def extra(f):
            self._whats_new(f)
            self._tip(f, self.t("upd_tip_list" if self.app.rows or self.app.state_ == "scanning" else "upd_tip"))
            self._interval(f)
        return dict(kind="update", title=self.t("upd_news_title", v=self.release.version),
                    body=self.t("upd_news_body", old=__version__, mb=self._mb(self.release.size)), extra=extra,
                    ok_text=self.t("upd_now"), ok_icon="star", cancel_text=self.t("upd_later"))

    def _page(self, reason):
        """A new version that this program cannot install itself: lead to the download."""
        self.mode, self.main = "page", self._open_page

        def extra(f):
            self._whats_new(f)
            self._interval(f)
        return dict(kind="update", title=self.t("upd_news_title", v=self.release.version),
                    body=self.t("upd_blocked_" + reason), extra=extra, ok_text=self.t("upd_page"),
                    cancel_text=self.t("upd_later"))

    def _loading(self):
        self.mode, self.main = "loading", None

        def extra(f):
            self._bar(f)
            self.note = tk.Label(f, text="", font=ft(FONT, 9), fg=MUTED, bg=SURFACE, anchor="w")
            self.note.pack(fill="x", pady=(6, 0))
        return dict(kind="update", title=self.t("upd_loading_title", v=self.release.version), extra=extra,
                    ok_text=None, cancel_text=self.t("dlg_cancel"))

    def _restarting(self):
        self.mode, self.main = "restarting", None
        return dict(kind="write", title=self.t("upd_ready_title", v=self.release.version),
                    body=self.t("upd_ready_body"), ok_text=None)

    def _failed(self, error, again):
        self.mode, self.main = "failed", again
        installing, lost = again == self.install, error.key == "upd_err_lost"
        return dict(kind="error", title=self.t("dlg_error_title"), body=self.t(error.key), code=error.detail or None,
                    after=self.t("upd_unchanged") if installing and not lost else None,
                    extra=(lambda f: self._link(f, self.t("upd_page"), self.release.page)) if installing
                    else self._interval,
                    ok_text=None if lost else self.t("upd_again"), cancel_text=self.t("upd_close"))

    # -------------------------------------------------------------- building blocks
    def _mb(self, size):
        return self.app.num(size / 1048576)

    def _bar(self, f):
        self.bar = ShimmerBar(f, bg=SURFACE, height=8)
        self.bar.pack(fill="x", pady=(20, 0))
        self.bar.start()

    def _whats_new(self, f):
        box = self._box(f, mix(COLOR, SURFACE, 0.92), mix(COLOR, SURFACE, 0.7))
        tk.Label(box, text=self.t("upd_whats_new"), font=ft(FONT_BOLD, 9), fg=INK, bg=box["bg"],
                 anchor="w").pack(fill="x")
        for line in self.release.highlights(self.t.lang):
            row = tk.Frame(box, bg=box["bg"])
            row.pack(fill="x", pady=(3, 0))
            tk.Label(row, text="\u2022", font=ft(FONT, 9), fg=TEXT, bg=box["bg"]).pack(side="left", anchor="n")
            tk.Label(row, text=line, font=ft(FONT, 9), fg=TEXT, bg=box["bg"], justify="left", anchor="w",
                     wraplength=INNER - 48).pack(side="left", fill="x", expand=True)
        self._link(box, self.t("upd_read_more"), self.release.page)

    def _link(self, parent, text, url):
        font = tkfont.Font(font=ft(FONT_BOLD, 9))
        link = tk.Label(parent, text=text + " \u2197", font=font, fg=INK, bg=parent["bg"], cursor="hand2",
                        takefocus=1, highlightthickness=1, highlightbackground=parent["bg"], highlightcolor=INK)
        link.font = font  # keep it alive as long as the label
        link.bind("<Enter>", lambda e: font.configure(underline=True))
        link.bind("<Leave>", lambda e: font.configure(underline=False))
        for key in ("<Button-1>", "<Return>", "<KP_Enter>", "<space>"):  # "break": not the card's main button
            link.bind(key, lambda e: (updater.open_page(url), "break")[1])
        link.pack(anchor="w", pady=(6, 0))

    def _interval(self, f):
        """How often the app looks for updates by itself."""
        row = tk.Frame(f, bg=SURFACE)
        row.pack(fill="x", pady=(16, 0))
        tk.Label(row, text=self.t("upd_interval"), font=ft(FONT, 10), fg=MUTED, bg=SURFACE).pack(side="left")
        codes = list(updater.INTERVALS)
        box = ttk.Combobox(row, values=[self.t("upd_every_" + c) for c in codes], state="readonly", width=16,
                           style="Joy.TCombobox", font=ft(FONT, 10))
        current = self.app.cfg.get("update_check")
        box.current(codes.index(current if current in codes else "weekly"))

        def chosen(_e):
            box.selection_clear()
            self.app.set_update_interval(codes[box.current()])
        box.bind("<<ComboboxSelected>>", chosen)
        for key in ("<Return>", "<KP_Enter>", "<space>"):  # open the list, not the card's main button
            box.bind(key, lambda e: (box.event_generate("<Down>"), "break")[1])
        box.pack(side="left", padx=(8, 0))

    # -------------------------------------------------------------- actions
    def look(self):
        self.replace(**self._looking())
        self._search()

    def _search(self):
        answer = []

        def work():
            try:
                answer.append(updater.latest_release())
            except updater.UpdateError as e:
                answer.append(e)
            except Exception as e:
                answer.append(updater.UpdateError("upd_err_other", f"{type(e).__name__}: {e}"))
        threading.Thread(target=work, daemon=True).start()
        start = time.perf_counter()
        self.bar.set(0.9, ms=3000)

        def wait():
            if self.closing or not alive(self):
                return
            if answer and time.perf_counter() - start >= self.MIN_LOOK:
                self._show_answer(answer[0])
            else:
                self.after(50, wait)
        self.after(50, wait)

    def _show_answer(self, answer):
        if isinstance(answer, updater.UpdateError):
            self.replace(**self._failed(answer, self.look))
            return
        self.release = answer
        self.app.update_result(answer)
        reason = updater.blocked()
        if not updater.is_newer(answer.version):
            content = self._newest()
        elif reason:
            content = self._page(reason)
        elif answer.asset is None:
            content = self._soon()
        else:
            content = self._news()
        self.replace(**content)

    def install(self):
        self.job = updater.Job(self.release)
        self.replace(**self._loading())
        self.job.start()
        self._watch(self.job)

    def _watch(self, job):
        """Show how far the job is, until it has ended."""
        if self.closing or not alive(self) or job is not self.job:
            return
        stage = job.stage
        if stage == "done":
            self.replace(**self._restarting())
            self.result = True
            self.after(1200, self.close)
            return
        if stage == "failed":
            self.replace(**self._failed(job.error, self.install))
            return
        if stage == "download":
            self.bar.set(job.done / max(job.total, 1))
            text = self.t("upd_loading", done=self._mb(job.done), total=self._mb(job.total))
        else:
            self.bar.set(1.0)
            text = self.t("upd_testing")
            self.cancel_btn.set_disabled(stage == "install")
        self.note.config(text=text)
        self.after(80, lambda: self._watch(job))

    def _open_page(self):
        updater.open_page(self.release.page)
        self.cancel()

    def ok(self):
        if self.ok_btn is not None and not self.closing and self._armed():
            self.main()

    def cancel(self):
        if self.closing or self.mode == "restarting":
            return
        if self.mode == "loading":  # back to the offer; the job ends and cleans up in the background
            if self.job.cancel():
                self.job = None
                self.replace(**self._news())
            return
        self.result = False
        self.close()

    def destroy(self):
        if self.job is not None:  # the whole window was closed during a download
            self.job.cancel()
        super().destroy()


def show(app) -> bool:
    """Open the card. True: the new version has been started, so the app has to close now."""
    return bool(_run(app, UpdateDialog))
