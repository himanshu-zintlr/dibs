"""Collect a wide, unfiltered sample to label. One thread per site, one request at a time per site."""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))
from dibs.sources import SOURCES

TOPICS = {
    "b2b-data": ['"data provider" leads', '"data vendor"', '"b2b data"', '"lead database"', '"email finder"',
                 '"alternative to ZoomInfo"', '"Apollo.io"', '"contact data" sales', '"lead list" buy', '"company data" API recommend'],
    "crm-sales": ['"looking for a CRM"', '"recommend a CRM"', '"CRM recommendations"', '"which CRM"', '"alternative to HubSpot"',
                  '"alternative to Salesforce"', '"cold email" tool recommend', '"what CRM"'],
    "saas-tools": ['"can anyone recommend" software', '"looking for a tool"', '"recommend a tool"', '"alternatives to Jira"',
                   '"looking for software"', '"looking for a vendor"', '"looking for a SaaS"', '"any recommendations for" platform'],
    "agency": ['"looking for an agency"', '"recommend an agency"', '"looking for a freelancer"', '"RFP" agency proposals'],
}


def run(source):
    since, out, errors = time.time() - 365 * 86400, [], []
    for topic, queries in TOPICS.items():
        for q in queries:
            try:
                out += [dict(p.to_dict(), topic=topic, query=q) for p in SOURCES[source](q, since, 25)]
            except Exception as e:
                errors.append(f"{source} {q}: {e}")
            time.sleep(0.4)
    return out, errors


if __name__ == "__main__":
    seen, rows = set(), []
    with ThreadPoolExecutor(2) as pool:
        for out, errors in pool.map(run, ("hackernews", "bluesky")):
            print(*errors, sep="\n")
            for r in out:
                key = " ".join(r["text"].lower().split())[:160]
                if key and key not in seen:
                    seen.add(key)
                    rows.append(r)
    Path(__file__).with_name("corpus.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")
    from collections import Counter
    print(len(rows), Counter((r["source"], r["topic"]) for r in rows))
