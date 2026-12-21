"""Minimal ActivityWatch REST client (stdlib only)."""

import datetime as dt
import json
import re
import time
import urllib.error
import urllib.request

from .config import BACKUP_DIR


class AWError(Exception):
    pass


class AWClient:
    def __init__(self, base_url: str = "http://localhost:5600"):
        self.base = base_url.rstrip("/") + "/api/0"

    # -- low level -------------------------------------------------------
    def _request(self, method, path, body=None, timeout=60):
        data = None
        headers = {}
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            raise AWError(f"{method} {path}: HTTP {e.code} {e.read()[:300]!r}") from e
        except (urllib.error.URLError, OSError) as e:
            raise AWError(f"ActivityWatch not reachable at {self.base}: {e}") from e
        return json.loads(raw) if raw.strip() else None

    # -- API -------------------------------------------------------------
    def info(self):
        return self._request("GET", "/info", timeout=5)

    def buckets(self):
        return self._request("GET", "/buckets/")

    def get_classes(self):
        classes = self._request("GET", "/settings/classes")
        if not isinstance(classes, list):
            raise AWError("No categories found in ActivityWatch settings (key 'classes'). "
                          "Open the ActivityWatch web UI once and save the categories.")
        return classes

    def set_classes(self, classes):
        self._request("POST", "/settings/classes", body=classes)

    def backup_classes(self, classes) -> str:
        BACKUP_DIR.mkdir(exist_ok=True)
        path = BACKUP_DIR / f"classes-{time.strftime('%Y%m%d-%H%M%S')}.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(classes, f, indent=2, ensure_ascii=False)
        return str(path)

    def query(self, query_lines, timeperiods):
        return self._request("POST", "/query/", body={"query": query_lines, "timeperiods": timeperiods},
                             timeout=300)

    # -- high level ------------------------------------------------------
    def window_afk_pairs(self):
        """Return [(window_bucket, afk_bucket_or_None)] per host."""
        bks = self.buckets()
        windows = [b for b, v in bks.items() if v.get("type") == "currentwindow"]
        afks = {v.get("hostname"): b for b, v in bks.items() if v.get("type") == "afkstatus"}
        return [(w, afks.get(bks[w].get("hostname"))) for w in windows]

    def _categorized_query(self, classes, days: int, tail_lines):
        """Run 'not-AFK window events, categorized with `classes`' + tail_lines for every host."""
        rules = [[c["name"], c["rule"]] for c in classes
                 if c.get("rule", {}).get("type") not in (None, "none")]
        now = dt.datetime.now(dt.timezone.utc)
        period = f"{(now - dt.timedelta(days=days)).isoformat()}/{now.isoformat()}"
        result = []
        for wbucket, abucket in self.window_afk_pairs():
            lines = [f'events = flood(query_bucket({json.dumps(wbucket)}));']
            if abucket:
                lines += [
                    f'not_afk = flood(query_bucket({json.dumps(abucket)}));',
                    'not_afk = filter_keyvals(not_afk, "status", ["not-afk"]);',
                    'events = filter_period_intersect(events, not_afk);',
                ]
            lines.append(f'events = categorize(events, {json.dumps(rules)});')
            lines += tail_lines
            res = self.query(lines, [period])
            result.extend(res[0] if res else [])
        return result

    def uncategorized_events(self, classes, days: int):
        """Uncategorized (not-AFK) window events of the last `days`, grouped by app+title."""
        return self._categorized_query(classes, days, [
            'events = filter_keyvals(events, "$category", [["Uncategorized"]]);',
            'events = merge_events_by_keys(events, ["app", "title"]);',
            'RETURN = sort_by_duration(events);',
        ])

    def category_time_by_app(self, classes, days: int):
        """{app: {category_tuple: seconds}} for all not-AFK time of the last `days`."""
        events = self._categorized_query(classes, days, [
            'events = merge_events_by_keys(events, ["app", "$category"]);',
            'RETURN = sort_by_duration(events);',
        ])
        out = {}
        for e in events:
            data = e.get("data", {})
            cat = tuple(data.get("$category") or ["Uncategorized"])
            per_app = out.setdefault(data.get("app") or "unknown", {})
            per_app[cat] = per_app.get(cat, 0.0) + e.get("duration", 0)
        return out

    def simulate_moves(self, old_classes, new_classes, days: int):
        """How many seconds of ALREADY categorized time each app would lose to another category
        if `new_classes` replaced `old_classes` (ActivityWatch picks the deepest match, ties go to
        the later category, so a new app rule can override older title rules).
        Returns {app: {"moved": seconds, "categorized": seconds categorized before}}."""
        before = self.category_time_by_app(old_classes, days)
        after = self.category_time_by_app(new_classes, days)
        moved = {}
        for app, cats in before.items():
            categorized = {cat: secs for cat, secs in cats.items() if cat != ("Uncategorized",)}
            lost = sum(max(0.0, secs - after.get(app, {}).get(cat, 0.0)) for cat, secs in categorized.items())
            if lost > 0:
                moved[app] = {"moved": lost, "categorized": sum(categorized.values())}
        return moved


