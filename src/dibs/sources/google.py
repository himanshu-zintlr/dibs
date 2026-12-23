"""Google results through Serper, with your own key. This is how dibs sees LinkedIn, Reddit and Quora without opening them."""
import hashlib
import json
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from ..models import Post

API = "https://google.serper.dev/search"
SITES = {"linkedin.com": "linkedin", "reddit.com": "reddit", "quora.com": "quora", "x.com": "x", "twitter.com": "x",
         "facebook.com": "facebook", "threads.net": "threads", "news.ycombinator.com": "hackernews", "community.hubspot.com": "hubspot",
         "indiehackers.com": "indiehackers", "producthunt.com": "producthunt"}
UNITS = {"minute": 1 / 60, "hour": 1, "day": 24, "week": 168, "month": 720}


class SearchError(RuntimeError):
    pass


def window(days):
    return "day" if days <= 1 else "week" if days <= 7 else "month" if days <= 31 else "year"


def search(key, query, days=30, country="", opener=urllib.request.urlopen, page=1):
    body = {"q": query, "num": 10, "tbs": "qdr:" + window(days)[0], **({"gl": country} if country else {}), **({"page": page} if page > 1 else {})}
    req = urllib.request.Request(API, json.dumps(body).encode(), {"X-API-KEY": key, "Content-Type": "application/json"})
    try:
        with opener(req, timeout=30) as resp:
            found = json.loads(resp.read()).get("organic")
    except urllib.error.HTTPError as e:
        detail = e.read(500).decode("utf-8", "replace").lower()
        raise SearchError("your search credits are used up" if "credit" in detail else "Serper rejected the search key" if e.code in (401, 403)
                          else "too many searches at once" if e.code == 429 else f"Serper error {e.code}")
    except (OSError, ValueError, AttributeError):
        raise SearchError("could not reach Serper")
    return [r for r in found or [] if isinstance(r, dict) and r.get("link") and r.get("title")]


def balance(key, opener=urllib.request.urlopen):
    """How many searches the account has left, or None if Serper does not say."""
    try:
        with opener(urllib.request.Request("https://google.serper.dev/account", headers={"X-API-KEY": key}), timeout=15) as resp:
            left = json.loads(resp.read()).get("balance")
        return left if type(left) is int else None
    except (OSError, ValueError, AttributeError):
        return None


def site_of(url, query=""):
    """Google sometimes hides the real address behind its own link; then the search itself says which site it was."""
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    if host == "google.com":
        named = re.findall(r"site:([\w.-]+)", query)
        host = named[0].removeprefix("www.") if len(named) == 1 else ""
    return next((name for site, name in SITES.items() if host == site or host.endswith("." + site)), host or "web")


def posted(url, date, now=None):
    """When it was posted, or "" if nobody says. Never a guess."""
    now = now or datetime.now(timezone.utc)
    hidden = re.search(r"linkedin\.com/.*?(?:activity|share|ugcPost)-(\d{19})", url)  # LinkedIn ids start with the time in milliseconds
    if hidden:
        when = datetime.fromtimestamp((int(hidden[1]) >> 22) / 1000, timezone.utc)
        return when.isoformat() if when <= now else ""
    back = re.match(r"(\d+) (minute|hour|day|week|month)s? ago", date or "")
    if back:
        return (now - timedelta(hours=int(back[1]) * UNITS[back[2]])).isoformat()
    try:
        return datetime.strptime(date or "", "%b %d, %Y").replace(tzinfo=timezone.utc).isoformat()
    except ValueError:
        return ""


def parse(hit, query="", within=""):
    title, snippet, url = " ".join(hit["title"].split()), " ".join((hit.get("snippet") or "").split()), hit["link"]
    vague = re.search(r"posted this|'s post|\| \d+ comments", title, re.I)  # one person, many posts: the title alone is not enough
    same = title.lower().split(" : r/")[0] + (snippet[:60].lower() if vague else "")
    return Post("web:" + hashlib.sha256(same.encode()).hexdigest()[:16], site_of(url, query), url, "", f"{title}\n{snippet}".strip(),
                posted(url, hit.get("date")), None, within=within, via=query)


def collect(queries, days, key, country="", page=1, opener=urllib.request.urlopen):
    """Run the searches, four at a time. Returns (posts, problems, the searches that had a full page and so may have more)."""
    def one(query):
        for last in (False, True):
            try:
                return query, [parse(hit, query, window(days)) for hit in search(key, query, days, country, opener, page)], None
            except SearchError as e:
                if last or "at once" not in str(e) and "reach" not in str(e):
                    return query, [], str(e)
                time.sleep(2)  # a hiccup: one more try, so a daily search does not miss its day

    if not queries:
        return [], [], []
    first = one(queries[0])  # a bad key should cost one request, not a hundred
    if first[2]:
        return [], [f"Google search: {first[2]}"], []
    found, problems, full = {}, set(), []
    with ThreadPoolExecutor(4) as pool:
        for query, posts, problem in [first, *pool.map(one, queries[1:])]:
            for p in posts:
                old = found.get(p.id)
                if not old or ("google.com/" in old.url and "google.com/" not in p.url):  # prefer the real address
                    found[p.id] = p
            if problem:
                problems.add(f"Google search: {problem}")
            if len(posts) >= 9:
                full.append(query)
    return list(found.values()), sorted(problems), full
