"""K26K ActivityWatch Categorizer - start the GUI, or run headless with --auto (e.g. from Windows Task Scheduler).

    python categorizer.py                 open the window
    python categorizer.py --auto          categorize and write high-confidence rules without asking
    python categorizer.py --auto --dry-run   only show what would be written
"""

import argparse
import sys
import time

from awcategorizer.config import LOG_PATH, load_config


def run_auto(dry_run: bool, engine_override=None) -> int:
    from awcategorizer import claude_engine
    from awcategorizer.aw import AWClient, AWError, add_app_to_category, group_by_app
    from awcategorizer.classify import CONF_ORDER, classify_app, inherit_from_siblings
    from awcategorizer.config import Cache
    from awcategorizer.local_info import LocalInfo
    from awcategorizer.web_lookup import WebLookup

    cfg = load_config()
    engine = engine_override or cfg["engine"]
    min_conf = CONF_ORDER.get(cfg.get("auto_min_confidence", "high"), 3)
    log_lines = []

    def log(msg):
        print(msg)
        log_lines.append(time.strftime("%Y-%m-%d %H:%M:%S ") + msg)

    try:
        aw = AWClient(cfg["aw_url"])
        classes = aw.get_classes()
        apps = group_by_app(aw.uncategorized_events(classes, int(cfg["days"])), float(cfg["min_minutes"]),
                            cfg.get("ignored_apps", []))
        log(f"{len(apps)} uncategorized programs (engine: {engine})")
        local = LocalInfo()
        if engine == "claude" and claude_engine.available():
            results = []
            for i in range(0, len(apps), 25):
                results += claude_engine.classify_batch(apps[i:i + 25], classes, local,
                                                        cfg["claude_model"], cfg["claude_effort"])
        else:
            cache = Cache()
            web = WebLookup(cache, cfg.get("language", "en"), cfg.get("github_token"))
            results = [classify_app(a, classes, local, web, cfg.get("concept_map")) for a in apps]
            cache.save()

        inherit_from_siblings(results, classes)
        chosen = [s for s in results if s.get("category") and CONF_ORDER[s["confidence"]] >= min_conf]
        for s in results:
            mark = "+" if any(s is c for c in chosen) else " "
            cat = " > ".join(s["category"]) if s.get("category") else "-"
            log(f" {mark} {s['app']:<32} {s['seconds'] / 60:7.1f} min  {s['confidence']:<6} {cat}  ({s.get('reason', '')})")
        if dry_run or not chosen:
            log("dry run - nothing written" if dry_run else "nothing to write")
            return 0
        fresh = aw.get_classes()
        backup = aw.backup_classes(fresh)
        n = sum(1 for s in chosen if add_app_to_category(fresh, s["category"], s["app"]))
        aw.set_classes(fresh)
        log(f"{n} rules written, backup: {backup}")
        return 0
    except AWError as e:
        log(f"ERROR: {e}")
        return 1
    finally:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write("\n".join(log_lines) + "\n")


def main():
    p = argparse.ArgumentParser(description="Automatically categorize uncategorized ActivityWatch time.")
    p.add_argument("--auto", action="store_true", help="run without window, write high-confidence rules")
    p.add_argument("--dry-run", action="store_true", help="with --auto: only show suggestions")
    p.add_argument("--engine", choices=["web", "claude"], help="override the engine from config.json")
    p.add_argument("--lang", choices=["en", "de"], help="set the interface language and save it")
    args = p.parse_args()

    if args.lang:
        from awcategorizer.config import save_config
        cfg = load_config()
        cfg["language"] = args.lang
        save_config(cfg)

    if args.auto:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.exit(run_auto(args.dry_run, args.engine))

    from awcategorizer.gui import main as gui_main
    gui_main()


if __name__ == "__main__":
    main()
