"""Tkinter user interface."""

import queue
import sys
import threading
from pathlib import Path
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from . import __version__, claude_engine
from .aw import AWClient, AWError, add_app_to_category
from .classify import CONF_ORDER, all_category_choices, describe_evidence
from .config import load_config, save_config
from .i18n import LANGUAGES, Translator
from .pipeline import scan, simulate

CHECK, NOCHECK = "\u2611", "\u2610"
NEW_CAT = "\u2795 ..."


def icon_path() -> Path:
    """assets/icon.ico from the source tree, or from the unpacked .exe bundle."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "assets" / "icon.ico"


def fmt_time(seconds: float) -> str:
    m = int(round(seconds / 60))
    return f"{m // 60}:{m % 60:02d} h" if m >= 60 else f"{m} min"


def run_scan(cfg, engine, q: "queue.Queue", t):
    """Background worker. Sends ('status'|'progress'|'result'|'error', ...) messages."""
    try:
        results, classes, _used, errors = scan(
            cfg, engine, t,
            status=lambda text: q.put(("status", text)),
            progress=lambda i, n: q.put(("progress", i, n)))
        q.put(("result", results, classes, errors))
    except AWError as e:
        q.put(("error", t("aw_error", err=e)))
    except Exception as e:  # show every other problem instead of dying silently
        q.put(("error", f"{type(e).__name__}: {e}"))


def pre_tick(s) -> bool:
    return (bool(s.get("category")) and CONF_ORDER[s["confidence"]] >= CONF_ORDER["medium"]
            and not s.get("move_risk"))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        self.t = Translator(self.cfg.get("language", "en"))
        self.rows = {}        # iid -> suggestion dict (+ "apply")
        self.classes = []
        self.q = queue.Queue()
        self.worker = None
        try:
            self.iconbitmap(default=str(icon_path()))  # window, taskbar and dialogs
        except (tk.TclError, OSError):
            pass  # no icon is no reason not to start
        self.geometry("1150x720")
        self.minsize(900, 500)
        self.build_ui()
        self.after(100, self.poll)

    # ------------------------------------------------------------------ UI
    def build_ui(self):
        for w in self.winfo_children():
            w.destroy()
        t = self.t
        self.title(f'{t("title")} {__version__}')

        top = ttk.Frame(self, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text=t("days")).pack(side="left")
        self.days_var = tk.StringVar(value=str(self.cfg["days"]))
        ttk.Spinbox(top, from_=1, to=3650, width=5, textvariable=self.days_var).pack(side="left", padx=(2, 12))
        ttk.Label(top, text=t("min_minutes")).pack(side="left")
        self.min_var = tk.StringVar(value=str(self.cfg["min_minutes"]))
        ttk.Spinbox(top, from_=0, to=600, increment=0.5, width=5, textvariable=self.min_var).pack(
            side="left", padx=(2, 12))
        ttk.Label(top, text=t("engine")).pack(side="left")
        self.engine_names = {"web": t("engine_web"), "claude": t("engine_claude")}
        self.engine_var = tk.StringVar(value=self.engine_names.get(self.cfg["engine"], t("engine_web")))
        ttk.Combobox(top, textvariable=self.engine_var, state="readonly", width=20,
                     values=list(self.engine_names.values())).pack(side="left", padx=(2, 12))
        self.scan_btn = ttk.Button(top, text=t("scan"), command=self.start_scan)
        self.scan_btn.pack(side="left", padx=4)

        self.lang_var = tk.StringVar(value=LANGUAGES[self.t.lang])
        lang_box = ttk.Combobox(top, textvariable=self.lang_var, state="readonly", width=9,
                                values=list(LANGUAGES.values()))
        lang_box.pack(side="right")
        lang_box.bind("<<ComboboxSelected>>", self.change_language)
        ttk.Label(top, text=t("language")).pack(side="right", padx=4)

        pane = ttk.PanedWindow(self, orient="vertical")
        pane.pack(fill="both", expand=True, padx=8)

        tree_frame = ttk.Frame(pane)
        cols = ("apply", "app", "time", "category", "confidence", "reason")
        self.tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="extended")
        widths = {"apply": 80, "app": 220, "time": 70, "category": 250, "confidence": 80, "reason": 380}
        for c in cols:
            self.tree.heading(c, text=t("col_" + c))
            self.tree.column(c, width=widths[c], anchor="center" if c in ("apply", "time", "confidence") else "w",
                             stretch=c in ("reason", "category"))
        sb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.tree.tag_configure("high", background="#e3f6e3")
        self.tree.tag_configure("medium", background="#fff6d9")
        self.tree.tag_configure("low", background="#fde9e1")
        self.tree.tag_configure("none", background="#f0f0f0")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Button-1>", self.on_click)
        self.tree.bind("<space>", lambda e: self.toggle_selected())
        pane.add(tree_frame, weight=3)

        det = ttk.LabelFrame(pane, text=t("details"), padding=4)
        self.details = tk.Text(det, height=8, wrap="word", font=("Segoe UI", 9))
        self.details.pack(fill="both", expand=True)
        pane.add(det, weight=1)

        act = ttk.Frame(self, padding=(8, 6))
        act.pack(fill="x")
        ttk.Label(act, text=t("category")).pack(side="left")
        self.cat_var = tk.StringVar()
        self.cat_box = ttk.Combobox(act, textvariable=self.cat_var, width=34, state="readonly")
        self.cat_box.pack(side="left", padx=4)
        ttk.Button(act, text=t("set_category"), command=self.set_category).pack(side="left")
        ttk.Separator(act, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Button(act, text=t("toggle"), command=self.toggle_selected).pack(side="left", padx=2)
        ttk.Button(act, text=t("select_good"), command=self.select_good).pack(side="left", padx=2)
        ttk.Button(act, text=t("select_none"), command=self.select_none).pack(side="left", padx=2)
        ttk.Button(act, text=t("ignore"), command=self.ignore_selected).pack(side="left", padx=2)
        self.apply_btn = ttk.Button(act, text=t("apply"), command=self.apply)
        self.apply_btn.pack(side="right")

        bottom = ttk.Frame(self, padding=(8, 0, 8, 8))
        bottom.pack(fill="x")
        self.progress = ttk.Progressbar(bottom, length=200, mode="determinate")
        self.progress.pack(side="right")
        self.status = ttk.Label(bottom, text=t("ready"))
        self.status.pack(side="left", fill="x", expand=True)

        self.refresh_categories()
        self.fill_tree()

    def change_language(self, _event=None):
        code = next(k for k, v in LANGUAGES.items() if v == self.lang_var.get())
        self.cfg["language"] = code
        save_config(self.cfg)
        self.t = Translator(code)
        self.build_ui()

    def refresh_categories(self):
        self.choices = all_category_choices(self.classes, self.cfg.get("concept_map")) if self.classes else []
        for s in self.rows.values():
            if s.get("category") and tuple(s["category"]) not in self.choices:
                self.choices.append(tuple(s["category"]))
        self.cat_box["values"] = [" > ".join(p) for p in self.choices] + [NEW_CAT]

    # --------------------------------------------------------------- table
    def fill_tree(self):
        self.tree.delete(*self.tree.get_children())
        for iid, s in self.rows.items():
            self.tree.insert("", "end", iid=iid, values=self.row_values(s), tags=(s["confidence"],))

    def row_values(self, s):
        cat = " > ".join(s["category"]) if s.get("category") else "-"
        reason = s.get("reason", "")
        if s.get("move_risk"):
            reason = "\u26a0 " + self.t("moves_warning", m=round(s["moved"] / 60, 1)) + " | " + reason
        return (CHECK if s.get("apply") else NOCHECK, s["app"], fmt_time(s["seconds"]), cat,
                self.t("conf_" + s["confidence"]), reason)

    def update_row(self, iid):
        s = self.rows[iid]
        self.tree.item(iid, values=self.row_values(s), tags=(s["confidence"],))

    def on_click(self, event):
        if self.tree.identify_region(event.x, event.y) == "cell" and self.tree.identify_column(event.x) == "#1":
            iid = self.tree.identify_row(event.y)
            if iid:
                self.toggle(iid)
                return "break"

    def on_select(self, _event=None):
        sel = self.tree.selection()
        self.details.delete("1.0", "end")
        if not sel:
            return
        s = self.rows[sel[0]]
        text = describe_evidence(s) or s["app"]
        if s.get("moved"):
            text = self.t("moves_detail", m=round(s["moved"] / 60, 1)) + "\n" + text
        self.details.insert("1.0", text)
        if s.get("category"):
            self.cat_var.set(" > ".join(s["category"]))

    def toggle(self, iid):
        s = self.rows[iid]
        if not s.get("category"):
            return
        s["apply"] = not s.get("apply")
        self.update_row(iid)

    def toggle_selected(self):
        for iid in self.tree.selection():
            self.toggle(iid)

    def select_good(self):
        for iid, s in self.rows.items():
            s["apply"] = pre_tick(s)
            self.update_row(iid)

    def select_none(self):
        for iid, s in self.rows.items():
            s["apply"] = False
            self.update_row(iid)

    def set_category(self):
        value = self.cat_var.get()
        if value == NEW_CAT:
            value = simpledialog.askstring(self.t("new_category_title"), self.t("new_category"), parent=self)
            if not value:
                return
        path = [p.strip() for p in value.split(">") if p.strip()]
        if not path:
            return
        for iid in self.tree.selection():
            s = self.rows[iid]
            s.update(category=path, apply=True)
            if s["confidence"] in ("none", "low"):
                s["confidence"] = "high"  # chosen by the user
            s["reason"] = "manual"
            self.update_row(iid)
        self.refresh_categories()

    def ignore_selected(self):
        ignored = self.cfg.setdefault("ignored_apps", [])
        names = []
        for iid in self.tree.selection():
            app = self.rows[iid]["app"]
            if app not in ignored:
                ignored.append(app)
            names.append(app)
            del self.rows[iid]
            self.tree.delete(iid)
        save_config(self.cfg)
        if names:
            self.status.config(text=self.t("ignored", app=", ".join(names)))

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
        if self.worker and self.worker.is_alive():
            messagebox.showinfo(self.t("title"), self.t("busy"), parent=self)
            return
        self.save_inputs()
        engine = self.cfg["engine"]
        if engine == "claude" and not claude_engine.available():
            messagebox.showwarning(self.t("title"), self.t("claude_missing"), parent=self)
        self.rows.clear()
        self.fill_tree()
        self.details.delete("1.0", "end")
        self.scan_btn.state(["disabled"])
        self.apply_btn.state(["disabled"])
        self.worker = threading.Thread(target=run_scan, args=(dict(self.cfg), engine, self.q, self.t), daemon=True)
        self.worker.start()

    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                kind = msg[0]
                if kind == "status":
                    self.status.config(text=msg[1])
                elif kind == "progress":
                    self.progress.config(maximum=max(msg[2], 1), value=msg[1])
                elif kind == "result":
                    self.show_results(msg[1], msg[2])
                    if msg[3]:
                        messagebox.showwarning(self.t("title"), self.t("scan_warnings") + "\n\n" +
                                               "\n".join(msg[3][:10]), parent=self)
                elif kind == "error":
                    self.scan_btn.state(["!disabled"])
                    self.apply_btn.state(["!disabled"])
                    self.status.config(text=msg[1].splitlines()[0])
                    messagebox.showerror(self.t("error"), msg[1], parent=self)
        except queue.Empty:
            pass
        self.after(100, self.poll)

    def show_results(self, results, classes):
        self.classes = classes
        self.rows = {}
        for i, s in enumerate(results):
            s["apply"] = pre_tick(s)
            self.rows[f"r{i}"] = s
        self.refresh_categories()
        self.fill_tree()
        self.scan_btn.state(["!disabled"])
        self.apply_btn.state(["!disabled"])
        if not results:
            self.status.config(text=self.t("no_uncat"))
            return
        minutes = int(sum(s["seconds"] for s in results) / 60)
        k = sum(1 for s in results if s["apply"])
        self.status.config(text=self.t("scan_done", n=len(results), minutes=minutes, k=k))

    # --------------------------------------------------------------- apply
    def apply(self):
        chosen = [s for s in self.rows.values() if s.get("apply") and s.get("category")]
        if not chosen:
            messagebox.showinfo(self.t("title"), self.t("nothing_selected"), parent=self)
            return
        try:
            aw = AWClient(self.cfg["aw_url"])
            current = aw.get_classes()  # fresh copy, in case it was edited meanwhile
            self.config(cursor="watch")
            self.update()
            try:
                _, moves = simulate(aw, current, chosen, int(self.cfg["days"]))
            finally:
                self.config(cursor="")
        except AWError as e:
            messagebox.showerror(self.t("error"), self.t("aw_error", err=e), parent=self)
            return
        text = self.t("confirm_apply", n=len(chosen))
        moved = sum(m["moved"] for m in moves.values())
        if moved >= 60:
            worst = sorted(moves.items(), key=lambda kv: -kv[1]["moved"])[:5]
            text += "\n\n" + self.t("confirm_moves", m=round(moved / 60, 1)) + "\n" + "\n".join(
                f"  {app}: {round(m['moved'] / 60, 1)} min" for app, m in worst)
        if not messagebox.askyesno(self.t("title"), text + "\n\n" + self.t("webui_hint"), parent=self):
            return
        try:
            classes = aw.get_classes()
            backup = aw.backup_classes(classes)
            changed = sum(1 for s in chosen if add_app_to_category(classes, s["category"], s["app"]))
            aw.set_classes(classes)
        except AWError as e:
            messagebox.showerror(self.t("error"), self.t("aw_error", err=e), parent=self)
            return
        self.classes = classes
        chosen_ids = {id(s) for s in chosen}
        for iid in [i for i, s in self.rows.items() if id(s) in chosen_ids]:
            del self.rows[iid]
        self.fill_tree()
        self.refresh_categories()
        messagebox.showinfo(self.t("title"), self.t("applied", n=changed, backup=backup), parent=self)


def main():
    App().mainloop()
