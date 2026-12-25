"""Settings, cache and backup locations.

Run from source: next to the program. Built program on Windows / Linux: next to the .exe / binary if that
folder is writable (portable), otherwise in the user data folder (%LOCALAPPDATA%, ~/.local/share).
macOS app: always ~/Library/Application Support. All in a folder K26K-ActivityWatch-Categorizer.
A bundled program must never use its own temporary unpack folder."""

import json
import os
import sys
from pathlib import Path

APP_DIR_NAME = "K26K-ActivityWatch-Categorizer"


def writable(folder: Path) -> bool:
    probe = folder / ".write-test"
    try:
        probe.write_text("x", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _user_dir() -> Path:
    """Per-user data folder of the operating system."""
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    folder = base / APP_DIR_NAME
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _data_dir() -> Path:
    if getattr(sys, "frozen", False):  # PyInstaller build
        if sys.platform == "darwin":  # never write into the .app bundle (it would break its signature)
            return _user_dir()
        exe_dir = Path(sys.executable).resolve().parent
        if writable(exe_dir):
            return exe_dir
        return _user_dir()
    return Path(__file__).resolve().parent.parent


BASE_DIR = _data_dir()
CONFIG_PATH = BASE_DIR / "config.json"
CACHE_PATH = BASE_DIR / "cache.json"
BACKUP_DIR = BASE_DIR / "backups"
LOG_PATH = BASE_DIR / "categorizer.log"

DEFAULTS = {
    "aw_url": "http://localhost:5600",
    "language": "en",              # "en" or "de"
    "animations": True,            # joyful animations (also off when Windows animations are off)
    "days": 30,                    # how far back to look for uncategorized time
    "min_minutes": 1.0,            # ignore apps with less uncategorized time
    "engine": "web",               # "web" (free) or "claude" (needs API key)
    "claude_model": "claude-opus-5-5",
    "claude_effort": "medium",
    "auto_min_confidence": "high",  # used by --auto: "high" or "medium"
    "ignored_apps": ["unknown"],
    # Optional GitHub token (no scopes needed) - only makes GitHub lookups faster.
    # The environment variable GITHUB_TOKEN works too.
    "github_token": "",
    # Optional: force a concept onto a category, e.g. {"games": ["Gaming"]}
    "concept_map": {},
    "update_check": "weekly",      # look for a new version: "start", "daily", "weekly", "monthly" or "never"
    "update_last_check": "",       # kept by the app: time of the last search ...
    "update_latest": "",           # ... and the new version it found
}


def load_config() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            with open(CONFIG_PATH, encoding="utf-8") as f:
                cfg.update(json.load(f))
        except (OSError, ValueError):
            pass
    return cfg


def save_config(cfg: dict) -> None:
    tmp = str(CONFIG_PATH) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_PATH)  # in one step, so a restart never finds half a file


class Cache:
    """Tiny JSON cache so web lookups are not repeated on every scan."""

    def __init__(self, path: Path = CACHE_PATH):
        self.path = path
        self.data = {}
        if path.exists():
            try:
                with open(path, encoding="utf-8") as f:
                    self.data = json.load(f)
            except (OSError, ValueError):
                self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        tmp = str(self.path) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False)
        os.replace(tmp, self.path)
