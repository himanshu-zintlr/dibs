"""The dibs app: a small web server that only this computer can reach."""
import csv
import hashlib
import io
import json
import os
import sqlite3
import tempfile
import threading
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from . import __version__, hunt, judge, packs, patrol, scoring, scout, settings
from .clients import CLIENTS, KeyClient
from .models import Post
from .sources import google
from .store import Store, now

FILES = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"), "/app.js": ("app.js", "text/javascript"),
         "/hero.js": ("hero.js", "text/javascript"), "/icon.svg": ("icon.svg", "image/svg+xml")}
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
MAX_BODY = 100_000


class Hunter:
    """Runs one hunt at a time in the background, and repeats it if asked."""
    IDLE = {"running": False, "kind": "", "started": "", "pack": "", "company": "", "step": "", "phase": "", "swept": 0, "read": 0, "of": 0, "goal": hunt.GOAL, "result": None, "error": "", "finished": 0}

    def __init__(self):
        self.lock, self.stopping = threading.Lock(), threading.Event()
        self.state = dict(self.IDLE)
        self.credits = None  # searches left at Serper, once known

    def start(self, name, days=7, provider=None, company="", web=True, kind="quick"):
        """Hunt with a saved pack or, given a company, write its pack first. "quick" is one pass, "deep" keeps going until it has enough
        leads, and "refresh" only looks for who is new since last time."""
        pack = None if company else packs.find(name)
        with self.lock:
            if self.state["running"]:
                raise ValueError("a hunt is already running")
            self.stopping.clear()
            self.state = {**self.IDLE, "running": True, "kind": kind, "started": now().isoformat(), "pack": name, "company": company, "step": "Starting", "phase": "learn" if company else "search"}
        threading.Thread(target=self._run, args=(pack, days, provider or settings.load()["provider"], company, web, kind), daemon=True).start()

    def _say(self, step=None, **more):
        self.state = {**self.state, **({"step": step} if step else {}), **more}

    def _run(self, pack, days, provider, company, web, kind):
        store, error, result, started = None, "", None, self.state["started"]
        try:
            store = Store()
            client = judge.make_client(provider) if provider != "free" else None
            if company:
                pack = scout.build(company, client, self._say)
                settings.save(pack=pack["name"])
                self._say(pack=pack["name"])
            if kind == "refresh":
                last = store.last_runs().get(pack["name"])
                since = datetime.fromisoformat(last["started_at"]).timestamp() if last else None
                result = hunt.refresh(pack, store, client, settings.key("serper") if web else "", self._say, self.stopping.is_set, since)
            elif kind == "deep":
                result = hunt.deep(pack, store, client, settings.key("serper") if web else "", self._say, self.stopping.is_set)
            else:
                self._say("Searching")
                posts, problems = hunt.collect(pack, time.time() - days * 86400)
                if web:
                    more, trouble = hunt.collect_web(pack, days, settings.key("serper"))
                    posts, problems = posts + more, problems + trouble
                self._say("Reading what they wrote", phase="read", swept=len(posts))
                saved, _ = hunt.triage(posts, pack, store, client is not None, client, say=self._say, stop=self.stopping.is_set, problems=problems)
                result = {"swept": len(posts), "leads": len(saved), "problems": problems}
        except judge.JudgeError as e:
            error = f"The AI check stopped: {e}. Everyone found so far is saved. Press Refresh to carry on."
        except Exception as e:
            error = f"The hunt stopped: {e}"
        finally:
            try:
                if store and pack:
                    store.log(pack["name"], kind, started, result, error)
            except sqlite3.Error as e:
                error = error or f"The hunt could not be saved: {e}"
            if store:
                store.close()
            self.count_credits()
            self.state = {**self.state, "step": ""}
            self._say(running=False, phase="", result=result, error=error, finished=time.time())

    def count_credits(self):
        key = settings.key("serper")
        self.credits = google.balance(key) if key else None

    def due(self):
        """The next company whose daily refresh has not happened today. A failed one gets another try after an hour."""
        store = Store()
        try:
            last, today = store.last_runs(), datetime.now().date()
        finally:
            store.close()
        for name in settings.load()["daily"]:
            run = last.get(name)
            when = datetime.fromisoformat(run["started_at"]).astimezone() if run else None
            if name in packs.available() and (not run or when.date() < today and not run["error"] or run["error"] and now() - when > timedelta(hours=1)):
                return name

    def repeat(self):
        while True:
            time.sleep(20)
            try:
                name = None if self.state["running"] else self.due()
                if name:
                    self.start(name, kind="refresh", web=settings.load()["provider"] != "free")  # unread Google results are mostly wrong, so do not pay for them unasked
                    continue
                conf = settings.load()
                every = conf["auto_minutes"]
                if every and conf["pack"] and not self.state["running"] and time.time() - self.state["finished"] > max(15, every) * 60:
                    self.start(conf["pack"], 7, web=False)  # Google searches cost credits, so only the daily refresh uses them
            except (ValueError, OSError, sqlite3.Error):
                pass


