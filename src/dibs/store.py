import json
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import Post

STAGES = {"work": "asking", "asking": "asking", "problem": "problem", "maybe": "maybe"}  # AI label -> group in the app

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
  n INTEGER PRIMARY KEY, id TEXT NOT NULL, pack TEXT NOT NULL, source TEXT, url TEXT, author TEXT, text TEXT,
  created_at TEXT, replies INTEGER, score INTEGER, why TEXT, wants TEXT, must_haves TEXT, ai INTEGER,
  found_at TEXT, status TEXT DEFAULT 'new', claimed_at TEXT, alerted INTEGER DEFAULT 0,
  stage TEXT DEFAULT 'asking', fit TEXT DEFAULT '', within TEXT DEFAULT '', doubt TEXT, UNIQUE(id, pack));
CREATE TABLE IF NOT EXISTS drafts (n INTEGER PRIMARY KEY, reply TEXT, gaps TEXT);
CREATE TABLE IF NOT EXISTS seen (id TEXT, pack TEXT, PRIMARY KEY(id, pack));
CREATE TABLE IF NOT EXISTS searches (
  pack TEXT, query TEXT, runs INTEGER DEFAULT 0, found INTEGER DEFAULT 0, leads INTEGER DEFAULT 0, last_at TEXT, ai INTEGER DEFAULT 0, PRIMARY KEY(pack, query));
