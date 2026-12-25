"""CI test of the update function: a small fake program is replaced by a fake release from a local web server.
No real installation and no internet involved.

    python .github/scripts/test_update.py

The fake programs are shell scripts. Windows cannot start them, so there the two steps that would do so are
replaced (the real .exe is tested by hand). Exit code 0 = all good."""
import datetime as dt
import hashlib
import http.server
import io
import json
import os
import plistlib
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from awcategorizer import updater as u  # noqa: E402

OLD, NEW = u.__version__, "99.0.0"
NOTES = """Intro.
- not this one

### What's new in 99
- **Bold** and [a link](https://example.com)
  - nested
- second
- third
- fourth

### Deutsch
- Erstens
"""


class Server(http.server.BaseHTTPRequestHandler):
    files = {}  # path -> (status, body)

    def do_GET(self):
        status, body = self.files.get(self.path, (404, b""))
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Server)
threading.Thread(target=server.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{server.server_port}"
u.LATEST_URL, u.DOWNLOAD_URL = BASE + "/latest", BASE + "/files/"


class Setup:
    """A folder with the old fake program, and a release with the new one."""

    def __init__(self, tmp, version=NEW, exit_code=0):
        self.started = tmp / "started.txt"
        self.folder = tmp / "Program folder"  # with a space on purpose
        self.target = self.folder / (u.NAME + (".exe" if u.WIN else ".app" if u.MAC else ""))
        self.folder.mkdir()
        self.program(self.target, OLD)
        sys.frozen = True  # like a program built with PyInstaller
        sys.executable = str(self.target / "Contents" / "MacOS" / u.NAME if u.MAC else self.target)
        new = tmp / "release" / self.target.name
        new.parent.mkdir()
        self.program(new, version, exit_code)
        self.publish(self.package(new, tmp))
        u.__version__ = OLD

    def program(self, path, version, exit_code=0):
        text = (f'#!/bin/sh\nif [ "$1" = "--version" ]; then echo "Fake {version}"; exit {exit_code}; fi\n'
                f'echo "{version} reset=$PYINSTALLER_RESET_ENVIRONMENT" > "{self.started}"\n')
        exe = path
        if u.MAC:
            exe = path / "Contents" / "MacOS" / u.NAME
            exe.parent.mkdir(parents=True)
            (path / "Contents" / "Info.plist").write_bytes(plistlib.dumps({
                "CFBundleExecutable": u.NAME, "CFBundleIdentifier": "test.k26k.fake", "CFBundlePackageType": "APPL",
                "CFBundleShortVersionString": version, "LSArchitecturePriority": ["arm64"]}))
        exe.write_text(text, encoding="utf-8", newline="\n")
        exe.chmod(0o755)

    @staticmethod
    def package(new, tmp):
        """The same kind of file that build.py makes."""
        if u.WIN:
            return new.read_bytes()
        if u.MAC:
            subprocess.run(["ditto", "-c", "-k", "--sequesterRsrc", "--keepParent", new, tmp / "p.zip"], check=True)
            return (tmp / "p.zip").read_bytes()
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode="w:gz") as tar:
            tar.add(new, arcname=u.NAME)
        return out.getvalue()

    def publish(self, body, **changes):
        asset = dict({"name": u.asset_name(), "state": "uploaded", "size": len(body),
                      "digest": "sha256:" + hashlib.sha256(body).hexdigest(),
                      "browser_download_url": BASE + "/files/p"}, **changes)
        Server.files = {"/files/p": (200, body), "/latest": (200, json.dumps(
            {"tag_name": "v" + NEW, "body": NOTES, "assets": [asset]}).encode())}

    def version(self):
        exe = self.target / "Contents" / "MacOS" / u.NAME if u.MAC else self.target
        return exe.read_text(encoding="utf-8").split("Fake ")[1].split('"')[0]

    def leftovers(self):
        return [p.name for p in self.folder.iterdir() if p != self.target]

    def refused(self, key, **kw):
        """install() must fail with this message and leave everything as it was."""
        try:
            u.install(u.latest_release(), **kw)
        except u.UpdateError as e:
            assert e.key == key, f"{e.key} instead of {key}: {e.detail}"
        else:
            raise AssertionError("no error")
        assert self.version() == OLD and not self.leftovers() and not self.started.exists(), self.leftovers()


