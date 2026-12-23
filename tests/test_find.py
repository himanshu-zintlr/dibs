import io
import json
import sqlite3
import time
import urllib.error
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from dibs import hunt, judge, packs, scoring, scout, server, settings
from dibs.sources import google
from dibs.store import Store
from test_ui import app, client, reply, wait  # noqa: F401

KEY = "serper-test-0123456789"
NOW = datetime(2026, 12, 23, tzinfo=timezone.utc)
SEARCHES = ['site:reddit.com (intitle:zendesk OR intitle:freshdesk) (alternative OR cheaper)', 'site:linkedin.com/posts "help desk" "please suggest"']
PLAN = {"sells": "Help desk software for small shops", "country": "IN", "leaving": SEARCHES[:1], "rivals": ["Zendesk"], "nouns": ['help "desk"'], "asking": [SEARCHES[1], "no site here", 'site:x.com "unclosed', "site:x.com " + "word " * 40],
        "queries": ['"help desk"'], "need": ["help desk", "Zendesk"], "boost": [], "exclude": [], "patrol": []}


def hit(title, link="https://www.reddit.com/r/a/comments/1/x", snippet="words", **more):
    return {"title": title, "link": link, "snippet": snippet, **more}


class Serper:
    def __init__(self, hits=(), fail=None):
        self.hits, self.fail, self.sent = list(hits), fail, []

    def __call__(self, req, timeout):
        self.sent.append(json.loads(req.data))
        if self.fail:
            raise urllib.error.HTTPError(req.full_url, self.fail[0], "", {}, io.BytesIO(self.fail[1]))
        return io.BytesIO(json.dumps({"organic": self.hits}).encode())


def test_dates_are_read_or_left_blank_never_guessed():
    url = "https://www.linkedin.com/posts/someone_topic-activity-7541026023224721408-AbCd"
    assert google.posted(url, "", NOW).startswith("2026-12-")
    assert google.posted("https://reddit.com/x", "4 days ago", NOW).startswith("2026-12-19")
    assert google.posted("https://reddit.com/x", "Dec 11, 2026", NOW).startswith("2026-12-11")
    for odd in ("", None, "yesterday-ish"):
        assert google.posted("https://reddit.com/x", odd, NOW) == ""


def test_site_names_even_when_google_hides_the_address():
    hidden = "https://www.google.com/goto?url=abc"
    assert google.site_of(hidden, "site:reddit.com/r/sales x") == "reddit"
    assert google.site_of(hidden, "(site:quora.com OR site:x.com) x") == "web"
    assert google.site_of("https://in.linkedin.com/posts/a") == "linkedin"
    assert google.site_of("https://notreddit.com/a") == "notreddit.com"


def test_same_post_is_kept_once_with_its_real_address():
    web = Serper([hit("Zendesk alternative? : r/a", "https://www.google.com/goto?url=1"), hit("Zendesk alternative?"), hit("Ann's Post", snippet="one"), hit("Ann's Post", snippet="two")])
    posts, problems = google.collect(SEARCHES, 30, KEY, "in", opener=web)[:2]
    assert len(posts) == 3 and not problems
    assert "google.com" not in next(p.url for p in posts if "Zendesk" in p.text)
    assert {(s["tbs"], s["gl"]) for s in web.sent} == {("qdr:m", "in")}


@pytest.mark.parametrize("code,body,word", [(403, b"", "rejected"), (400, b'{"message":"Not enough credits"}', "used up"), (500, b"", "500")])
def test_bad_search_key_costs_one_request(code, body, word):
    web = Serper(fail=(code, body))
    posts, problems = google.collect(SEARCHES * 5, 30, KEY, opener=web)[:2]
    assert posts == [] and word in problems[0] and KEY not in problems[0] and len(web.sent) == 1


def test_no_date_and_no_reply_count_earn_no_points():
    post = google.parse(hit("Which help desk should we buy?"))
    _, why = scoring.score(post, {"need": ["help desk"]})
    assert not any(w in " ".join(why) for w in ("fresh", "replies", "this week"))


def test_company_becomes_a_pack_and_keeps_your_facts(monkeypatch):
    monkeypatch.setattr(scout, "website", lambda host: "Acme makes help desk software for small shops. " * 20)
    c, web = client(reply(json.dumps(PLAN)), reply(json.dumps(PLAN)))
    pack = scout.build("https://www.acme.com/pricing", c)
    assert pack["name"] == "acme" and sorted(pack["google"]) == sorted(SEARCHES) and pack["country"] == "in"
    packs.save({**pack, "facts": "Starts at $9"})
    assert scout.build("acme.com", c)["facts"] == "Starts at $9"


