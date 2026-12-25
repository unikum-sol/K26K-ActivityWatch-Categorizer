"""Updates: look for a newer release on GitHub and put it in place of the running program.

Only the built programs can replace themselves (Windows .exe, macOS .app, Linux binary); from source the window
points to the download page. A download is used only if it comes from this project's releases over HTTPS, has the
size and SHA-256 that GitHub lists for it, and starts on this computer. The current program is renamed, never
overwritten, and put back if anything goes wrong. Settings, cache and backups are not touched.

A built program reads its Python modules from its own file, whenever one is imported. Once that file has been
exchanged nothing new can be imported any more: everything needed is imported here at the top, and the old
program closes right after the new one was started."""

import contextlib
import datetime as dt
import hashlib
import http.client
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import textwrap
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__
from .config import APP_DIR_NAME as NAME
from .config import writable
from .net import USER_AGENT, urlopen

WIN = sys.platform == "win32"
MAC = sys.platform == "darwin"
if WIN:
    import ctypes
    from ctypes import wintypes

REPO = "unikum-sol/K26K-ActivityWatch-Categorizer"
LATEST_URL = f"https://api.github.com/repos/{REPO}/releases/latest"  # no drafts, no pre-releases
PROJECT_URL = f"https://github.com/{REPO}/"
DOWNLOAD_URL = PROJECT_URL + "releases/download/"                    # every download must come from here

INTERVALS = {"start": 0, "daily": 1, "weekly": 7, "monthly": 30, "never": None}  # days between two searches
MARKER = "updated-from.txt"  # in the work folder: the version that is being replaced
replaced = False             # True once install() has exchanged the program: close it soon, import nothing more


class UpdateError(Exception):
    """key: i18n key of the text for the user; detail: technical text for the small box below it."""

    def __init__(self, key, detail=""):
        super().__init__(f"{key}: {detail}" if detail else key)
        self.key, self.detail = key, str(detail)


class Cancelled(Exception):
    pass


# ---------------------------------------------------------------- versions and interval
def parse_version(text):
    """'v1.2' -> (1, 2, 0, 0, 1). A pre-release ('1.2.0-beta') sorts before the finished one. None: no version."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+){0,3})(\S*)", str(text).strip(), re.IGNORECASE)
    if not m:
        return None
    numbers = [int(n) for n in m.group(1).split(".")]
    return tuple(numbers + [0] * (4 - len(numbers))) + (0 if m.group(2) else 1,)


def is_newer(version, than=None) -> bool:
    """Is `version` newer than this program (or than another version)?"""
    a, b = parse_version(version), parse_version(than or __version__)
    return bool(a and b and a > b)


def due(cfg, starting=False) -> bool:
    """Is it time to look for a new version? Counted in calendar days, so 'daily' is the first use on each day."""
    days = INTERVALS.get(str(cfg.get("update_check")), INTERVALS["weekly"])
    if not days:
        return days == 0 and starting
    try:
        last = dt.datetime.fromisoformat(cfg.get("update_last_check") or "")
    except (TypeError, ValueError):
        return True
    passed = (dt.date.today() - last.date()).days
    return passed >= days or passed < 0  # < 0: the clock was wrong back then


# ---------------------------------------------------------------- this program
def program():
    """What gets replaced: the .exe / binary, or the .app folder on macOS. None when running from source."""
    if not getattr(sys, "frozen", False):
        return None
    if WIN:
        return Path(sys.executable)
    exe = Path(sys.executable).resolve()
    if MAC:
        return next((p for p in exe.parents if p.suffix == ".app"), None)
    return exe


def asset_name():
    """Name of the download for this system (made by build.py), or None if the releases have none."""
    machine = platform.machine().lower()
    if WIN:
        return f"{NAME}.exe"
    if MAC and machine == "arm64":
        return f"{NAME}-macOS-arm64.zip"
    if sys.platform.startswith("linux") and machine in ("x86_64", "amd64"):
        return f"{NAME}-linux-x86_64.tar.gz"
    return None


def blocked():
    """Why the program cannot replace itself, or None if it can. 'source': runs from source, 'system': no ready-made
    download, 'moved': macOS runs a read-only copy of a freshly downloaded app, 'folder': write-protected."""
    target = program()
    if target is None:
        return "source"
    if asset_name() is None:
        return "system"
    if "/AppTranslocation/" in str(target):
        return "moved"
    return None if writable(target.parent) else "folder"


# ---------------------------------------------------------------- releases
class Release:
    """The parts of a GitHub release that matter here."""

    def __init__(self, data):
        tag = str(data.get("tag_name") or "")
        if parse_version(tag) is None:
            raise UpdateError("upd_err_answer", f"tag_name {tag[:40]!r}")
        self.version = tag.lstrip("vV")
        self.notes = str(data.get("body") or "")
        page = str(data.get("html_url") or "")
        self.page = page if page.startswith(PROJECT_URL) else PROJECT_URL + "releases/latest"
        files = {a.get("name"): a for a in data.get("assets") or [] if a.get("state", "uploaded") == "uploaded"}
        self.asset = files.get(asset_name())  # None: not uploaded (yet) for this system
        self.sums = files.get(f"{asset_name()}.sha256")
        self.size = int(self.asset.get("size") or 0) if self.asset else 0

    def sha256(self):
        digest = str(self.asset.get("digest") or "")
        if digest.startswith("sha256:"):
            return digest[7:].lower()
        if self.sums:  # GitHub lists no checksum: use the file next to the download
            with _open(self.sums["browser_download_url"]) as r:
                digest = r.read(200).decode("ascii", "replace").split(" ")[0]
            if re.fullmatch(r"[0-9a-fA-F]{64}", digest):
                return digest.lower()
        raise UpdateError("upd_err_answer", "no checksum for the download")

    def highlights(self, lang, limit=3, width=130):
        """The first bullet points of the release notes, in the user's language if there is such a section."""
        sections = [("", [])]
        for line in self.notes.replace("\u2019", "'").splitlines():
            heading = re.match(r"#{1,6}\s+(.+)", line)
            bullet = re.match(r"[-*]\s+(.+)", line)  # top level only
            if heading:
                sections.append((heading.group(1).lower(), []))
            elif bullet:
                sections[-1][1].append(textwrap.shorten(_plain(bullet.group(1)), width, break_on_hyphens=False,
                                                       placeholder=" \u2026"))
        for wanted in (["deutsch"] if lang == "de" else []) + ["what's new", ""]:
            for title, bullets in sections:
                if bullets and title.startswith(wanted):
                    return bullets[:limit]
        return []