def group_by_app(events, min_minutes: float, ignored=()):
    """Collapse app+title events into one entry per app with its top titles."""
    apps = {}
    ignored_l = {a.lower() for a in ignored}
    for e in events:
        data = e.get("data", {})
        app = data.get("app") or "unknown"
        if app.lower() in ignored_l:
            continue
        a = apps.setdefault(app, {"app": app, "seconds": 0.0, "titles": {}})
        a["seconds"] += e.get("duration", 0)
        title = (data.get("title") or "").strip()
        if title:
            a["titles"][title] = a["titles"].get(title, 0) + e.get("duration", 0)
    out = []
    for a in apps.values():
        if a["seconds"] / 60 < min_minutes:
            continue
        a["titles"] = [t for t, _ in sorted(a["titles"].items(), key=lambda kv: -kv[1])][:8]
        out.append(a)
    out.sort(key=lambda a: -a["seconds"])
    return out


# -- category helpers ------------------------------------------------------

_CLASS_SAFE = set(".$*+?(){}|")
_UNSAFE = set("\\^[]")


def regex_escape(text: str) -> str:
    """Escape regex metacharacters WITHOUT backslashes: ActivityWatch's query parser does not
    unescape backslashes in strings, so 'claude\\.exe' would never match. '[.]' works everywhere
    (Python, Rust and JS regex). The rare characters \\ ^ [ ] become '.' (any character)."""
    out = []
    for ch in text:
        if ch in _CLASS_SAFE:
            out.append(f"[{ch}]")
        elif ch in _UNSAFE:
            out.append(".")
        else:
            out.append(ch)
    return "".join(out)


def app_pattern(app: str) -> str:
    return f"^{regex_escape(app)}$"


def split_alternatives(regex: str) -> list:
    """Split a regex on top-level '|' (not inside [...] like our '[|]')."""
    parts, buf, in_class = [], [], False
    for ch in regex:
        if ch == "[" and not in_class:
            in_class = True
        elif ch == "]" and in_class:
            in_class = False
        if ch == "|" and not in_class:
            parts.append("".join(buf))
            buf = []
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


_EXACT_RE = re.compile(r"^\^((?:\[.\]|[^\[\]\\^$])+)\$$")


def app_from_pattern(part: str):
    """'^notepad[+][+][.]exe$' -> 'notepad++.exe'; None if `part` is not an exact app rule."""
    m = _EXACT_RE.match(part)
    if not m:
        return None
    return re.sub(r"\[(.)\]", r"\1", m.group(1))


def canonical_path(classes, path):
    """Use the spelling of existing categories, ignoring case ('media > games' -> 'Media > Games')."""
    by_lower = {tuple(n.lower() for n in c["name"]): c["name"] for c in classes if c.get("name")}
    out = []
    for depth in range(1, len(path) + 1):
        existing = by_lower.get(tuple(n.lower() for n in path[:depth]))
        out.append(existing[depth - 1] if existing else path[depth - 1])
    return out


def add_app_to_category(classes, path, app):
    """Add an exact app rule to the category `path`; creates the category (and parents) if needed.
    Returns True if something changed."""
    path = canonical_path(classes, [str(p).strip() for p in path if str(p).strip()])
    if not path:
        return False
    pattern = app_pattern(app)
    by_name = {tuple(c["name"]): c for c in classes}
    next_id = max([c.get("id", 0) for c in classes] + [-1]) + 1

    for depth in range(1, len(path)):
        parent = tuple(path[:depth])
        if parent not in by_name:
            c = {"id": next_id, "name": list(parent), "rule": {"type": "none"}}
            classes.append(c)
            by_name[parent] = c
            next_id += 1

    cat = by_name.get(tuple(path))
    if cat is None:
        classes.append({"id": next_id, "name": path, "rule": {"type": "regex", "regex": pattern}})
        return True
    rule = cat.get("rule") or {}
    if rule.get("type") == "regex" and rule.get("regex"):
        if pattern in split_alternatives(rule["regex"]):
            return False
        rule["regex"] = rule["regex"] + "|" + pattern
    else:
        cat["rule"] = {"type": "regex", "regex": pattern}
    return True