def test_company_problems_are_plain(monkeypatch):
    with pytest.raises(ValueError, match="website"):
        scout.build("Acme", None)
    monkeypatch.setattr(scout, "website", lambda host: "")
    with pytest.raises(ValueError, match="could not read"):
        scout.build("acme.com", None)
    monkeypatch.setattr(scout, "website", lambda host: "words " * 100)
    with pytest.raises(ValueError, match="could not tell"):
        scout.build("acme.com", client(reply(json.dumps({**PLAN, "sells": ""})))[0])


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "192.168.1.1", "169.254.169.254"])
def test_never_reads_the_local_network(host):
    def boom(*a, **k):
        raise AssertionError("opened a private address")
    assert scout.website(host, boom) == ""


def items(*labels):
    return reply(json.dumps({"items": [{"n": i, "label": x, "wants": "w", "must_haves": []} for i, x in enumerate(labels)]}))


def test_web_posts_are_checked_against_the_product_and_progress_is_kept():
    pack, store = {**PLAN, "name": "acme"}, Store()
    posts = [google.parse(hit(f"Customer mail is chaos {i}")) for i in range(25)]
    c, web = client(items(*["asking"] * 20), 402)
    with pytest.raises(judge.JudgeError):
        hunt.triage(posts, pack, store, True, c)
    assert len(store.leads(limit=100)) == 20  # the first batch survives the failure
    sent = web.sent[0][1]["messages"]
    assert PLAN["sells"] in sent[1]["content"] and "You sort search results" in sent[0]["content"]
    c, web = client(items(*["no"] * 5))
    assert hunt.triage(posts, pack, store, True, c)[1] == 5
    assert hunt.triage(posts, pack, Store(), False)[0] == []  # free rules still need a keyword


def test_find_from_the_app(app, monkeypatch):  # noqa: F811
    assert app("/api/find", {"company": "acme.com"})[0] == 400  # no AI yet
    settings.save(provider="deepseek", deepseek_key="sk-test-0123456789abcdef")
    assert app("/api/settings", {"serper_key": KEY})[0] == 200
    assert app("/api/find", {"company": " "})[0] == 400
    monkeypatch.setattr(scout, "website", lambda host: "Acme makes help desk software. " * 30)
    monkeypatch.setattr(hunt, "collect", lambda *a: ([], []))
    asked = []
    monkeypatch.setattr(google, "collect", lambda queries, days, key, country, page: asked.append((days, page, key)) or ([google.parse(hit("Best help desk for a shop?"), within="month")], [], []))
    monkeypatch.setattr(judge, "make_client", lambda p=None: client(reply(json.dumps(PLAN)), items("problem"))[0])
    assert app("/api/find", {"company": "acme.com"})[0] == 200
    assert wait(app)["result"]["leads"] == 1 and asked == [(30, 1, KEY), (365, 1, KEY)]
    state = app("/api/state")[1]
    assert state["pack"] == "acme" and state["leads"][0]["source"] == "reddit" and state["leads"][0]["replies"] is None
    assert state["leads"][0]["stage"] == "problem" and state["leads"][0]["within"] == "month"
    assert state["ready"]["serper"] and KEY not in json.dumps(state)


def test_hourly_hunts_leave_google_alone(monkeypatch):
    calls = []
    monkeypatch.setattr(server.Hunter, "start", lambda self, name, days, **k: calls.append(k["web"]))
    settings.save(pack="crm", auto_minutes=60)
    naps = iter([None])
    monkeypatch.setattr(time, "sleep", lambda s: next(naps))
    with pytest.raises(StopIteration):
        server.Hunter().repeat()
    assert calls == [False]


def fake_google(monkeypatch, per_search=9):
    """Every search finds new people, on every page."""
    rounds = []

    def collect(queries, days, key, country="", page=1):
        rounds.append((len(queries), days, page))
        return [google.parse(hit(f"{q} {days} {page} {i}"), within="month") for q in queries for i in range(per_search)], [], list(queries)
    monkeypatch.setattr(google, "collect", collect)
    monkeypatch.setattr(hunt, "collect", lambda *a: ([], []))
    return rounds


def judge_as(monkeypatch, label):
    monkeypatch.setattr(judge, "second_look", lambda texts, client, sells: [""] * len(texts))
    monkeypatch.setattr(judge, "judge_many", lambda texts, client, sells="": [SimpleNamespace(label=label, wants="w", must_haves=[], reason="r") for _ in texts])


