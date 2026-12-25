"""CI smoke test: the window and every kind of dialog open, can be seen, react and close on this system.

    python .github/scripts/smoke_gui.py <folder for screenshots>

Needs a display (Linux: run it under xvfb-run); with CI set it saves screenshots (needs Pillow). ActivityWatch does not have to
run: the app then shows its "not reachable" state, which is fine here. Exit code 0 = all good."""
import gc
import os
import sys
import threading
import time
import traceback
from pathlib import Path
from tkinter import font as tkfont

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from awcategorizer import dialogs, gui, joy, update_ui, updater  # noqa: E402

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "shots")
OUT.mkdir(parents=True, exist_ok=True)
errors = []
results = {}


def shot(name):
    if not os.environ.get("CI"):  # screenshots only on the CI machine, never of a personal desktop
        return
    try:
        from PIL import ImageGrab
        ImageGrab.grab().save(OUT / f"{name}.png")
    except Exception as e:  # a missing screenshot is no test failure
        print(f"screenshot {name} failed: {e}")


delete_font = tkfont.Font.__del__


def watched_delete(font):
    """Closed cards must be cleaned up by the window's own thread: any other one has to wait for the window, and
    both hang if the window happens to wait for that thread."""
    if threading.current_thread() is not threading.main_thread():
        errors.append(f"a font was cleaned up by {threading.current_thread().name}")
    delete_font(font)


tkfont.Font.__del__ = watched_delete
updater.due = lambda *a, **kw: False  # no search of its own: the update card is tested with a fake release
updater.blocked = lambda: None
app = gui.App()
app.report_callback_exception = lambda *exc: errors.append("".join(traceback.format_exception(*exc)))


def open_dialogs():
    return [w for w in app.winfo_children() if isinstance(w, dialogs._Dialog)]


def check_visible(name, d):
    """The card has to be on the screen, in front of the window. Behind it nobody can answer the card, while the
    window waits for that answer: the app seems to hang."""
    for step in ("", ", once the window was raised (Alt+Tab)"):
        if step:
            if not joy.WIN:  # elsewhere the card is a normal window and up to the window manager
                return
            app.lift()
        x, y = d.winfo_rootx() + d.winfo_width() // 2, d.winfo_rooty() + d.winfo_height() // 2
        seen = app.winfo_containing(x, y)
        if seen is None or seen.winfo_toplevel() is not d:
            errors.append(f"{name}: the card is hidden{step}; there is {seen}")


def then(name, action, wait=1200):
    """After `wait` ms: screenshot the open dialog, check that it can be seen, then act on it."""
    def go():
        found = open_dialogs()
        if not found:
            errors.append(f"{name}: no dialog open")
            return
        shot(name)
        check_visible(name, found[-1])
        action(found[-1])
    app.after(wait, go)


def ask(d):
    d.var.set("Media > Games")
    d.ok()


class FakeJob(updater.Job):
    """Goes through the steps of an update without doing anything."""

    def run(self):
        for n in range(1, 9):
            self.done = self.total * n // 8
            time.sleep(0.15)
        self.stage = "check"
        time.sleep(0.4)
        self.stage = "done"


def update_card():
    """Look for updates, take the offer, 'restart'."""
    updater.Job = FakeJob
    updater.latest_release = lambda: updater.Release({
        "tag_name": "v99.0.0", "body": "### What's new\n- The app updates itself.\n- You choose how often it looks.",
        "assets": [{"name": updater.asset_name(), "size": 20_000_000}]})
    steps = []

    def watch():
        found = open_dialogs()
        if not found:
            return
        d = found[-1]
        if d.mode not in steps:
            steps.append(d.mode)
            if d.mode == "news":
                app.after(900, lambda: (shot("update-news"), check_visible("update-news", d), d.ok()))
            elif d.mode == "loading":
                app.after(600, lambda: (shot("update-loading"), check_visible("update-loading", d)))
        app.after(50, watch)
    app.after(50, watch)
    results["update"] = update_ui.show(app)
    results["update steps"] = " ".join(steps)
    shot("main-update")  # the button now offers the new version


def run():
    try:
        shot("main")
        then("dialog-write", lambda d: d.ok())
        results["confirm ok"] = dialogs.confirm(
            app, "write", "Write 4 rules to ActivityWatch?",
            "A backup of your current categories is saved first, so you can always go back.",
            details=["chatterbox: 15.5 min", "quicknotes: 2.0 min"],
            details_title="17.5 min that are already categorized would move:",
            tip="Close the Categories page in the ActivityWatch web UI first.",
            ok_icon="star", ok_text="Write 4", cancel_text="Cancel")
        then("dialog-cancel", lambda d: d.cancel())
        results["confirm cancel"] = dialogs.confirm(app, "question", "Really?", "Cancel test", ok_text="Yes",
                                                    cancel_text="Cancel")
        then("dialog-ask", ask)
        results["ask_text"] = dialogs.ask_text(app, "New category", "Name, with > for subcategories:",
                                               ok_text="Create", cancel_text="Cancel")
        then("dialog-error", lambda d: d.ok())
        dialogs.inform(app, "error", "That did not work", "ActivityWatch did not answer. Is it running?",
                       code="<urlopen error [Errno 111] Connection refused>",
                       after="Nothing was written. Your categories are unchanged.", ok_text="Got it")
        update_card()
        results["leftover dialogs"] = len(open_dialogs())
        results["automatic clean-up"] = gc.isenabled()  # see watched_delete
    except Exception:
        errors.append(traceback.format_exc())
    app.after(500, app.destroy)


expected = {"confirm ok": True, "confirm cancel": False, "ask_text": "Media > Games", "update": True,
            "update steps": "looking news loading restarting", "leftover dialogs": 0, "automatic clean-up": False}
app.after(3000, run)
app.after(90000, lambda: (errors.append("timeout"), app.destroy()))
app.mainloop()

print("results:", results)
for e in errors:
    print("ERROR:", e)
ok = results == expected and not errors
print("SMOKE TEST", "PASSED" if ok else "FAILED")
sys.exit(0 if ok else 1)
