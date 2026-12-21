"""Turn an uncategorized app into a category suggestion (free 'web' engine)."""

import os
import re

from .concepts import CONCEPTS, INSTALLER_RE, KNOWN_APPS, resolve_category, score_text

CONF_ORDER = {"none": 0, "low": 1, "medium": 2, "high": 3}
PATH_CAP = 2.0  # max score an install path can add per concept (below the 2.5 needed for "medium")

_VERSION_RE = re.compile(r"\bv?\d+(\.\d+)+[a-z]?\b|\bbuild[- ]?\d+\b|\b(x64|x86|x86_64|64-bit|32-bit|win64|win32)\b", re.I)
_NOISE_RE = re.compile(r"\(.*?\)|\[.*?\]|[\u2013\u2014|]")


class Suggestion(dict):
    """app, seconds, titles, concept, category(list), confidence, reason, evidence(list), local(dict)"""


def split_camel(stem: str) -> str:
    s = re.sub(r"[_\-.]+", " ", stem)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def clean_title(title: str) -> list:
    """Possible product names from a window title ('log.txt - Editor' -> ['Editor']).
    Parts that carry a version number ('Clang 22.1.8') are build info, unless nothing else is left."""
    raw_parts = [p for p in re.split(r"\s+[-|\u2013\u2014:]\s+|\s*\|\s*", title) if p.strip()]
    plain = [p for p in raw_parts if not _VERSION_RE.search(p)]
    parts = plain or raw_parts
    out = []
    for p in reversed(parts):  # app name is usually the last part
        p = _VERSION_RE.sub(" ", p)
        p = _NOISE_RE.sub(" ", p)
        p = re.sub(r"\s+", " ", p).strip(" .-")
        if 3 <= len(p) <= 40 and not re.search(r"[\\/]|\.\w{2,4}$", p) and p not in out:
            out.append(p)
    return out


_GENERIC_DIRS = {
    "program files", "program files (x86)", "programdata", "users", "appdata", "local", "roaming",
    "windows", "system32", "syswow64", "bin", "bin64", "x64", "x86", "win64", "win32", "release", "debug",
    "target", "build", "app", "apps", "application", "programs", "tools", "tool", "temp", "tmp",
    "downloads", "desktop", "documents", "common", "steamapps", "games", "spiele", "sources", "src",
    "current", "latest", "windowsapps", "microsoft", "launcher", "emulatoren", "emulators", "portable",
}


def folder_names(paths: list) -> list:
    """Meaningful folder names from install paths ('D:\\Games\\Some Game\\x.exe' -> 'Some Game')."""
    out = []
    for p in paths[:3]:
        parts = re.split(r"[\\/]", p)[1:-1]  # drop drive and file name
        for d in reversed(parts):
            name = re.sub(r"[_]+", " ", _VERSION_RE.sub(" ", d))
            name = re.sub(r"\s+", " ", name).strip(" .-")
            if len(name) >= 3 and name.lower() not in _GENERIC_DIRS and not re.fullmatch(r"[\d\W]+", name) \
                    and name not in out:
                out.append(name)
                break
    return out


def build_queries(app: str, titles: list, local: dict, limit=4):
    stem = os.path.splitext(app)[0]
    candidates = []
    candidates += local.get("names", [])
    for t in titles[:2]:
        candidates += clean_title(t)[:1]
    candidates += folder_names(local.get("paths", []))[:1]
    candidates.append(split_camel(stem))
    seen, out = set(), []
    for c in candidates:
        c = _VERSION_RE.sub(" ", c)
        c = re.sub(r"\s+", " ", c).strip()
        key = c.lower()
        if len(c) >= 3 and key not in seen:
            seen.add(key)
            out.append(c)
    return out[:limit]


def _unversioned(app: str) -> str:
    """'GPU-Z.2.72.0.exe' -> 'gpu-z.exe'"""
    stem, ext = os.path.splitext(app.lower())
    return re.sub(r"[._\- ]*v?\d+([._]\d+)+$", "", stem) + ext


def _confidence(scores: dict):
    if not scores:
        return None, "none"
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    best, s1 = ranked[0]
    s2 = ranked[1][1] if len(ranked) > 1 else 0.0
    if s1 >= 5 and s1 >= 1.6 * s2:
        conf = "high"
    elif s1 >= 2.5 and s1 >= 1.25 * s2:
        conf = "medium"
    elif s1 > 0:
        conf = "low"
    else:
        conf = "none"
    return best, conf


