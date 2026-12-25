"""K26K ActivityWatch Categorizer - start the GUI, or run headless with --auto (e.g. from Windows Task Scheduler).

    python categorizer.py                 open the window
    python categorizer.py --auto          categorize and write high-confidence rules without asking
    python categorizer.py --auto --dry-run   only show what would be written
    python categorizer.py --update        install the newest release (built programs only)
"""

import argparse
import sys
import time

from awcategorizer.config import LOG_PATH, load_config


def run_auto(dry_run: bool, engine_override=None) -> int:
    from awcategorizer.aw import AWClient, AWError, add_app_to_category
    from awcategorizer.classify import CONF_ORDER
    from awcategorizer.i18n import Translator
    from awcategorizer.pipeline import scan

    cfg = load_config()
    engine = engine_override or cfg["engine"]
    min_conf = CONF_ORDER.get(cfg.get("auto_min_confidence", "high"), 3)
    t = Translator("en")  # the log is always English
    log_lines = []

    def log(msg):
        print(msg)
        log_lines.append(time.strftime("%Y-%m-%d %H:%M:%S ") + msg)

    try:
        results, _classes, used, errors = scan(cfg, engine, t)
        log(f"{len(results)} uncategorized programs (engine: {used})")
        for err in errors:
            log(f"WARNING: {err}")
        chosen = [s for s in results if s.get("category") and CONF_ORDER[s["confidence"]] >= min_conf
                  and not s.get("move_risk")]
        for s in results:
            mark = "+" if any(s is c for c in chosen) else " "
            cat = " > ".join(s["category"]) if s.get("category") else "-"
            extra = f"  [held back: would move {s['moved'] / 60:.1f} min]" if s.get("move_risk") else ""
            log(f" {mark} {s['app']:<32} {s['seconds'] / 60:7.1f} min  {s['confidence']:<6} {cat}  "
                f"({s.get('reason', '')}){extra}")
        if dry_run or not chosen:
            log("dry run - nothing written" if dry_run else "nothing to write")
            return 0
        aw = AWClient(cfg["aw_url"])
        fresh = aw.get_classes()
        backup = aw.backup_classes(fresh)
        n = sum(1 for s in chosen if add_app_to_category(fresh, s["category"], s["app"]))
        aw.set_classes(fresh)
        log(f"{n} rules written, backup: {backup}")
        return 0
    except AWError as e:
        log(f"ERROR: {e}")
        return 1
    except Exception as e:  # unattended runs must leave a trace in the log, not just a traceback
        log(f"ERROR: {type(e).__name__}: {e}")
        return 1
    finally:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("\n".join(log_lines) + "\n")


def run_update() -> int:
    """Look for a new version and install it without a window. It is used from the next start on."""
    from awcategorizer import __version__, updater
    from awcategorizer.i18n import Translator
    t = Translator("en")  # the log is always English
    updater.remove_leftovers(seconds=0)
    try:
        release = updater.latest_release()
        if updater.is_newer(release.version):
            updater.install(release, restart=False)
            text, code = f"updated from {__version__} to {release.version}", 0
        else:
            text, code = f"version {__version__} is up to date (latest release: {release.version})", 0
    except updater.UpdateError as e:
        text, code = f"ERROR: no update: {t(e.key)}" + (f" [{e.detail}]" if e.detail else ""), 1
    print(text)
    with open(LOG_PATH, "a", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    return code


def main():
    from awcategorizer import __version__
    p = argparse.ArgumentParser(description="Automatically categorize uncategorized ActivityWatch time.")
    p.add_argument("--version", action="version", version=f"K26K ActivityWatch Categorizer {__version__}")
    todo = p.add_mutually_exclusive_group()
    todo.add_argument("--auto", action="store_true", help="run without window, write high-confidence rules")
    p.add_argument("--dry-run", action="store_true", help="with --auto: only show suggestions")
    todo.add_argument("--update", action="store_true", help="install the newest release without window")
    p.add_argument("--engine", choices=["web", "claude"], help="override the engine from config.json")
    p.add_argument("--lang", choices=["en", "de"], help="set the interface language and save it")
    args = p.parse_args()

    if args.lang:
        from awcategorizer.config import save_config
        cfg = load_config()
        cfg["language"] = args.lang
        save_config(cfg)

    if (args.auto or args.update) and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if args.update:
        sys.exit(run_update())
    if args.auto:
        sys.exit(run_auto(args.dry_run, args.engine))

    from awcategorizer.gui import main as gui_main
    gui_main()


if __name__ == "__main__":
    main()