"""
LIBRARY = """
CREATE TABLE posts (id TEXT PRIMARY KEY, source TEXT, url TEXT, author TEXT, text TEXT, created_at TEXT, replies INTEGER, within TEXT, found_at TEXT);
CREATE TABLE runs (n INTEGER PRIMARY KEY, pack TEXT, kind TEXT, started_at TEXT, swept INTEGER, leads INTEGER, searches INTEGER, error TEXT);
"""
GRAVE_HOURS = 72


def home():
    path = Path(os.environ.get("DIBS_HOME") or Path.home() / ".dibs")
    path.mkdir(parents=True, exist_ok=True)
    return path


def now():
    return datetime.now(timezone.utc)


class Store:
    def __init__(self, path=None):
        self.db = sqlite3.connect(str(path or home() / "dibs.db"))
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")  # quick saves, and the app can read while a hunt writes
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        if "stage" not in {r["name"] for r in self.db.execute("PRAGMA table_info(leads)")}:  # made by an older dibs
            with self.db:
                for column in ("stage TEXT DEFAULT 'asking'", "fit TEXT DEFAULT ''", "within TEXT DEFAULT ''"):
                    self.db.execute("ALTER TABLE leads ADD COLUMN " + column)
                self.db.execute("DELETE FROM seen WHERE id LIKE 'web:%'")  # sort these again, now that there are groups

        if "doubt" not in {r["name"] for r in self.db.execute("PRAGMA table_info(leads)")}:  # empty: not checked twice yet, '': fine, words: why it is doubtful
            with self.db:
                self.db.execute("ALTER TABLE leads ADD COLUMN doubt TEXT")
        if not self.db.execute("SELECT 1 FROM sqlite_master WHERE name='runs'").fetchone():  # start the library with what is already here
            self.db.executescript("BEGIN;" + LIBRARY + "INSERT OR IGNORE INTO posts SELECT id, source, url, author, text, created_at, replies, within, found_at FROM leads;"
                                  "INSERT INTO runs (pack, kind, started_at, swept, leads, searches, error) SELECT pack, 'deep', max(found_at), 0, 0, 0, '' FROM leads GROUP BY pack; COMMIT;")

    # The library: every post any hunt has seen, so one pack's search helps all the others.
    def keep(self, posts):
        with self.db:
            self.db.executemany("INSERT INTO posts VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET text=excluded.text, author=excluded.author WHERE length(excluded.text) > length(text)",
                                [(p.id, p.source, p.url, p.author, p.text, p.created_at, p.replies, p.within, now().isoformat()) for p in posts])

    def library(self, pack):
        """Posts this pack has not looked at yet, newest first. "In the last month" stops being true, so an older find only counts as this year."""
        week = (now() - timedelta(days=7)).isoformat()
        rows = self.db.execute("SELECT * FROM posts p WHERE NOT EXISTS (SELECT 1 FROM seen s WHERE s.id=p.id AND s.pack=?) ORDER BY found_at DESC", (pack,))
        return [Post(r["id"], r["source"], r["url"], r["author"], r["text"], r["created_at"], r["replies"],
                     within="year" if r["within"] and r["found_at"] < week else r["within"] or "") for r in rows]

    def look_up(self, words, limit=50):
        words = words.split()[:10]
        where = " AND ".join(["text LIKE ? ESCAPE '!'"] * len(words)) or "1"
        return self.db.execute(f"SELECT * FROM posts WHERE {where} ORDER BY found_at DESC LIMIT ?",
                               (*("%" + re.sub("([!%_])", r"!\1", w) + "%" for w in words), limit)).fetchall()

    # What each search has found so far, so the daily refresh can spend its searches well.
    def searches(self, pack):
        return {r["query"]: r for r in self.db.execute("SELECT * FROM searches WHERE pack=?", (pack,))}

    def add_searches(self, pack, queries):
        with self.db:
            self.db.executemany("INSERT OR IGNORE INTO searches (pack, query, ai) VALUES (?,?,1)", [(pack, q) for q in queries])

    def learn(self, pack, queries, posts, leads):
        via, at = {p.id: p.via for p in posts}, now().isoformat()
        won = [via.get(r["id"]) for r in leads]
        got = list(via.values())
        with self.db:
            self.db.executemany("INSERT INTO searches (pack, query, runs, found, leads, last_at) VALUES (?,?,1,?,?,?) ON CONFLICT(pack, query) DO UPDATE SET"
                                " runs=runs+1, found=found+excluded.found, leads=leads+excluded.leads, last_at=excluded.last_at",
                                [(pack, q, got.count(q), won.count(q), at) for q in queries])

    def examples(self, pack):
        """What good and bad leads look like for this pack: replied to first, then people asking."""
        def texts(where, limit):
            return [r["text"] for r in self.db.execute(f"SELECT text FROM leads WHERE pack=? AND {where} LIMIT {limit}", (pack,))]
        return texts("status!='dropped' AND stage!='maybe' AND COALESCE(doubt,'')='' ORDER BY status='claimed' DESC, stage='asking' DESC, n DESC", 30), texts("status='dropped' ORDER BY n DESC", 12)

    def log(self, pack, kind, started_at, result=None, error=""):
        r = result or {}
        with self.db:
            self.db.execute("INSERT INTO runs (pack, kind, started_at, swept, leads, searches, error) VALUES (?,?,?,?,?,?,?)",
                            (pack, kind, started_at, r.get("swept", 0), r.get("leads", 0), r.get("searches", 0), error))

    def last_runs(self):
        return {r["pack"]: dict(r) for r in self.db.execute("SELECT * FROM runs WHERE n IN (SELECT max(n) FROM runs GROUP BY pack)")}

    def close(self):
        self.db.close()

    def draft(self, n):
        return self.db.execute("SELECT reply, gaps FROM drafts WHERE n=?", (n,)).fetchone()

    def save_draft(self, n, reply, gaps):
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO drafts VALUES (?,?,?)", (n, reply, json.dumps(gaps)))

    def is_new(self, post_id, pack):
        return not self.db.execute("SELECT 1 FROM seen WHERE id=? AND pack=?", (post_id, pack)).fetchone()

    def mark_seen(self, post_id, pack):
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO seen VALUES (?,?)", (post_id, pack))

    def add(self, post: Post, pack, score, why, ai=None):
        with self.db:
            self.db.execute(
                "INSERT INTO leads (id,pack,source,url,author,text,created_at,replies,score,why,wants,must_haves,ai,found_at,stage,fit,within)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id, pack) DO UPDATE SET score=excluded.score, why=excluded.why, wants=excluded.wants,"
                " must_haves=excluded.must_haves, stage=excluded.stage, fit=excluded.fit, within=excluded.within, ai=excluded.ai WHERE status='new'",
                (post.id, pack, post.source, post.url, post.author, post.text, post.created_at, post.replies, score, json.dumps(why),
                 ai.wants if ai else "", json.dumps(ai.must_haves if ai else []), int(bool(ai)), now().isoformat(),
                 STAGES.get(getattr(ai, "label", "work"), "asking") if ai else "maybe", getattr(ai, "reason", "") or "", post.within))
        return self.db.execute("SELECT * FROM leads WHERE id=? AND pack=?", (post.id, pack)).fetchone()

    def has(self, post_id, pack):
        return bool(self.db.execute("SELECT 1 FROM leads WHERE id=? AND pack=?", (post_id, pack)).fetchone())

    def get(self, n):
        return self.db.execute("SELECT * FROM leads WHERE n=?", (n,)).fetchone()

    def doubt(self, n, why):
        """Set someone aside with a reason, or clear them with "". Nobody is ever deleted by the second look."""
        with self.db:
            return self.db.execute("UPDATE leads SET doubt=? WHERE n=? AND status='new'", (why, n)).rowcount

    def unchecked(self, pack, limit=200):
        return self.db.execute("SELECT * FROM leads WHERE pack=? AND status='new' AND doubt IS NULL AND id NOT LIKE 'paste:%' ORDER BY n DESC LIMIT ?", (pack, limit)).fetchall()

    def doubted(self):
        return self.db.execute("SELECT * FROM leads WHERE status='new' AND doubt>'' ORDER BY n DESC LIMIT 1000").fetchall()

    def found_since(self, pack, when):
        return {r["id"] for r in self.db.execute("SELECT id FROM leads WHERE pack=? AND found_at>=? AND status!='dropped' AND COALESCE(doubt,'')=''", (pack, when))}

    def leads(self, status="new", limit=20):
        return self.db.execute("SELECT * FROM leads WHERE status=? AND COALESCE(doubt,'')='' ORDER BY score DESC, created_at DESC LIMIT ?", (status, limit)).fetchall()

    def count(self, pack):
        return self.db.execute("SELECT COUNT(*) FROM leads WHERE pack=? AND status!='dropped' AND COALESCE(doubt,'')=''", (pack,)).fetchone()[0]

    def drop_missing(self, post_id, pack):
        """The AI looked again and changed its mind: remove the lead unless the user already acted on it."""
        with self.db:
            self.db.execute("DELETE FROM leads WHERE id=? AND pack=? AND status='new'", (post_id, pack))

    def set_status(self, n, status):
        with self.db:
            return self.db.execute("UPDATE leads SET status=?, claimed_at=? WHERE n=?",
                                   (status, now().isoformat() if status == "claimed" else None, n)).rowcount

    def unalerted(self, minimum):
        return self.db.execute("SELECT * FROM leads WHERE alerted=0 AND status='new' AND COALESCE(doubt,'')='' AND score>=? ORDER BY score DESC", (minimum,)).fetchall()

    def mark_alerted(self, n):
        with self.db:
            self.db.execute("UPDATE leads SET alerted=1 WHERE n=?", (n,))

    def graveyard(self):
        cutoff = (now() - timedelta(hours=GRAVE_HOURS)).isoformat()
        return self.db.execute("SELECT * FROM leads WHERE status='new' AND COALESCE(doubt,'')='' AND found_at<? ORDER BY score DESC", (cutoff,)).fetchall()

    def stats(self):
        rows = self.db.execute("SELECT found_at, claimed_at FROM leads WHERE status='claimed'").fetchall()
        times = [(datetime.fromisoformat(r["claimed_at"]) - datetime.fromisoformat(r["found_at"])).total_seconds() / 60 for r in rows]
        weeks = {datetime.fromisoformat(r["claimed_at"]).date() - timedelta(days=datetime.fromisoformat(r["claimed_at"]).weekday()) for r in rows}
        week = now().date() - timedelta(days=now().weekday())
        week, streak = (week if week in weeks else week - timedelta(days=7)), 0
        while week in weeks:
            streak, week = streak + 1, week - timedelta(days=7)
        return {"claimed": len(rows), "fastest": min(times, default=None), "average": sum(times) / len(times) if times else None,
                "streak": streak, "graveyard": len(self.graveyard())}
