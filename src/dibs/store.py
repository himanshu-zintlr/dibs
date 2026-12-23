import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .models import Post

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
  n INTEGER PRIMARY KEY, id TEXT NOT NULL, pack TEXT NOT NULL, source TEXT, url TEXT, author TEXT, text TEXT,
  created_at TEXT, replies INTEGER, score INTEGER, why TEXT, wants TEXT, must_haves TEXT, ai INTEGER,
  found_at TEXT, status TEXT DEFAULT 'new', claimed_at TEXT, alerted INTEGER DEFAULT 0, UNIQUE(id, pack));
CREATE TABLE IF NOT EXISTS drafts (n INTEGER PRIMARY KEY, reply TEXT, gaps TEXT);
CREATE TABLE IF NOT EXISTS seen (id TEXT, pack TEXT, PRIMARY KEY(id, pack));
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
        self.db.executescript(SCHEMA)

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
                "INSERT OR IGNORE INTO leads (id,pack,source,url,author,text,created_at,replies,score,why,wants,must_haves,ai,found_at)"
                " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (post.id, pack, post.source, post.url, post.author, post.text, post.created_at, post.replies, score, json.dumps(why),
                 ai.wants if ai else "", json.dumps(ai.must_haves if ai else []), int(bool(ai)), now().isoformat()))
        return self.db.execute("SELECT * FROM leads WHERE id=? AND pack=?", (post.id, pack)).fetchone()

    def get(self, n):
        return self.db.execute("SELECT * FROM leads WHERE n=?", (n,)).fetchone()

    def leads(self, status="new", limit=20):
        return self.db.execute("SELECT * FROM leads WHERE status=? ORDER BY score DESC, created_at DESC LIMIT ?", (status, limit)).fetchall()

    def set_status(self, n, status):
        with self.db:
            return self.db.execute("UPDATE leads SET status=?, claimed_at=? WHERE n=?",
                                   (status, now().isoformat() if status == "claimed" else None, n)).rowcount

    def unalerted(self, minimum):
        return self.db.execute("SELECT * FROM leads WHERE alerted=0 AND status='new' AND score>=? ORDER BY score DESC", (minimum,)).fetchall()

    def mark_alerted(self, n):
        with self.db:
            self.db.execute("UPDATE leads SET alerted=1 WHERE n=?", (n,))

    def graveyard(self):
        cutoff = (now() - timedelta(hours=GRAVE_HOURS)).isoformat()
        return self.db.execute("SELECT * FROM leads WHERE status='new' AND found_at<? ORDER BY score DESC", (cutoff,)).fetchall()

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