def test_deep_hunt_stops_at_the_goal_or_the_search_limit(monkeypatch):
    pack, rounds = {**PLAN, "name": "acme", "nouns": ["help desk", "ticketing"], "rivals": ["Zendesk"]}, fake_google(monkeypatch)
    judge_as(monkeypatch, "asking")
    store = Store()
    got = hunt.deep(pack, store, object(), KEY)
    assert got["leads"] >= hunt.GOAL and len(rounds) == 1
    before, told = store.count("acme"), {}
    assert hunt.deep(pack, store, object(), KEY, lambda *a, **k: told.update(k))["swept"] and told["goal"] == before + 50  # Find more still looks
    rounds.clear()
    judge_as(monkeypatch, "no")
    got = hunt.deep({**pack, "name": "other", "nouns": [f"thing {i}" for i in range(10)]}, Store(), object(), KEY)
    assert got["leads"] == 0 and got["searches"] <= hunt.MAX_SEARCHES and len(rounds) > 1
    assert sum(r[0] for r in rounds) == got["searches"]


def test_deep_hunt_can_be_stopped(monkeypatch):
    rounds = fake_google(monkeypatch)
    judge_as(monkeypatch, "no")
    hunt.deep({**PLAN, "name": "acme", "nouns": ["help desk"]}, Store(), object(), KEY, stop=lambda: bool(rounds))
    assert len(rounds) == 1


def test_a_busy_ai_loses_a_batch_not_the_hunt(monkeypatch):
    calls = []

    def flaky(texts, client, sells=""):
        calls.append(1)
        if len(calls) == 2:
            raise judge.JudgeError("Gemini is too busy right now")
        return [SimpleNamespace(label="maybe", wants="w", must_haves=[], reason="r") for _ in texts]
    monkeypatch.setattr(judge, "judge_many", flaky)
    posts, store, problems = [google.parse(hit(f"Post {i}")) for i in range(60)], Store(), []
    assert len(hunt.triage(posts, {**PLAN, "name": "acme"}, store, True, None, problems=problems)[0]) == 40
    assert "next time" in problems[0]
    assert len(hunt.triage(posts, {**PLAN, "name": "acme"}, store, True, None)[0]) == 20  # and next time it is read


def test_leads_from_an_older_dibs_are_kept_and_sorted_again(tmp_path, monkeypatch):
    path = tmp_path / "old.db"
    db = sqlite3.connect(path)
    db.executescript("CREATE TABLE leads (n INTEGER PRIMARY KEY, id TEXT NOT NULL, pack TEXT NOT NULL, source TEXT, url TEXT, author TEXT, text TEXT, created_at TEXT, replies INTEGER,"
                     " score INTEGER, why TEXT, wants TEXT, must_haves TEXT, ai INTEGER, found_at TEXT, status TEXT DEFAULT 'new', claimed_at TEXT, alerted INTEGER DEFAULT 0, UNIQUE(id, pack));"
                     "CREATE TABLE seen (id TEXT, pack TEXT, PRIMARY KEY(id, pack));")
    good, bad = google.parse(hit("Good")), google.parse(hit("Bad"))
    for p, status in ((good, "claimed"), (bad, "new")):
        db.execute("INSERT INTO leads (id, pack, text, score, why, wants, must_haves, status) VALUES (?, 'acme', ?, 40, '[]', '', '[]', ?)", (p.id, p.text, status))
        db.execute("INSERT INTO seen VALUES (?, 'acme')", (p.id,))
    db.commit()
    db.close()
    store = Store(path)
    assert store.count("acme") == 2 and store.leads("claimed")[0]["stage"] == "asking"
    judge_as(monkeypatch, "no")
    hunt.triage([good, bad], {**PLAN, "name": "acme"}, store)
    assert [r["text"] for r in store.leads("claimed")] == [good.text] and store.leads() == []  # a claimed lead is never removed


def test_vendor_and_provider_are_both_searched():
    assert 'site:linkedin.com/posts "looking for" ("data vendor" OR "data provider")' in packs.searches({"nouns": ["data provider"]})


def test_every_built_in_pack_has_enough_searches():
    for name in packs.available():
        made = packs.searches(packs.find(name))
        assert len(made) >= 40 and all(q.count('"') % 2 == 0 and len(q.split()) <= 32 and "site:" in q for q in made), name
