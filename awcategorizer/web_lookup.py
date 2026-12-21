"""Free internet lookups: Wikidata, Wikipedia, DuckDuckGo Instant Answers and GitHub.
No API keys needed (a GitHub token only makes GitHub faster). Results are cached in cache.json."""

import html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = ("K26K-ActivityWatch-Categorizer/1.0 (local ActivityWatch category helper; "
              "https://github.com/ActivityWatch/activitywatch) python-urllib")
_TAG_RE = re.compile(r"<[^>]+>")
_WORD_RE = re.compile(r"[a-z0-9äöüß]+")


def _get_json(url, timeout=15, retries=4, headers=None):
    hdrs = {"User-Agent": USER_AGENT, "Accept": "application/json"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, headers=hdrs)
    delay = 2.0
    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            # GitHub signals an exhausted rate limit with 403 + x-ratelimit-remaining: 0
            if e.code == 403 and e.headers.get("x-ratelimit-remaining") == "0" and attempt < retries:
                reset = e.headers.get("x-ratelimit-reset", "")
                wait = float(reset) - time.time() + 1 if reset.isdigit() else delay
                time.sleep(min(max(wait, 1.0), 65))
                continue
            if e.code in (429, 503) and attempt < retries:
                wait = e.headers.get("Retry-After")
                time.sleep(min(float(wait), 30) if wait and wait.isdigit() else delay)
                delay *= 2
                continue
            raise


def tokens(text: str):
    return set(_WORD_RE.findall((text or "").lower()))


def relevance(query: str, label: str) -> float:
    """Share of query words that appear in the label (0..1)."""
    q, l = tokens(query), tokens(label)
    if not q or not l:
        return 0.0
    # "HD Sentinel" == "HDSentinel"
    if "".join(_WORD_RE.findall(label.lower())) == "".join(_WORD_RE.findall(query.lower())):
        return 1.0
    return len(q & l) / len(q)


class WebLookup:
    def __init__(self, cache, language="en", github_token=None):
        self.cache = cache
        self.language = language
        self.github_token = github_token or os.environ.get("GITHUB_TOKEN") or ""
        # GitHub search allows 10 requests/minute without a token, 30 with one
        self._gh_interval = 2.2 if self.github_token else 6.5
        self._gh_last = 0.0

    def _cached(self, key, fn):
        hit = self.cache.get(key)
        if hit is not None:
            return hit
        try:
            value = fn()
        except Exception as e:  # network problems must never stop a scan
            value = {"error": str(e)}
            return value  # don't cache errors
        self.cache.set(key, value)
        time.sleep(0.4)  # be polite to free APIs
        return value

    def wikidata(self, query, lang="en"):
        def fetch():
            url = ("https://www.wikidata.org/w/api.php?action=wbsearchentities&format=json&limit=5"
                   f"&language={lang}&uselang={lang}&type=item&search={urllib.parse.quote(query)}")
            data = _get_json(url)
            return [{"label": r.get("label", ""), "description": r.get("description", "")}
                    for r in data.get("search", [])]
        return self._cached(f"wd:{lang}:{query.lower()}", fetch)

    def wikipedia(self, query, lang="en"):
        def fetch():
            url = (f"https://{lang}.wikipedia.org/w/api.php?action=query&list=search&format=json"
                   f"&srlimit=3&srsearch={urllib.parse.quote(query)}")
            data = _get_json(url)
            out = []
            for r in data.get("query", {}).get("search", []):
                snippet = html.unescape(_TAG_RE.sub("", r.get("snippet", "")))
                out.append({"title": r.get("title", ""), "snippet": snippet})
            return out
        return self._cached(f"wp:{lang}:{query.lower()}", fetch)

    def duckduckgo(self, query):
        def fetch():
            url = ("https://api.duckduckgo.com/?format=json&no_html=1&skip_disambig=1"
                   f"&q={urllib.parse.quote(query)}")
            data = _get_json(url)
            return {"heading": data.get("Heading", ""), "abstract": data.get("AbstractText", "")}
        return self._cached(f"ddg:{query.lower()}", fetch)

    def github(self, query):
        def fetch():
            wait = self._gh_interval - (time.time() - self._gh_last)
            if wait > 0:
                time.sleep(wait)
            headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
            if self.github_token:
                headers["Authorization"] = f"Bearer {self.github_token}"
            url = ("https://api.github.com/search/repositories?per_page=5"
                   f"&q={urllib.parse.quote(query + ' in:name')}")
            try:
                data = _get_json(url, headers=headers)
            finally:
                self._gh_last = time.time()
            return [{"name": r.get("name", ""), "full_name": r.get("full_name", ""),
                     "description": r.get("description") or "", "topics": r.get("topics") or [],
                     "stars": r.get("stargazers_count", 0)}
                    for r in data.get("items", [])]
        return self._cached(f"gh:{query.lower()}", fetch)

    def gather(self, queries, use_github=True):
        """Run all sources for the given search terms.
        Returns a list of evidence dicts: {source, label, text, weight}."""
        evidence = []
        langs = ["en"] + (["de"] if self.language == "de" else [])
        for q in queries:
            for lang in langs:
                wd = self.wikidata(q, lang)
                if isinstance(wd, list):
                    for r in wd[:5]:
                        rel = relevance(q, r["label"])
                        if rel >= 0.6 and r["description"]:
                            evidence.append({"source": f"Wikidata ({lang})", "label": r["label"],
                                             "text": r["description"], "weight": 2.0 * rel})
                wp = self.wikipedia(q, lang)
                if isinstance(wp, list):
                    for r in wp[:3]:
                        rel = relevance(q, r["title"])
                        if rel >= 0.6 and r["snippet"]:
                            evidence.append({"source": f"Wikipedia ({lang})", "label": r["title"],
                                             "text": r["snippet"], "weight": 1.5 * rel})
            ddg = self.duckduckgo(q)
            if isinstance(ddg, dict) and ddg.get("abstract"):
                rel = relevance(q, ddg.get("heading", "")) if ddg.get("heading") else 0.7
                if rel >= 0.6:
                    evidence.append({"source": "DuckDuckGo", "label": ddg.get("heading", q),
                                     "text": ddg["abstract"][:400], "weight": 1.5 * rel})
            if use_github:
                gh = self.github(q)
                if isinstance(gh, list):
                    accepted = 0
                    for r in gh:
                        rel = relevance(q, re.sub(r"[-_.]+", " ", r["name"]))
                        topics = " ".join(t.replace("-", " ") for t in r["topics"])
                        text = (r["description"] + " " + topics).strip()
                        if rel >= 0.6 and text and accepted < 2:
                            accepted += 1
                            evidence.append({"source": "GitHub", "label": f"{r['full_name']} (\u2605{r['stars']})",
                                             "text": text[:400], "weight": 1.5 * rel})
        return evidence