# ---------------------------------------------------------------- cases
def replaces_and_starts(tmp):
    s, stages, sizes = Setup(tmp), [], []
    release = u.latest_release()
    assert u.is_newer(release.version) and u.blocked() is None
    u.install(release, stages.append, sizes.append)
    assert s.version() == NEW and stages == ["check", "install"] and sizes[-1] == release.size
    for _ in range(100):
        if s.started.exists() and s.started.read_text():
            break
        time.sleep(0.1)
    started = s.started.read_text().split()
    assert started[0] == NEW and (u.MAC or started[1] == "reset=1"), started
    u.__version__ = NEW  # now the new version runs
    assert u.updated_from() == OLD and u.updated_from() is None, "reported exactly once"
    u.remove_leftovers(5)
    assert not s.leftovers(), s.leftovers()


def without_restart(tmp):
    s = Setup(tmp)
    u.install(u.latest_release(), restart=False)
    assert s.version() == NEW and not s.started.exists()


def damaged_download(tmp):
    s = Setup(tmp)
    s.publish(b"something else", digest="sha256:" + "0" * 64)
    s.refused("upd_err_damaged")
    s.publish(b"cut off", size=5000)
    s.refused("upd_err_damaged")


def checksum_file(tmp):
    """Without a checksum from GitHub the .sha256 file counts; with neither, nothing is installed."""
    s = Setup(tmp)
    body = Server.files["/files/p"][1]
    s.publish(body, digest=None)
    s.refused("upd_err_answer")
    data = json.loads(Server.files["/latest"][1])
    data["assets"].append({"name": u.asset_name() + ".sha256", "browser_download_url": BASE + "/files/sum"})
    Server.files["/latest"] = (200, json.dumps(data).encode())
    Server.files["/files/sum"] = (200, f"{hashlib.sha256(body).hexdigest()}  {u.asset_name()}\n".encode())
    u.install(u.latest_release(), restart=False)
    assert s.version() == NEW


def foreign_address(tmp):
    s = Setup(tmp)
    s.publish(Server.files["/files/p"][1], browser_download_url=BASE + "/elsewhere/p")
    s.refused("upd_err_answer")


def new_version_broken(tmp):
    if not u.WIN:
        Setup(tmp, exit_code=3).refused("upd_err_start")


def new_version_mislabelled(tmp):
    if not u.WIN:
        Setup(tmp, version="1.0.0").refused("upd_err_start")


def start_fails(tmp):
    """The new program is in place but cannot be started: the old one comes back."""
    s, launch = Setup(tmp), u.launch

    def broken(target):
        assert s.version() == NEW
        raise OSError("test")
    u.launch = broken
    try:
        s.refused("upd_err_write")
    finally:
        u.launch = launch


def not_put_back(tmp):
    """Even putting the old program back fails: its only copy is kept, and the message says where it is."""
    s, move, moves, error = Setup(tmp), u._move, [], None

    def only_once(src, dst):
        moves.append(dst)
        if len(moves) > 1:
            raise PermissionError("test")
        move(src, dst)
    u._move = only_once
    try:
        u.install(u.latest_release())
    except u.UpdateError as e:
        error = e
    finally:
        u._move = move
    assert error and error.key == "upd_err_lost", error
    u.remove_leftovers(0)
    assert not s.target.exists() and Path(error.detail).exists() and Path(error.detail).name == s.target.name


def second_window(tmp):
    """Another window of the old version opens in the middle of the exchange and leaves the work folder alone."""
    s, move, looked = Setup(tmp), u._move, []

    def watched(src, dst):
        move(src, dst)
        if dst.parent.name == "old":  # right between the two renames
            looked.append(u.updated_from())
            u.remove_leftovers(0)
    u._move = watched
    try:
        u.install(u.latest_release(), restart=False)
    finally:
        u._move = move
    assert looked == [None] and s.version() == NEW
    u.__version__ = NEW
    assert u.updated_from() == OLD