def lead(row, store):
    draft = store.draft(row["n"])
    out = {k: row[k] for k in ("n", "pack", "source", "author", "text", "created_at", "found_at", "claimed_at", "replies", "score", "wants", "status", "stage", "fit", "within", "doubt")}
    return {**out, "url": row["url"] if (row["url"] or "").startswith("https://") else "", "ai": bool(row["ai"]), "why": json.loads(row["why"]),
            "must_haves": json.loads(row["must_haves"]), "draft": {"reply": draft["reply"], "gaps": json.loads(draft["gaps"])} if draft else None}


class Api:
    def __init__(self, demo_mode=False):
        self.demo, self.hunter = demo_mode, Hunter()

    def state(self, store, q):
        conf, ready = settings.load(), {**{p: bool(settings.key(p)) for p in CLIENTS}, "claude": judge.has_claude(), "serper": bool(settings.key("serper"))}
        shown = [packs.load(p) for p in packs.available().values()]
        return {"version": __version__, "demo": self.demo, "provider": conf["provider"], "pack": conf["pack"], "auto_minutes": conf["auto_minutes"], "daily": conf["daily"], "runs": store.last_runs(), "credits": self.hunter.credits, "per_refresh": hunt.DAILY,
                "ready": ready, "key_from_env": [p for p in settings.ENV if os.environ.get(settings.ENV[p])], "stats": store.stats(), "job": self.hunter.state,
                "packs": sorted(({**p, "custom": packs.is_custom(p["name"])} for p in shown), key=lambda p: (not p["custom"], p["name"])),
                "leads": [lead(r, store) for s in ("new", "claimed") for r in store.leads(s, 1000)] + [lead(r, store) for r in store.doubted()], "goal": hunt.GOAL, "most_searches": hunt.MAX_SEARCHES}

    # The open API: the same data for your own scripts and tools, on this computer only.
    def v1_leads(self, store, q):
        rows = [lead(r, store) for s in ("new", "claimed") for r in store.leads(s, 5000)]
        return {"leads": [r for r in rows if q.get("pack") in (None, r["pack"]) and q.get("stage") in (None, r["stage"]) and (r["found_at"] or "") >= q.get("since", "")]}

    def v1_posts(self, store, q):
        rows = store.look_up(q.get("q", ""), min(500, max(1, int(q.get("limit", 50)))))
        return {"posts": [{k: r[k] for k in ("id", "source", "url", "author", "text", "created_at", "replies", "within", "found_at")} for r in rows]}

    def v1_searches(self, store, q):
        known = store.searches(packs.find(q.get("pack", ""))["name"])
        return {"searches": sorted(({k: r[k] for k in ("query", "runs", "found", "leads", "last_at", "ai")} for r in known.values()), key=lambda r: -r["leads"])}

    def v1_status(self, store, q):
        return {"job": self.hunter.state, "runs": store.last_runs(), "credits": self.hunter.credits}

    def patrol(self, store, q):
        pack = packs.find(q.get("pack", ""))
        phrases = pack.get("patrol") or pack["queries"]
        return {site: [{"phrase": p, "url": u} for p, u in zip(phrases, patrol.links(pack, site))] for site in patrol.SITES}

    def hunt(self, store, body):
        if self.demo:
            raise ValueError("this is the demo. Run dibs ui without --demo to hunt for real")
        self.hunter.start(body["pack"], min(365, max(1, float(body.get("days", 7)))), kind="deep" if body.get("deep") is True else "quick")
        return {}

    def refresh(self, store, body):
        if self.demo:
            raise ValueError("this is the demo. Run dibs ui without --demo to hunt for real")
        self.hunter.start(body["pack"], kind="refresh")
        return {}

    def daily(self, store, body):
        name = packs.find(body["pack"])["name"]
        settings.save(daily=sorted({*settings.load()["daily"]} - {name} | ({name} if body.get("on") is True else set())))
        return {}

    def stop(self, store, body):
        self.hunter.stopping.set()
        return {}

    def find(self, store, body):
        if self.demo:
            raise ValueError("this is the demo. Run dibs ui without --demo to hunt for real")
        company = " ".join(str(body.get("company", "")).split())
        if len(company) < 2:
            raise ValueError("type a company name or website")
        self._ai()  # say so now if there is no key
        self.hunter.start("", company=company, kind="deep")
        return {}

    def status(self, store, body):
        if body["status"] not in ("new", "claimed", "dropped"):
            raise ValueError("unknown status")
        if not store.set_status(int(body["n"]), body["status"]):
            raise ValueError("that lead is gone")
        return {}

    def keep(self, store, body):
        if not store.doubt(int(body["n"]), ""):
            raise ValueError("that lead is gone")
        return {}

    def add(self, store, body):
        text, url = str(body.get("text", "")).strip()[:10000], str(body.get("url", "")).strip()
        if not text:
            raise ValueError("paste the post first")
        if url and not url.startswith("https://"):
            raise ValueError("the link must start with https://")
        pack, provider = packs.find(body["pack"]), settings.load()["provider"]
        created = datetime.now(timezone.utc) - timedelta(hours=min(8760, max(0, float(body.get("hours_ago") or 0))))
        post = Post("paste:" + hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:16], str(body.get("source") or "linkedin")[:20], url, "",
                    text, created.isoformat(), max(0, int(body.get("replies") or 0)))
        client = judge.make_client(provider) if provider != "free" else None
        saved, _ = hunt.triage([post], pack, store, client is not None, client, force=True)
        return {"lead": lead(saved[0], store) if saved else None}

    def draft(self, store, body):
        row = store.get(int(body["n"]))
        if not row:
            raise ValueError("that lead is gone")
        pack = packs.find(row["pack"])
        user = "\n\n".join([judge.fence("product", pack["sells"]), judge.fence("facts", pack.get("facts", "")), judge.fence("post", row["text"])])
        got = judge.ask(self._ai(), judge.prompt("reply_prompt.md"), user, {"reply": str, "gaps": list})
        if not got["reply"]:
            raise ValueError("the AI sent an empty draft; try again")
        store.save_draft(row["n"], got["reply"], got["gaps"])
        return got

    def suggest(self, store, body):
        sells = str(body.get("sells", "")).strip()
        if len(sells) < 8:
            raise ValueError("describe what you sell in a sentence")
        return judge.ask(self._ai(), judge.prompt("pack_prompt.md"), judge.fence("sells", sells),
                         {"queries": list, "need": list, "boost": list, "exclude": list, "patrol": list})

    def save_pack(self, store, body):
        pack = packs.save(body)
        settings.save(pack=pack["name"])
        return pack

    def save_settings(self, store, body):
        changes = {k: body[k] for k in ("provider", "pack") if k in body}
        if "pack" in changes:
            packs.find(changes["pack"])
        if "auto_minutes" in body:
            changes["auto_minutes"] = int(body["auto_minutes"])
            if changes["auto_minutes"] and changes["auto_minutes"] < 15:
                raise ValueError("15 minutes is the shortest gap")
        for name in (p + "_key" for p in settings.ENV if p + "_key" in body):
            key = str(body[name]).strip()
            if key and (len(key) < 16 or not key.isascii() or any(c.isspace() for c in key)):
                raise ValueError("that does not look like an API key")
            changes[name] = key
        settings.save(**changes)
        return {}

    def test_ai(self, store, body):
        client = self._ai()
        answer = judge.judge_many(["Can anyone recommend a CRM for our 12 person sales team?", "Looking for a CRM? We've got you covered. Free trial!"], client)
        labels = [a.label if a else "skipped" for a in answer]
        return {"ok": labels == ["work", "no"], "labels": labels, "tokens": client.tokens if isinstance(client, KeyClient) else None}

    def _ai(self):
        provider = settings.load()["provider"]
        if provider == "free":
            raise ValueError("this needs an AI key. Add one in Settings")
        return judge.make_client(provider)

    GET = {"/api/state": state, "/api/patrol": patrol, "/api/v1/leads": v1_leads, "/api/v1/posts": v1_posts, "/api/v1/searches": v1_searches, "/api/v1/status": v1_status}
    POST = {"/api/hunt": hunt, "/api/refresh": refresh, "/api/v1/refresh": refresh, "/api/daily": daily, "/api/find": find, "/api/stop": stop, "/api/status": status, "/api/keep": keep, "/api/add": add, "/api/draft": draft, "/api/suggest": suggest,
            "/api/pack": save_pack, "/api/settings": save_settings, "/api/test": test_ai}