def _plain(text):
    """Markdown to plain text (links, images, bold, code)."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    return re.sub(r"\*\*|__|`|(?<!\w)\*|\*(?!\w)|<[^>]+>", "", text).strip()


def _open(url):
    if not str(url).startswith(DOWNLOAD_URL):
        raise UpdateError("upd_err_answer", f"unexpected download address {str(url)[:120]}")
    return _request(url, "application/octet-stream")


def _request(url, accept):
    """Open an address; every network problem becomes an UpdateError."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": accept})
    try:
        return urlopen(req, 30)
    except urllib.error.HTTPError as e:
        raise UpdateError("upd_err_limit" if e.code in (403, 429) else "upd_err_answer", e) from e
    except (OSError, http.client.HTTPException) as e:
        raise UpdateError("upd_err_offline", e) from e


def latest_release() -> Release:
    with _request(LATEST_URL, "application/vnd.github+json") as r:
        try:
            return Release(json.loads(r.read().decode("utf-8")))
        except (OSError, http.client.HTTPException) as e:
            raise UpdateError("upd_err_offline", e) from e
        except (ValueError, TypeError, AttributeError) as e:
            raise UpdateError("upd_err_answer", e) from e


# ---------------------------------------------------------------- install
def install(release, on_stage=lambda stage: None, on_progress=lambda done: None, restart=True):
    """Download `release`, check it, put it in place of this program and (restart=True) start it. The caller then
    has to close this program. on_stage ('check', 'install') and on_progress (bytes) may raise Cancelled.
    Any exception means: this version is still in place."""
    reason = blocked()
    if reason:
        raise UpdateError("upd_blocked_" + reason)
    if release.asset is None:
        raise UpdateError("upd_not_ready_body")
    global replaced
    target = program()
    work = target.parent / f"{NAME}.update-{secrets.token_hex(4)}"  # same drive: renaming is enough
    old = work / "old" / target.name
    try:
        work.mkdir()
        package = work / asset_name()
        _download(release, package, on_progress)
        on_stage("check")
        new = _unpack(package, work)
        _try_out(new, release)
        (work / MARKER).write_text(__version__, encoding="utf-8")
        old.parent.mkdir()
        on_stage("install")
        _exchange(target, new, old, restart)
        replaced = True
    except (tarfile.TarError, KeyError) as e:
        raise UpdateError("upd_err_damaged", e) from e
    except (OSError, subprocess.SubprocessError) as e:
        raise UpdateError("upd_err_write", f"{type(e).__name__}: {e}") from e
    finally:
        if not old.exists():  # otherwise it is the replaced program (still running), or its only copy
            shutil.rmtree(work, ignore_errors=True)


