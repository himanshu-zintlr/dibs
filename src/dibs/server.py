"""The dibs app: a small web server that only this computer can reach."""
import csv
import hashlib
import io
import json
import os
import tempfile
import threading
import time
import webbrowser
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib.resources import files
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from . import __version__, hunt, judge, packs, patrol, scoring, settings
from .deepseek import DeepSeek
from .models import Post
from .store import Store

FILES = {"/": ("index.html", "text/html"), "/app.css": ("app.css", "text/css"), "/app.js": ("app.js", "text/javascript"),
         "/hero.js": ("hero.js", "text/javascript"), "/icon.svg": ("icon.svg", "image/svg+xml")}
POLICY = "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
MAX_BODY = 100_000


class Hunter:
    """Runs one hunt at a time in the background, and repeats it if asked."""
    def __init__(self):
        self.lock = threading.Lock()
        self.state = {"running": False, "pack": "", "step": "", "result": None, "error": "", "finished": 0}

    def start(self, name, days, provider=None):
        pack = packs.find(name)
        with self.lock:
            if self.state["running"]:
                raise ValueError("a hunt is already running")
            self.state = {**self.state, "running": True, "pack": name, "step": "Searching", "result": None, "error": ""}
        threading.Thread(target=self._run, args=(pack, days, provider or settings.load()["provider"]), daemon=True).start()

    def _run(self, pack, days, provider):
        store, error, result = None, "", None
        try:
            store = Store()
            client = judge.make_client(provider) if provider != "free" else None
            posts, problems = hunt.collect(pack, time.time() - days * 86400)
            self.state["step"] = f"Reading {len(posts)} posts"
            saved, judged = hunt.triage(posts, pack, store, client is not None, client)
            result = {"swept": len(posts), "judged": judged, "leads": len(saved), "problems": problems}
        except judge.JudgeError as e:
            error = f"AI check failed: {e}. Nothing was lost: hunt again, or switch to Free in Settings."
        except Exception as e:
            error = f"The hunt failed: {e}"
        finally:
            if store:
                store.close()
            self.state = {**self.state, "running": False, "step": "", "result": result, "error": error, "finished": time.time()}

    def repeat(self):
        while True:
            time.sleep(20)
            try:
                conf = settings.load()
                every = conf["auto_minutes"]
                if every and conf["pack"] and not self.state["running"] and time.time() - self.state["finished"] > max(15, every) * 60:
                    self.start(conf["pack"], 7)
            except (ValueError, OSError):
                pass


def lead(row, store):
    draft = store.draft(row["n"])
    out = {k: row[k] for k in ("n", "pack", "source", "author", "text", "created_at", "found_at", "claimed_at", "replies", "score", "wants", "status")}
    return {**out, "url": row["url"] if (row["url"] or "").startswith("https://") else "", "ai": bool(row["ai"]), "why": json.loads(row["why"]),
            "must_haves": json.loads(row["must_haves"]), "draft": {"reply": draft["reply"], "gaps": json.loads(draft["gaps"])} if draft else None}