def export(store):
    def cell(v):
        v = "" if v is None else str(v)
        return "'" + v if v[:1] in ("=", "+", "-", "@", "\t", "\r") else v  # posts are untrusted: no spreadsheet formulas
    out = io.StringIO()
    write = csv.writer(out)
    cols = ["n", "status", "score", "pack", "source", "author", "wants", "text", "url", "created_at", "found_at", "claimed_at"]
    write.writerow(cols)
    for status in ("claimed", "new"):
        for row in store.leads(status, 5000):
            write.writerow([cell(row[c]) for c in cols])
    return "\ufeff" + out.getvalue()


def make_handler(api):
    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version = "dibs", ""

        def log_message(self, *a):
            pass

        def _send(self, code, body, kind, extra=()):
            body = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(code)
            for k, v in (("Content-Type", kind + "; charset=utf-8"), ("Content-Length", str(len(body))), ("Content-Security-Policy", POLICY),
                         ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store"), *extra):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code, data):
            self._send(code, json.dumps(data), "application/json")

        def _local(self):
            """Only pages served by this app may talk to it, whatever other sites the browser has open."""
            port = self.server.server_address[1]
            hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
            origin = self.headers.get("Origin")
            return self.headers.get("Host") in hosts and (origin is None or origin in {"http://" + h for h in hosts})

        def _call(self, fn, arg):
            store = Store()
            try:
                self._json(200, fn(api, store, arg))
            except (judge.JudgeError, ValueError, KeyError, TypeError, OSError) as e:
                self._json(400, {"error": f"missing {e}" if isinstance(e, KeyError) else str(e)})
            finally:
                store.close()

        def do_GET(self):
            url = urlsplit(self.path)
            if not self._local():
                return self._json(403, {"error": "not allowed"})
            if url.path in FILES:
                name, kind = FILES[url.path]
                return self._send(200, files("dibs").joinpath("web", name).read_bytes(), kind)
            if url.path == "/api/export.csv":
                store = Store()
                try:
                    return self._send(200, export(store), "text/csv", [("Content-Disposition", 'attachment; filename="dibs-leads.csv"')])
                finally:
                    store.close()
            if url.path in api.GET:
                return self._call(api.GET[url.path], {k: v[0] for k, v in parse_qs(url.query).items()})
            self._json(404, {"error": "not found"})

        def do_POST(self):
            # The custom header cannot be sent by another site without a CORS check, which this server never grants.
            allowed = self._local() and self.headers.get("X-Dibs") == "1"
            size = self.headers.get("Content-Length", "")
            if not size.isdigit() or int(size) > MAX_BODY:
                self.close_connection = True
                return self._json(413 if allowed else 403, {"error": "too large" if allowed else "not allowed"})
            raw = self.rfile.read(int(size))  # read before refusing, or Windows may drop the connection before the reply arrives
            if not allowed:
                return self._json(403, {"error": "not allowed"})
            try:
                body = json.loads(raw or b"{}")
            except ValueError:
                body = None
            if not isinstance(body, dict):
                return self._json(400, {"error": "bad request"})
            if self.path not in api.POST:
                return self._json(404, {"error": "not found"})
            self._call(api.POST[self.path], body)

    return Handler


SAMPLES = [  # pack, site, hours ago, replies, status, stage, post, wants, why them, must-haves. All made up.
    ("b2b-data-india", "linkedin", 2, 6, "new", "asking", "Hi folks, need help. Looking for a B2B data vendor in India. We need verified work emails and mobile numbers of HR and finance heads, around 1 lakh contacts to start. Bounce under 2% and DPDP compliant. DM me with the price per contact.",
     "1 lakh verified HR and finance contacts in India", "They have a clear order size and want prices by direct message.", ["Bounce under 2%", "DPDP compliant", "Mobile numbers"]),
    ("b2b-data-india", "reddit", 20, 11, "new", "asking", "Which alternative to Apollo are you all using for India? Our team needs contact data for manufacturing companies in Pune and Chennai. Budget is approved for this quarter.",
     "An Apollo alternative for Indian manufacturers", "The budget is approved, and Apollo is not covering their market.", ["Pune and Chennai", "This quarter"]),
    ("b2b-data-india", "quora", 50, 3, "new", "asking", "What is the best lead database for reaching clinics and hospitals in India? We tried two and half the phone numbers were dead.",
     "A lead database for Indian clinics and hospitals", "Two other databases already let them down on phone numbers.", ["Working phone numbers"]),
    ("b2b-data-india", "reddit", 30, 8, "new", "problem", "How do you find the right person's email at a mid-size company? I have 400 company names from a trade show and guessing addresses gets us bounces.",
     "Emails for 400 companies from a trade show", "They have the company list and are stuck on finding people.", ["400 companies"]),
    ("b2b-data-india", "x", 70, 2, "new", "problem", "A third of our CRM contacts have changed jobs. Cleaning this by hand is eating my whole week.",
     "A way to refresh old CRM contacts", "They are doing by hand what a data tool does.", []),
    ("b2b-data-india", "facebook", 90, 5, "new", "maybe", "Hiring our first two SDRs next month. What should be ready before they start?",
     "A checklist before the first sales hires", "New sales reps will need a list to call.", ["Two SDRs"]),
    ("crm", "hackernews", 9, 4, "new", "asking", "Ask HN: Can anyone recommend a CRM for a 12 person sales team? We're moving away from HubSpot, it got too expensive. Needs to work with Gmail and have an API.",
     "A CRM for a 12-person sales team", "They are leaving HubSpot over price and list what they need.", ["Cheaper than HubSpot", "Gmail", "API"]),
    ("agency-services", "bluesky", 40, 2, "new", "asking", "We are looking for a freelance designer or small agency to redo our nonprofit's website before March. Any recommendations?",
     "An agency to redo a nonprofit website", "They have a deadline and are open to small agencies.", ["Before March"]),
    ("b2b-data-india", "linkedin", 30, 3, "claimed", "asking", "Any recommendations for a contact data provider? Our agency has outgrown buying lists.", "A contact data provider for an agency", "They want to move on from bought lists.", []),
]


def fill_demo():
    store = Store()
    for i, (name, source, hours, replies, status, stage, text, wants, fit, needs) in enumerate(SAMPLES):
        when = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        post, ai = Post(f"demo:{i}", source, "", "", text, when, replies), SimpleNamespace(label=stage, wants=wants, must_haves=needs, reason=fit)
        total, why = scoring.score(post, packs.find(name), ai)
        row = store.add(post, name, total, why, ai)
        with store.db:
            store.db.execute("UPDATE leads SET found_at=? WHERE n=?", ((datetime.now(timezone.utc) - timedelta(minutes=14)).isoformat(), row["n"]))
        if status != "new":
            store.set_status(row["n"], status)
    store.save_draft(1, "Under 2% bounce on 1 lakh Indian HR and finance contacts is doable, but ask any vendor for a free sample of 200 and test the bounce yourself before paying. "
                     "I work on a B2B data product for India, so happy to send you such a sample. Which cities or company sizes matter most to you?", ["DPDP compliance", "Price per contact"])
    settings.save(pack="b2b-data-india")
    store.close()


def make_server(port=0, demo_mode=False):
    return ThreadingHTTPServer(("127.0.0.1", port), make_handler(Api(demo_mode)))


def run(port, demo_mode=False, open_browser=True, say=print):
    folder = tempfile.TemporaryDirectory(prefix="dibs-demo-", ignore_cleanup_errors=True) if demo_mode else None
    if folder:
        os.environ["DIBS_HOME"] = folder.name
        for name in settings.ENV.values():
            os.environ.pop(name, None)
        fill_demo()
    try:
        api = Api(demo_mode)
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(api))
        except OSError:
            raise ValueError(f"port {port} is busy. dibs may already be open at http://127.0.0.1:{port}, or try --port {port + 1}")
        if not demo_mode:
            threading.Thread(target=api.hunter.repeat, daemon=True).start()
            threading.Thread(target=api.hunter.count_credits, daemon=True).start()
        address = f"http://127.0.0.1:{srv.server_address[1]}"
        say(f"dibs is open at [bold]{address}[/] (only on this computer). Ctrl+C to stop.")
        if open_browser:
            webbrowser.open(address)
        with srv:
            srv.serve_forever()
    finally:
        if folder:
            folder.cleanup()