def _download(release, path, on_progress):
    expected, digest, done = release.sha256(), hashlib.sha256(), 0
    with _open(release.asset.get("browser_download_url")) as r, open(path, "wb") as f:
        while done <= release.size:
            on_progress(done)
            try:
                chunk = r.read(65536)
            except (OSError, http.client.HTTPException) as e:
                raise UpdateError("upd_err_offline", e) from e
            if not chunk:
                break
            f.write(chunk)
            digest.update(chunk)
            done += len(chunk)
    if done != release.size or digest.hexdigest() != expected:
        raise UpdateError("upd_err_damaged", f"{done} of {release.size} bytes, SHA-256 {digest.hexdigest()}")


def _unpack(package, work):
    """The new program inside the download: the .exe itself, the .app from the .zip, the binary from the .tar.gz."""
    if WIN:
        return package
    folder = work / "new"
    folder.mkdir()
    if MAC:  # ditto keeps the links, permissions and signature of the bundle
        subprocess.run(["/usr/bin/ditto", "-x", "-k", str(package), str(folder)], check=True, capture_output=True,
                       timeout=300)
        return folder / f"{NAME}.app"
    with tarfile.open(package, "r:gz") as tar, open(folder / NAME, "wb") as f:
        shutil.copyfileobj(tar.extractfile(tar.getmember(NAME)), f)  # only this one file
    (folder / NAME).chmod(0o755)
    return folder / NAME


def _try_out(new, release):
    """Run the new program once with --version. A download that is blocked by a virus scanner or does not fit this
    system shows up here, before anything has been replaced."""
    exe = new / "Contents" / "MacOS" / NAME if MAC else new
    try:
        with _system_dlls():
            p = subprocess.Popen([str(exe), "--version"], env=_clean_env(), stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 creationflags=subprocess.CREATE_NO_WINDOW if WIN else 0)
    except OSError as e:
        raise UpdateError("upd_err_start", e) from e
    end, complaint = time.monotonic() + 180, ""
    while True:
        try:
            out, err = p.communicate(timeout=1)
            break
        except subprocess.TimeoutExpired:
            if WIN:
                complaint = _close_message_box(exe) or complaint
            if time.monotonic() > end:
                _stop(p)
                raise UpdateError("upd_err_start", complaint or "no answer within 3 minutes") from None
    if p.returncode != 0 or complaint:
        text = complaint or err.decode("utf-8", "replace").strip()[-300:]
        raise UpdateError("upd_err_start", text or f"exit code {p.returncode}")
    said = parse_version((out.decode("utf-8", "replace").split() or [""])[-1])
    if said and said != parse_version(release.version):  # it would be offered again after every update
        raise UpdateError("upd_err_start", f"the program reports another version than {release.version}")


def _close_message_box(exe):
    """Windows: a program without a console reports a failed start in a message box and waits for a click. Close
    such a box of `exe`, so that it ends, and return the text."""
    user32, kernel32 = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = wintypes.HANDLE
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    text, texts = ctypes.create_unicode_buffer(2000), []

    def part(hwnd, _):
        user32.GetWindowTextW(wintypes.HWND(hwnd), text, len(text))
        texts.append(text.value)
        return True

    def window(hwnd, _):
        hwnd, pid, size = wintypes.HWND(hwnd), wintypes.DWORD(), wintypes.DWORD(len(text))
        user32.GetClassNameW(hwnd, text, len(text))
        if text.value != "#32770":  # the class of all dialogs
            return True
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = wintypes.HANDLE(kernel32.OpenProcess(0x1000, False, pid))  # may only ask for its name
        if process:
            known = kernel32.QueryFullProcessImageNameW(process, 0, text, ctypes.byref(size))
            kernel32.CloseHandle(process)
            if known and os.path.normcase(text.value) == os.path.normcase(exe):
                user32.EnumChildWindows(hwnd, callback(part), 0)
                user32.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
        return True
    user32.EnumWindows(callback(window), 0)
    return max(texts, key=len, default="")


def _stop(p):
    """End a program and the second process that PyInstaller's one-file programs consist of."""
    if WIN:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True,
                       creationflags=subprocess.CREATE_NO_WINDOW)
    else:
        p.terminate()  # the first process passes it on


def _exchange(target, new, old, restart):
    """target -> old, new -> target, start it. If that fails, the old program is put back."""
    _move(target, old)
    try:
        _move(new, target)
        if restart:
            launch(target)
    except Exception:
        try:
            if target.exists():
                _move(target, new)
            _move(old, target)
        except OSError as e:
            raise UpdateError("upd_err_lost", old) from e
        raise