class Api:
    def __init__(self, demo_mode=False):
        self.demo, self.hunter = demo_mode, Hunter()

    def state(self, store, q):
        conf, ready = settings.load(), {"deepseek": bool(settings.deepseek_key()), "claude": judge.has_claude()}
        shown = [packs.load(p) for p in packs.available().values()]
        return {"version": __version__, "demo": self.demo, "provider": conf["provider"], "pack": conf["pack"], "auto_minutes": conf["auto_minutes"],
                "ready": ready, "key_from_env": bool(os.environ.get("DEEPSEEK_API_KEY")), "stats": store.stats(), "job": self.hunter.state,
                "packs": sorted(({**p, "custom": packs.is_custom(p["name"])} for p in shown), key=lambda p: (not p["custom"], p["name"])),
                "leads": [lead(r, store) for s in ("new", "claimed") for r in store.leads(s, 200)]}

    def patrol(self, store, q):
        pack = packs.find(q.get("pack", ""))
        phrases = pack.get("patrol") or pack["queries"]
        return {site: [{"phrase": p, "url": u} for p, u in zip(phrases, patrol.links(pack, site))] for site in patrol.SITES}

    def hunt(self, store, body):
        if self.demo:
            raise ValueError("this is the demo. Run dibs ui without --demo to hunt for real")
        self.hunter.start(body["pack"], min(365, max(1, float(body.get("days", 7)))))
        return {}

    def status(self, store, body):
        if body["status"] not in ("new", "claimed", "dropped"):
            raise ValueError("unknown status")
        if not store.set_status(int(body["n"]), body["status"]):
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
        if "deepseek_key" in body:
            key = str(body["deepseek_key"]).strip()
            if key and (len(key) < 16 or not key.isascii() or any(c.isspace() for c in key)):
                raise ValueError("that does not look like an API key")
            changes["deepseek_key"] = key
        settings.save(**changes)
        return {}

    def test_ai(self, store, body):
        client = self._ai()
        answer = judge.judge_many(["Can anyone recommend a CRM for our 12 person sales team?", "Looking for a CRM? We've got you covered. Free trial!"], client)
        labels = [a.label if a else "skipped" for a in answer]
        return {"ok": labels == ["work", "no"], "labels": labels, "tokens": client.tokens if isinstance(client, DeepSeek) else None}

    def _ai(self):
        provider = settings.load()["provider"]
        if provider == "free":
            raise ValueError("this needs an AI key. Add one in Settings")
        return judge.make_client(provider)

    GET = {"/api/state": state, "/api/patrol": patrol}
    POST = {"/api/hunt": hunt, "/api/status": status, "/api/add": add, "/api/draft": draft, "/api/suggest": suggest,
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
            if not self._local() or self.headers.get("X-Dibs") != "1":
                return self._json(403, {"error": "not allowed"})
            size = self.headers.get("Content-Length", "")
            if not size.isdigit() or int(size) > MAX_BODY:
                self.close_connection = True
                return self._json(413, {"error": "too large"})
            try:
                body = json.loads(self.rfile.read(int(size)) or b"{}")
            except ValueError:
                body = None
            if not isinstance(body, dict):
                return self._json(400, {"error": "bad request"})
            if self.path not in api.POST:
                return self._json(404, {"error": "not found"})
            self._call(api.POST[self.path], body)

    return Handler


SAMPLES = [
    ("b2b-data-india", "linkedin", 2, 6, "new", "Hi folks, need help. Looking for a B2B data vendor in India. We need verified work emails and mobile numbers of HR and finance heads, around 1 lakh contacts to start. Bounce under 2% and DPDP compliant. DM me with the price per contact.",
     "1 lakh verified HR and finance contacts in India", ["Bounce under 2%", "DPDP compliant", "Mobile numbers"]),
    ("crm", "hackernews", 9, 4, "new", "Ask HN: Can anyone recommend a CRM for a 12 person sales team? We're moving away from HubSpot, it got too expensive. Needs to work with Gmail and have an API.",
     "CRM for a 12-person sales team", ["Cheaper than HubSpot", "Gmail", "API"]),
    ("b2b-data-india", "linkedin", 20, 11, "new", "Which alternative to Apollo.io are you all using for India? Our team needs contact data for manufacturing companies in Pune and Chennai. Budget is approved for this quarter.",
     "Apollo alternative for Indian manufacturers", ["Pune and Chennai", "This quarter"]),
    ("agency-services", "bluesky", 40, 2, "new", "We are looking for a freelance designer or small agency to redo our nonprofit's website before March. Any recommendations?",
     "Agency to redo a nonprofit website", ["Before March"]),
    ("team-software", "stackexchange", 90, 1, "new", "What software do you recommend for tracking support tickets in a team of five? We need self-hosting and email integration.",
     "Self-hosted ticketing for five people", ["Self-hosted", "Email integration"]),
    ("crm", "bluesky", 30, 3, "claimed", "Any recommendations for a simple CRM? Our agency has outgrown the spreadsheet.", "Simple CRM for an agency", []),
]


def fill_demo():
    store = Store()
    for i, (name, source, hours, replies, status, text, wants, needs) in enumerate(SAMPLES):
        when = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        post, ai = Post(f"demo:{i}", source, "", "", text, when, replies), SimpleNamespace(wants=wants, must_haves=needs)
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
        os.environ.pop("DEEPSEEK_API_KEY", None)
        fill_demo()
    try:
        api = Api(demo_mode)
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(api))
        except OSError:
            raise ValueError(f"port {port} is busy. dibs may already be open at http://127.0.0.1:{port}, or try --port {port + 1}")
        if not demo_mode:
            threading.Thread(target=api.hunter.repeat, daemon=True).start()
        address = f"http://127.0.0.1:{srv.server_address[1]}"
        say(f"dibs is open at [bold]{address}[/] (only on this computer). Ctrl+C to stop.")
        if open_browser:
            webbrowser.open(address)
        with srv:
            srv.serve_forever()
    finally:
        if folder:
            folder.cleanup()