def classify_app(entry: dict, classes: list, local_info, web, concept_map=None) -> Suggestion:
    app, titles = entry["app"], entry["titles"]
    local = local_info.lookup(app) if local_info else {"paths": [], "names": [], "company": ""}
    sug = Suggestion(app=app, seconds=entry["seconds"], titles=titles, local=local,
                     concept=None, category=None, confidence="none", reason="", evidence=[])

    # 1. Well-known programs
    concept = KNOWN_APPS.get(app.lower()) or KNOWN_APPS.get(_unversioned(app))
    if concept:
        sug.update(concept=concept, confidence="high", reason="known app")
    # 2. Installers / setup programs
    elif INSTALLER_RE.search(os.path.splitext(app)[0]) or INSTALLER_RE.search(app):
        sug.update(concept="system", confidence="high", reason="installer / setup")
    else:
        scores, hits = {}, {}
        # 3. Local hints: install path, product name, company, window titles
        if local["paths"]:
            text = " / ".join(re.sub(r"[\\/_\-]+", " ", p) for p in local["paths"][:3])
            path_scores, path_hits = {}, {}
            score_text(text, 1.0, path_scores, path_hits)
            for cid, kws in path_hits.items():
                # A path is a strong hint but no proof (Steam also ships non-games), so it adds at
                # most PATH_CAP per kind of program: on its own it can only reach "low".
                scores[cid] = scores.get(cid, 0.0) + PATH_CAP
                hits.setdefault(cid, []).extend(sorted(set(kws)))
        for n in local["names"] + ([local["company"]] if local["company"] else []):
            score_text(n, 1.0, scores, hits)
        for t in titles[:5]:
            score_text(t, 1.0, scores, hits)
        # 4. Internet
        if web is not None:
            queries = build_queries(app, titles, local)
            for qi, q in enumerate(queries):
                decay = (1.0, 0.75, 0.6, 0.5)[min(qi, 3)]  # first search terms are the most reliable
                for ev in web.gather([q], use_github=qi < 2):  # GitHub is rate limited: best 2 terms
                    score_text(ev["text"], ev["weight"] * decay, scores, hits)
                    score_text(ev["label"], ev["weight"] * decay * 0.5, scores, hits)
                    sug["evidence"].append(ev)
            sug["queries"] = queries
        best, conf = _confidence(scores)
        if best:
            kws = sorted(set(hits.get(best, [])))[:6]
            sug.update(concept=best, confidence=conf, reason=", ".join(kws), scores=scores)

    if sug["concept"]:
        sug["category"] = resolve_category(sug["concept"], classes, concept_map)
    return sug


# Name parts after a program's own name that still mean "the same program"
_SIBLING_SUFFIXES = {"launcher", "starter", "start", "window", "fenster", "setup", "helper", "x64", "x86",
                     "64", "32", "win64", "win32"}
# Stems too generic to pass their category on
_GENERIC_STEMS = {"setup", "update", "updater", "launcher", "game", "games", "code", "app", "apps", "client",
                  "server", "helper", "service", "agent", "tool", "tools", "main", "start", "install",
                  "installer", "uninstall", "unknown"}


def _stem(app: str) -> str:
    return re.sub(r"[^a-z0-9äöüß]", "", os.path.splitext(app)[0].lower())


def _sep_tokens(app: str) -> set:
    """Tokens split only at real separators (space, - _ .), not at camel case."""
    return {t for t in re.split(r"[\s\-_.]+", os.path.splitext(app)[0].lower()) if t}


def is_sibling(known_app: str, app: str) -> bool:
    """'mygame' -> 'mygame-launcher', 'MyGame' -> 'MyGameWindow' / 'My Game Starter';
    but not 'MyGame' -> 'GameBar', 'zoom' -> 'ZoomIt64', 'chrome' -> 'chromedriver'."""
    k, m = _stem(known_app), _stem(app)
    if len(k) < 4 or k in _GENERIC_STEMS or k == m:
        return False
    if k in _sep_tokens(app):
        return True
    rest = m[len(k):] if m.startswith(k) else None
    return bool(rest) and (rest in _SIBLING_SUFFIXES or rest.isdigit())


def apps_in_rules(classes: list) -> list:
    """Programs that already have an exact rule (^name$), e.g. from an earlier run."""
    from .aw import app_from_pattern, split_alternatives
    out = []
    for c in classes:
        rule = c.get("rule") or {}
        if rule.get("type") == "regex" and rule.get("regex"):
            for part in split_alternatives(rule["regex"]):
                app = app_from_pattern(part)
                if app:
                    out.append({"app": app, "category": list(c["name"]), "confidence": "high"})
    return out


def inherit_from_siblings(results: list, classes: list = ()):
    """Programs without a result inherit the category of a related program
    ('mygame-launcher.exe' -> 'mygame.exe', 'MyGameWindow.exe' -> 'MyGame.exe'), also of programs
    that were categorized in an earlier run."""
    known = [s for s in results if s.get("category") and CONF_ORDER[s["confidence"]] >= CONF_ORDER["medium"]]
    known += apps_in_rules(list(classes))
    for s in results:
        if s.get("category"):
            continue
        for k in known:
            if is_sibling(k["app"], s["app"]):
                s.update(category=list(k["category"]), concept=k.get("concept"),
                         confidence="medium", reason=f"related to {k['app']}")
                break
    return results


def describe_evidence(sug: Suggestion) -> str:
    lines = []
    loc = sug.get("local", {})
    if loc.get("names"):
        lines.append("Name: " + " / ".join(loc["names"]))
    if loc.get("company"):
        lines.append("Company: " + loc["company"])
    for p in loc.get("paths", [])[:3]:
        lines.append("Path: " + p)
    if sug.get("titles"):
        lines.append("Window titles:")
        lines += ["  - " + t[:120] for t in sug["titles"][:5]]
    if sug.get("queries"):
        lines.append("Searched: " + " | ".join(sug["queries"]))
    for ev in sug.get("evidence", []):
        if ev.get("source") == "Path":
            continue
        lines.append(f"[{ev['source']}] {ev.get('label', '')}: {ev['text'][:300]}")
    if sug.get("scores"):
        lines.append("Scores: " + ", ".join(f"{k}={v:.1f}" for k, v in
                                            sorted(sug["scores"].items(), key=lambda kv: -kv[1])))
    if sug.get("reason"):
        lines.append("Reason: " + sug["reason"])
    return "\n".join(lines)


def all_category_choices(classes, concept_map=None):
    """Existing categories + default categories of all concepts (for the dropdown)."""
    paths = [tuple(c["name"]) for c in classes if c.get("name")]
    for cid in CONCEPTS:
        p = tuple(resolve_category(cid, classes, concept_map))
        if p not in paths:
            paths.append(p)
    return sorted(set(paths), key=lambda p: [s.lower() for s in p])