def _move(src, dst):
    """Rename. Windows also renames a running program, but a virus scanner may hold the file for a moment."""
    for left in range(20, -1, -1):
        try:
            os.rename(src, dst)
            return
        except PermissionError:
            if not WIN or not left:
                raise
            time.sleep(0.25)


def launch(target):
    """Start the program that is now in place, independent of this one."""
    env = _clean_env()
    if WIN:
        with _system_dlls():
            subprocess.Popen([str(target)], env=env, cwd=str(target.parent),
                             creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)
    elif MAC:
        subprocess.run(["/usr/bin/open", "-n", str(target)], env=env, check=True, capture_output=True, timeout=60)
    else:
        subprocess.Popen([str(target)], env=env, cwd=str(target.parent), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _clean_env():
    """Environment for starting other programs from a built one: without PyInstaller's own settings, so the new
    version unpacks itself instead of using the temporary files of this one."""
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        for name in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "TCL_LIBRARY", "TK_LIBRARY"):
            env.pop(name, None)
            if name + "_ORIG" in env:  # what it was before PyInstaller changed it
                env[name] = env.pop(name + "_ORIG")
    return env


@contextlib.contextmanager
def _system_dlls():
    """Windows: programs started in here look for DLLs in the normal places, not in our temporary folder."""
    folder = getattr(sys, "_MEIPASS", None) if WIN else None
    if folder:
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    try:
        yield
    finally:
        if folder:
            ctypes.windll.kernel32.SetDllDirectoryW(folder)


# ---------------------------------------------------------------- after an update
def _work_folders():
    target = program()
    if target is None:
        return []
    return [p for p in target.parent.glob(f"{NAME}.update-*") if p.is_dir() and not p.is_symlink()]


def updated_from():
    """The version that was just replaced by this one (reported once), or None."""
    found = None
    for folder in _work_folders():
        version = _replaced_in(folder)
        if version and is_newer(__version__, version):
            found = version
            with contextlib.suppress(OSError):
                (folder / MARKER).unlink()
    return found


def _replaced_in(folder):
    try:
        return (folder / MARKER).read_text(encoding="utf-8").strip()
    except OSError:
        return None


def _is_leftover(folder):
    """A replaced program, or anything that is a day old. Not: a download that is still running, and not a folder
    with the marker of this very version, because another window may be exchanging the program right now."""
    try:
        return (time.time() - folder.stat().st_mtime > 86400
                or (folder / "old").exists() and _replaced_in(folder) != __version__)
    except OSError:
        return False


def remove_leftovers(seconds=60):
    """Delete the replaced program. It needs a moment to close, so keep trying for a while (background thread)."""
    end = time.monotonic() + seconds
    while True:
        rest = [folder for folder in _work_folders() if _is_leftover(folder)]
        for folder in rest:
            shutil.rmtree(folder, ignore_errors=True)
        if not any(folder.exists() for folder in rest) or time.monotonic() > end:
            return
        time.sleep(2)


# ---------------------------------------------------------------- for the window
class Job(threading.Thread):
    """install() in the background. The window reads `stage` (download, check, install, then done, cancelled or
    failed), `done` / `total` (bytes) and `error`. Not a daemon thread: closing the window must not stop it
    halfway through the exchange."""

    def __init__(self, release):
        super().__init__()
        self.release, self.total, self.done = release, release.size, 0
        self.stage, self.error = "download", None
        self._stop_asked = False
        self._lock = threading.Lock()

    def cancel(self) -> bool:
        """Stop, unless the exchange has already begun (then False: the new version is about to start)."""
        with self._lock:
            if self.stage in ("download", "check"):
                self._stop_asked = True
            return self._stop_asked

    def _enter(self, stage):
        with self._lock:
            if self._stop_asked:
                raise Cancelled()
            self.stage = stage

    def _progress(self, done):
        if self._stop_asked:
            raise Cancelled()
        self.done = done

    def run(self):
        try:
            install(self.release, self._enter, self._progress)
            self.stage = "done"
        except Cancelled:
            self.stage = "cancelled"
        except UpdateError as e:
            self.error, self.stage = e, "failed"
        except Exception as e:  # show every other problem as well instead of waiting forever
            self.error, self.stage = UpdateError("upd_err_other", f"{type(e).__name__}: {e}"), "failed"


def open_page(url):
    """Show a page of the project in the browser."""
    try:
        if WIN:
            os.startfile(url)
        else:  # not through webbrowser: a built program must not pass its own library path on to the browser
            subprocess.Popen(["/usr/bin/open" if MAC else "xdg-open", url], env=_clean_env(),
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        webbrowser.open(url)
