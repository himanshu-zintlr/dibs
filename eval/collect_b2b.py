"""Targeted, all-years sample of B2B-data and CRM conversations from sites with open APIs."""
import gzip
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "src"))
from dibs.models import Post
from dibs.sources import SOURCES

DATA = ['"lead database"', '"leads database"', '"b2b data" provider', '"contact database" sales', '"alternative to ZoomInfo"', '"ZoomInfo alternative"',
        '"alternatives to ZoomInfo"', '"alternative to Apollo.io"', '"email list" buy businesses', '"company data" provider recommend', '"company data" API "looking for"',
        '"data enrichment" recommend', '"Clearbit alternative"', '"alternative to Clearbit"', '"buy leads" recommend', '"where can I" "email list" companies',
        '"find emails" recommend tool', '"lead generation" "anyone recommend"', '"sales leads" "anyone know"', '"ZoomInfo" recommend', '"business data" "looking for"']
CRM = ['"recommend a CRM"', '"looking for a CRM"', '"what CRM do you"', '"which CRM"', '"best CRM for"', '"simple CRM" recommend', '"need a CRM"', '"CRM" "any recommendations"']


def hn_bsky(source):
    out = []
    for topic, queries in (("b2b-data", DATA), ("crm-sales", CRM)):
        for q in queries:
            try:
                out += [dict(p.to_dict(), topic=topic, query=q) for p in SOURCES[source](q, 1262304000, 30)]
            except Exception as e:
                print(source, q, e)
            time.sleep(0.3)
    return out


def stackexchange(_):
    out = []
    for site, topic, q in [("softwarerecs", "crm-sales", "CRM"), ("softwarerecs", "b2b-data", "leads"), ("softwarerecs", "b2b-data", "email addresses companies"),
                           ("opendata", "b2b-data", "company database"), ("opendata", "b2b-data", "business contact email"), ("opendata", "b2b-data", "list of companies")]:
        params = urllib.parse.urlencode({"site": site, "q": q, "pagesize": 20, "order": "desc", "sort": "relevance", "filter": "withbody"})
        req = urllib.request.Request("https://api.stackexchange.com/2.3/search/advanced?" + params, headers={"User-Agent": "dibs-radar/0.0.1", "Accept-Encoding": "gzip"})
        try:
            raw = urllib.request.urlopen(req, timeout=20).read()
            data = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
        except Exception as e:
            print(site, q, e); continue
        for it in data["items"]:
            body = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", it["body"]))).strip()
            when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(it["creation_date"]))
            p = Post(f"se:{site}:{it['question_id']}", "stackexchange", it["link"], "", html.unescape(it["title"]) + "\n" + body, when, it["answer_count"])
            out.append(dict(p.to_dict(), topic=topic, query=q))
        time.sleep(max(0.5, data.get("backoff", 0)))
    return out


if __name__ == "__main__":
    old = {json.loads(l)["id"] for l in (HERE / "corpus.jsonl").read_text(encoding="utf-8").split("\n") if l}
    seen, rows = set(), []
    with ThreadPoolExecutor(3) as pool:
        jobs = [pool.submit(hn_bsky, "hackernews"), pool.submit(hn_bsky, "bluesky"), pool.submit(stackexchange, None)]
        for r in (r for j in jobs for r in j.result()):
            key = " ".join(r["text"].lower().split())[:120]
            if r["id"] not in old and key not in seen:
                seen.add(key); rows.append(r)
    (HERE / "corpus_b2b.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    from collections import Counter
    print(len(rows), Counter((r["source"], r["topic"]) for r in rows))
