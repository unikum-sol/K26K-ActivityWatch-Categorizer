"""Settings, cache and backup locations (all stored next to the program)."""

import json
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = BASE_DIR / "config.json"
CACHE_PATH = BASE_DIR / "cache.json"
BACKUP_DIR = BASE_DIR / "backups"
LOG_PATH = BASE_DIR / "categorizer.log"

DEFAULTS = {
    "aw_url": "http://localhost:5600",
    "language": "en",              # "en" or "de"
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
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)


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
