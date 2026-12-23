import re
from concurrent.futures import ThreadPoolExecutor

from . import intent, judge, packs, scoring
from .sources import SOURCES

# Same wide net the AI check was tested behind (see eval/RESULTS.md).
MAYBE = re.compile(r"\?|recommend|looking|need|seeking|suggest|anyone|alternative", re.I)


def collect(pack, since_ts, sources=SOURCES, limit=50):
    """One thread per site, one request at a time per site. A failing site is reported, not retried around."""
    def one(name):
        posts, errors = [], []
        for query in pack["queries"]:
            try:
                posts += sources[name](query, since_ts, limit)
            except Exception as e:
                errors.append(f"{name}: {e}")
                break
        return posts, errors

    found, problems = {}, []
    with ThreadPoolExecutor(max(1, len(sources))) as pool:
        for posts, errors in pool.map(one, sources):
            found.update({p.id: p for p in posts})
            problems += errors
    return list(found.values()), problems


def triage(posts, pack, store, use_ai=True, client=None, force=False):
    """Score posts and save the leads. Returns (saved rows, how many were judged)."""
    fresh = [p for p in posts if force or (store.is_new(p.id, pack["name"]) and MAYBE.search(p.text) and packs.fit(pack, p.text))]
    answers = judge.judge_many([p.text for p in fresh], client) if use_ai and fresh else [None] * len(fresh)
    saved = []
    for post, ai in zip(fresh, answers):
        if use_ai and ai is None:
            continue  # the AI skipped it: leave it unseen so the next hunt asks again
        # A person picked every forced (pasted) post, so the free rules do not overrule them.
        keep = ai.label == "work" if use_ai else force or intent.judge(post.text).buyer
        if keep:
            total, why = scoring.score(post, pack, ai)
            saved.append(store.add(post, pack["name"], total, why, ai))
        if keep or use_ai:  # rules-only rejects stay unseen, so turning AI on later can still find them
            store.mark_seen(post.id, pack["name"])
    return saved, len(fresh)
