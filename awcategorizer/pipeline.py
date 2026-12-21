"""One scan, shared by the window and the --auto mode."""

import copy

from . import claude_engine
from .aw import AWClient, add_app_to_category, group_by_app
from .classify import classify_app, inherit_from_siblings
from .config import Cache
from .local_info import LocalInfo
from .web_lookup import WebLookup

# A suggestion is held back (not ticked, not written by --auto) if writing it would move more
# already categorized time than this into another category.
MOVE_LIMIT_SECONDS = 60
MOVE_LIMIT_SHARE = 0.05


def is_move_risky(moved: float, categorized: float) -> bool:
    return moved > MOVE_LIMIT_SECONDS or (moved >= 10 and moved > MOVE_LIMIT_SHARE * categorized)


def simulate(aw, classes, suggestions, days):
    """Apply all suggestions to a copy of the categories and measure what moves.
    Returns (new_classes, {app: {"moved", "categorized"}})."""
    new = copy.deepcopy(classes)
    for s in suggestions:
        if s.get("category"):
            add_app_to_category(new, s["category"], s["app"])
    return new, aw.simulate_moves(classes, new, days)


def scan(cfg, engine, t, status=lambda text: None, progress=lambda i, n: None):
    """Returns (suggestions, classes, engine_used, error_messages)."""
    errors = []
    status(t("connecting"))
    aw = AWClient(cfg["aw_url"])
    aw.info()
    classes = aw.get_classes()
    days = int(cfg["days"])
    apps = group_by_app(aw.uncategorized_events(classes, days), float(cfg["min_minutes"]),
                        cfg.get("ignored_apps", []))
    status(t("reading_local"))
    local = LocalInfo()

    used = engine
    if engine == "claude" and not claude_engine.available():
        errors.append(t("claude_unavailable"))
        used = "web"

    if used == "claude":
        results, errs = claude_engine.classify_all(
            apps, classes, local, cfg["claude_model"], cfg["claude_effort"],
            status=lambda n: status(t("asking_claude", n=n)), progress=progress)
        errors += errs
    else:
        cache = Cache()
        web = WebLookup(cache, cfg.get("language", "en"), cfg.get("github_token"))
        results = []
        for i, a in enumerate(apps):
            status(t("looking_up", i=i + 1, n=len(apps), app=a["app"]))
            progress(i, len(apps))
            results.append(classify_app(a, classes, local, web, cfg.get("concept_map")))
            if i % 5 == 4:
                cache.save()
        cache.save()
    inherit_from_siblings(results, classes)

    if any(s.get("category") for s in results):
        status(t("simulating"))
        try:
            _, moves = simulate(aw, classes, results, days)
        except Exception as e:  # the check is a safety net; a failure must not lose the scan
            errors.append(f"{t('simulation_failed')}: {e}")
            moves = {}
        for s in results:
            m = moves.get(s["app"])
            if m:
                s["moved"] = m["moved"]
                s["move_risk"] = is_move_risky(m["moved"], m["categorized"])
    progress(len(apps), max(len(apps), 1))
    return results, classes, used, errors