def file_held_for_a_moment(tmp):
    """A virus scanner still reads the new file: on Windows it cannot be renamed until that is over."""
    s, try_out = Setup(tmp), u._try_out

    def hold(new, release):
        f = open(new / "Contents" / "Info.plist" if u.MAC else new, "rb")
        threading.Timer(1.0, f.close).start()
    u._try_out = hold
    try:
        u.install(u.latest_release(), restart=False)
    finally:
        u._try_out = try_out
    assert s.version() == NEW


def cancelled(tmp):
    s = Setup(tmp)
    job = u.Job(u.latest_release())
    assert job.cancel()
    job.start()
    job.join(20)
    assert job.stage == "cancelled" and s.version() == OLD and not s.leftovers()
    job = u.Job(u.latest_release())
    job.start()
    job.join(60)
    assert job.stage == "done" and not job.cancel() and s.version() == NEW, (job.stage, job.error)


def write_protected(tmp):
    s = Setup(tmp)
    if u.WIN or os.geteuid() == 0:
        return
    s.folder.chmod(0o555)
    try:
        assert u.blocked() == "folder"
        s.refused("upd_blocked_folder")
    finally:
        s.folder.chmod(0o755)


def not_ready_or_offline(tmp):
    s = Setup(tmp)
    s.publish(b"", state="open")
    assert u.latest_release().asset is None
    s.refused("upd_not_ready_body")
    for status, body, key in ((403, b"", "upd_err_limit"), (500, b"", "upd_err_answer"), (200, b"<html>", "upd_err_answer"),
                              (200, b"[]", "upd_err_answer"), (200, b"{}", "upd_err_answer")):
        Server.files["/latest"] = (status, body)
        s.refused(key)
    url, u.LATEST_URL = u.LATEST_URL, "http://127.0.0.1:9/"
    try:
        s.refused("upd_err_offline")
    finally:
        u.LATEST_URL = url


def from_source(tmp):
    s = Setup(tmp)
    del sys.frozen
    assert u.blocked() == "source" and u.updated_from() is None
    s.refused("upd_blocked_source")


def versions_interval_notes(tmp):
    order = ["1.1.1", "1.2.0-beta1", "v1.2", "1.2.1", "1.10.0", "2"]
    for a, b in zip(order, order[1:]):
        assert u.is_newer(b, a) and not u.is_newer(a, b), (a, b)
    assert not u.is_newer("1.2.0", "1.2") and not u.is_newer("nightly", "1.0") and not u.is_newer("", "1.0")
    for name, days, expected in (("start", 99, False), ("daily", 0, False), ("daily", 1, True), ("weekly", 6, False),
                                 ("weekly", 7, True), ("monthly", 29, False), ("monthly", 30, True), ("never", 999, False),
                                 ("nonsense", 7, True), ("weekly", -2, True)):
        last = (dt.datetime.now() - dt.timedelta(days=days)).isoformat(timespec="seconds")
        assert u.due({"update_check": name, "update_last_check": last}) is expected, (name, days)
    assert u.due({"update_check": "start"}, starting=True) and u.due({}) and u.due({"update_last_check": "?"})
    release = u.Release({"tag_name": "v1.0", "body": NOTES})
    assert release.highlights("en") == ["Bold and a link", "second", "third"], release.highlights("en")
    assert release.highlights("de") == ["Erstens"]


if u.WIN:
    u._try_out = lambda new, release: None
    u.launch = lambda target: (target.parents[1] / "started.txt").write_text(NEW + " reset=1")

failed = 0
real = sys.executable
for case in (versions_interval_notes, replaces_and_starts, without_restart, damaged_download, checksum_file,
             foreign_address, new_version_broken, new_version_mislabelled, start_fails, not_put_back, second_window,
             file_held_for_a_moment, cancelled, write_protected, not_ready_or_offline, from_source):
    with tempfile.TemporaryDirectory(prefix="k26k-update-test-") as folder:
        try:
            case(Path(folder).resolve())
            print("ok    ", case.__name__)
        except Exception:
            failed += 1
            print("FAILED", case.__name__)
            traceback.print_exc()
    sys.executable = real
print("UPDATE TEST", "FAILED" if failed else "PASSED")
sys.exit(1 if failed else 0)
