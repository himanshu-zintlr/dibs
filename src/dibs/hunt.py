import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from . import intent, judge, packs, scoring, scout
from .sources import SOURCES, google
from .models import Post
from .store import STAGES, now

GOAL = 100  # leads to aim for in a full hunt
MAX_SEARCHES = 180  # and the most search credits it may spend getting there
DAILY = 30  # search credits for one refresh
SHELF = 200  # posts from the library to read in one refresh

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


def collect_web(pack, days, key):
    """One quick pass over the pack's Google searches. Needs a search key."""
    return google.collect(packs.searches(pack), days, key, pack.get("country", ""))[:2] if key else ([], [])


def worth_reading(post, pack, use_ai):
    # Google already matched these to the searches, so with AI they skip the keyword filter and are checked against the product instead.
    return use_ai and post.id.startswith("web:") or bool(MAYBE.search(post.text) and packs.fit(pack, post.text))


def triage(posts, pack, store, use_ai=True, client=None, force=False, say=lambda *a, **k: None, stop=lambda: False, problems=None):
    """Sort posts and save the leads batch by batch, so a failure keeps what was found. Returns (saved rows, how many were read).
    A busy AI may lose two batches (they stay unseen, so the next hunt reads them); anything worse raises JudgeError."""
    fresh = [p for p in posts if force or (store.is_new(p.id, pack["name"]) and worth_reading(p, pack, use_ai))]
    groups = [[p for p in fresh if p.id.startswith("web:") == web] for web in (False, True)]
    batches = [group[i:i + judge.BATCH] for group in groups for i in range(0, len(group), judge.BATCH)]
    saved, read, failed = [], 0, []

    def ask(batch):
        if not use_ai:
            return [None] * len(batch)
        web = batch[0].id.startswith("web:")
        return judge.judge_many([p.text for p in batch], client, **({"sells": pack["sells"]} if web else {}))

    def keep(batch, answers):
        for post, ai in zip(batch, answers):
            if use_ai and ai is None:
                continue  # the AI skipped it: leave it unseen so the next hunt asks again
            # A person picked every forced (pasted) post, so the free rules do not overrule them.
            if ai.label in STAGES if use_ai else force or intent.judge(post.text).buyer:
                total, why = scoring.score(post, pack, ai)
                saved.append(store.add(post, pack["name"], total, why, ai))
                if force:
                    store.doubt(saved[-1]["n"], "")  # a person picked it, so nothing second-guesses it
            elif use_ai:
                store.drop_missing(post.id, pack["name"])
            if use_ai:  # rules-only rejects stay unseen, so turning AI on later can still find them
                store.mark_seen(post.id, pack["name"])
            elif saved and saved[-1]["id"] == post.id:
                store.mark_seen(post.id, pack["name"])

    if batches:  # the first one alone: a bad key should cost one request
        keep(batches[0], ask(batches[0]))
        read = len(batches[0])
        say(read=read, of=len(fresh))
    with ThreadPoolExecutor(3) as pool:
        jobs = {pool.submit(ask, b): b for b in batches[1:]}
        for job in as_completed(jobs):
            if stop():
                pool.shutdown(wait=False, cancel_futures=True)
                break
            try:
                keep(jobs[job], job.result())
            except judge.JudgeError as e:
                failed.append(str(e))
                if not re.search("too busy|unreadable|broken answer", str(e)) or len(failed) > 2:
                    pool.shutdown(wait=False, cancel_futures=True)
                    raise
            read += len(jobs[job])
            say(read=read, of=len(fresh))
    if failed and problems is not None:
        problems.append(f"the AI had trouble, so {len(failed)} batches of posts are left for next time")
    return saved, len(fresh)


def check(pack, store, client, problems, say=lambda *a, **k: None, stop=lambda: False):
    """A second look at everyone on the list who has not had one. Doubtful people are set aside with a reason, never deleted.
    Leads saved while the AI was off get their first look here too."""
    for ai in (0, 1):
        _look([r for r in store.unchecked(pack["name"]) if r["ai"] == ai], pack, store, client, problems, say, stop)


def _look(rows, pack, store, client, problems, say, stop):
    done, tasks = 0, [rows[i:i + judge.BATCH] for i in range(0, len(rows), judge.BATCH)]

    def ask(batch):
        look = judge.judge_many if not batch[0]["ai"] else judge.second_look
        return look([r["text"] for r in batch], client, pack["sells"])

    if not rows or stop():
        return
    say("Taking a second look", read=0, of=len(rows))
    with ThreadPoolExecutor(3) as pool:
        jobs = {pool.submit(ask, b): b for b in tasks}
        for job in as_completed(jobs):
            if stop():
                pool.shutdown(wait=False, cancel_futures=True)
                break
            try:
                answers = job.result()
            except judge.JudgeError as e:
                problems.append("the AI had trouble with a second look, so some people wait for the next one")
                if not re.search("too busy|unreadable|broken answer", str(e)):
                    pool.shutdown(wait=False, cancel_futures=True)
                    break
                continue
            for row, a in zip(jobs[job], answers):
                if a is None:
                    continue
                if isinstance(a, str):
                    store.doubt(row["n"], a)
                elif a.label in STAGES:
                    post = Post(row["id"], row["source"], row["url"], row["author"], row["text"], row["created_at"], row["replies"], within=row["within"] or "")
                    store.add(post, pack["name"], *scoring.score(post, pack, a), a)
                else:
                    store.doubt(row["n"], "The AI does not think they need this.")
            done += len(jobs[job])
            say(read=done, of=len(rows))


