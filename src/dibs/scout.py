"""From a company name to a full set of searches: what it sells, then how its buyers ask."""
import html
import ipaddress
import re
import socket
import urllib.request
from urllib.parse import urlsplit

from . import judge, packs, settings
from .sources import google
from .sources.http import USER_AGENT

SIGNALS = ("asking", "leaving", "doing", "output", "pain", "project", "hire")
FIELDS = {"sells": str, "country": str, "rivals": list, "nouns": list, **dict.fromkeys(SIGNALS, list), "queries": list, "need": list, "boost": list, "exclude": list, "patrol": list}
MAX_WORDS = 32  # Google ignores the rest


def _public(host):
    """Only real websites: never something on this computer or the local network."""
    try:
        return all(ipaddress.ip_address(a[4][0]).is_global for a in socket.getaddrinfo(host, 443))
    except (OSError, ValueError):
        return False


def website(host, opener=urllib.request.urlopen):
    """The words on a company's home page, or "" if it will not load."""
    if not _public(host):
        return ""
    try:
        with opener(urllib.request.Request(f"https://{host}/", headers={"User-Agent": USER_AGENT}), timeout=20) as resp:
            if not _public(urlsplit(resp.url).hostname or ""):
                return ""
            page = resp.read(600_000).decode("utf-8", "replace")
    except (OSError, ValueError):
        return ""
    about = re.findall(r'<meta[^>]+(?:name|property)="(?:og:)?description"[^>]+content="([^"]+)"', page, re.I)
    title = re.findall(r"<title[^>]*>(.*?)</title>", page, re.I | re.S)
    body = re.sub(r"<(script|style|svg|noscript)\b.*?</\1>|<[^>]+>", " ", page, flags=re.I | re.S)
    return " ".join(html.unescape(" ".join([*title[:1], *about[:1], body])).split())[:5000]


def read_up(company, key):
    """What the web says about the company. A name needs the search key; a website does not."""
    named = company.lower().removeprefix("https://").removeprefix("http://").split("/")[0]
    host = named if re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", named) else ""
    if not host and not key:
        raise ValueError("type the company's website, such as example.com. Finding it by name needs the search key in Settings")
    facts = website(host) if host else ""
    if key and len(facts) < 400:
        try:
            hits = google.search(key, f'"{host or company}" company', days=3650)
        except google.SearchError as e:
            raise ValueError(str(e))
        facts += "\n" + "\n".join(f"{h['title']}: {h.get('snippet', '')} ({urlsplit(h['link']).hostname})" for h in hits)
    if len(facts.strip()) < 40:
        raise ValueError(f"could not read anything about {company}. Check the spelling, or type its website")
    return facts


def usable(searches):
    """Only searches Google will understand: one site, balanced quotes, not too long."""
    return [q for q in searches if "site:" in q and len(q.split()) <= MAX_WORDS and q.count('"') % 2 == 0]


def angles(pack, store, client):
    """New searches, written from what real buyers said and from which searches worked."""
    good, skipped = store.examples(pack["name"])
    tried = {**dict.fromkeys(packs.searches(pack)), **{q: r for q, r in store.searches(pack["name"]).items()}}
    if not good:
        return []
    listed = "\n".join((f"{r['found']} posts, {r['leads']} leads: " if r else "not measured: ") + q for q, r in sorted(tried.items(), key=lambda t: -t[1]["leads"] if t[1] else 0))
    user = "\n\n".join([judge.fence("product", pack["sells"]), judge.fence("found", "\n---\n".join(t[:300] for t in good), limit=9000),
                        judge.fence("skipped", "\n---\n".join(t[:200] for t in skipped), limit=3000), judge.fence("searches", listed, limit=14000)])
    got = judge.ask(client, judge.prompt("angles_prompt.md"), user, {"searches": list})["searches"]
    known = {q.lower() for q in tried}
    return [q for q in dict.fromkeys(usable(got)) if q.lower() not in known][:6]


def build(company, client, say=lambda *a, **k: None):
    """Learn the company, write its searches and save them as a pack."""
    company = " ".join(str(company).split())[:80]
    if len(company) < 2:
        raise ValueError("type a company name or website")
    say(f"Reading about {company}", phase="learn")
    facts = read_up(company, settings.key("serper"))
    say("Writing the searches", phase="write")
    got = judge.ask(client, judge.prompt("scout_prompt.md"), judge.fence("company", company) + "\n\n" + judge.fence("text", facts, limit=5000), FIELDS)
    if not got["sells"]:
        raise ValueError(f"could not tell what {company} sells. Try its website, or describe it in Packs")
    got["nouns"], got["rivals"] = ([t.replace('"', "") for t in got[k] if len(t) <= 40] for k in ("nouns", "rivals"))
    written = dict.fromkeys(q for signal in SIGNALS for q in got.pop(signal))
    got["google"] = usable(written)
    name = packs.slug(re.sub(r"^(https?://)?(www\.)?", "", company.lower()).split("/")[0].split(".")[0])
    if name in packs.available():
        if packs.is_custom(name):
            got["facts"] = packs.find(name).get("facts", "")  # keep what the user wrote
        else:
            name += "-buyers"
    return packs.save({**got, "name": name, "company": company})