def deep(pack, store, client, key, say=lambda *a, **k: None, stop=lambda: False, goal=GOAL):
    """Keep digging until the pack has `goal` leads: newest first, then further down the results, then back to a year ago."""
    use_ai, queries, spent = client is not None, packs.searches(pack) if key else [], 0
    problems, swept, new, full, began = [], 0, 0, [], now().isoformat()
    have = store.count(pack["name"])
    goal = goal if have < goal else have + goal // 2  # already there: go for half as many again
    say(goal=goal)

    def sort(posts):
        nonlocal swept, new
        swept += len(posts)
        store.keep(posts)
        say("Reading what they wrote", phase="read", swept=swept, read=0, of=0)
        saved = triage(posts, pack, store, use_ai, client, say=say, stop=stop, problems=problems)[0]
        if use_ai and saved:
            check(pack, store, client, problems, say, stop)
        found = store.found_since(pack["name"], began)  # not the ones it only looked at again, or set aside
        new = len(found)
        return [r for r in saved if r["id"] in found]

    def google_round(which, days, page, step):
        nonlocal spent, full
        which = which[:max(0, MAX_SEARCHES - spent)]
        if not which or stop() or store.count(pack["name"]) >= goal:
            return
        say(step, phase="search")
        posts, trouble, more = google.collect(which, days, key, pack.get("country", ""), page)
        spent += len(which) if posts or not trouble else 1
        problems.extend(trouble)
        full = more
        saved = sort(posts)
        if posts or not trouble:
            store.learn(pack["name"], which, posts, saved)

    say("Searching the last month", phase="search")
    google_round(queries, 30, 1, "Searching the last month")
    if not any("Google" in p for p in problems):
        google_round(full, 30, 2, "Looking further down the results")
        google_round(queries, 365, 1, "Going back a year")
        google_round(full, 365, 2, "Going back a year, further down")
    if not stop() and store.count(pack["name"]) < goal:
        say("Searching Hacker News, Bluesky and Stack Exchange", phase="search")
        posts, trouble = collect(pack, time.time() - 365 * 86400)
        problems.extend(trouble)
        sort(posts)
    return {"swept": swept, "leads": new, "searches": spent, "problems": sorted(set(problems))}


def plan(pack, store, budget=DAILY):
    """Which searches to run today: new ideas first (dropped after three tries without a lead), then the ones that find people, then the ones that have waited longest."""
    known = store.searches(pack["name"])
    pool = list(dict.fromkeys(packs.searches(pack) + [q for q, r in known.items() if r["ai"] and (r["leads"] or r["runs"] < 3)]))
    ideas = [q for q in pool if q in known and known[q]["ai"] and not known[q]["runs"]][:6]

    def rate(q):
        return (known[q]["leads"] + .5) / (known[q]["runs"] + 1) if q in known else .5
    best = sorted((q for q in pool if q not in ideas), key=rate, reverse=True)
    waited = sorted(best, key=lambda q: (known[q]["last_at"] or "") if q in known else "")
    picks = ideas + best[:max(0, budget * 2 // 3 - len(ideas))]
    return (picks + [q for q in waited if q not in picks])[:budget]


def reach(query, known):
    """How far back a search must look to miss nothing since it last ran. Two spare days, because Google can be slow to notice a post."""
    last = known[query]["last_at"] if query in known else None
    gone = (now() - datetime.fromisoformat(last)).total_seconds() / 86400 + 2 if last else 30
    return 7 if gone <= 7 else 30


def refresh(pack, store, client, key, say=lambda *a, **k: None, stop=lambda: False, since=None):
    """Who is new since last time? Free places first, then a few well-chosen Google searches."""
    use_ai, name, problems, swept, new, spent, began = client is not None, pack["name"], [], 0, 0, 0, now().isoformat()

    def sort(posts):
        nonlocal new
        posts = [p for p in posts if not store.has(p.id, name)]  # people already on the list stay as they are
        say("Reading what they wrote", swept=swept, read=0, of=0)
        saved = triage(posts, pack, store, use_ai, client, say=say, stop=stop, problems=problems)[0]
        if use_ai and saved:
            check(pack, store, client, problems, say, stop)
        found = store.found_since(name, began)
        new = len(found)
        return [r for r in saved if r["id"] in found]

    say("Checking what dibs has already seen", phase="library")
    if use_ai and store.unchecked(name):
        check(pack, store, client, problems, say, stop)
    words = {**pack, "need": list(dict.fromkeys(pack["need"] + (pack.get("nouns") or [])))}
    sort([p for p in store.library(name) if packs.fit(words, p.text)][:SHELF])

    if not stop():
        say("Searching the open sites", phase="open")
        since = max(since or 0, time.time() - 30 * 86400) - 2 * 86400
        posts, trouble = collect(pack, since)
        problems += trouble
        swept += len(posts)
        store.keep(posts)
        sort(posts)

    if key and not stop():
        if use_ai:
            say("Thinking of new places to look", phase="think")
            try:
                store.add_searches(name, scout.angles(pack, store, client))
            except judge.JudgeError:
                pass  # no new ideas today; the known searches still run
        known, chosen = store.searches(name), plan(pack, store)
        for days in (7, 30):
            batch = [q for q in chosen if reach(q, known) == days]
            if not batch or stop():
                continue
            say("Searching LinkedIn, Reddit and the rest", phase="google", read=0, of=0)
            posts, trouble, _ = google.collect(batch, days, key, pack.get("country", ""))
            problems += trouble
            if trouble and not posts:
                spent += 1
                break
            spent += len(batch)
            swept += len(posts)
            store.keep(posts)
            store.learn(name, batch, posts, sort(posts))
    return {"swept": swept, "leads": new, "searches": spent, "problems": sorted(set(problems))}
