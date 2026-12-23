import argparse
import hashlib
import json
import os
import re
import sys
import time
import webbrowser
from datetime import datetime
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from . import __version__, demo, hunt, judge, packs, patrol, scoring, scout, settings, slack
from .models import Post
from .store import Store, now

console = Console()
STAGE_NAMES = {"asking": "Asking now", "problem": "Has the problem", "maybe": "Worth a look"}


def clean(text):
    """Posts are untrusted: drop control characters so they cannot drive the terminal."""
    return re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]", "", text or "")


def ago(created_at):
    if not created_at:
        return "date unknown"
    hours = scoring.age_hours(created_at)
    return f"{int(hours * 60)}m ago" if hours < 1 else f"{int(hours)}h ago" if hours < 48 else f"{int(hours / 24)}d ago"


def card(row):
    hot = row["stage"] == "asking"
    body = Text()
    body.append(clean(row["wants"]) or " ".join(clean(row["text"]).split())[:240], style="bold")
    needs = json.loads(row["must_haves"])
    if needs:
        body.append("\nMust have: " + clean(", ".join(needs)))
    body.append("\nWhy: " + (clean(row["fit"]) or clean(" · ".join(re.sub(r"^\+\d+ ", "", w) for w in json.loads(row["why"])))), style="dim")
    if row["url"]:
        body.append("\n" + clean(row["url"]), style="cyan")
    who = f" · {clean(row['author'])}" if row["author"] else ""
    when = ago(row["created_at"]) if row["created_at"] else f"in the last {row['within']}" if row["within"] else "date unknown"
    title = Text(f"#{row['n']}  {STAGE_NAMES[row['stage']]}  {row['source']}{who} · {when}")
    console.print(Panel(body, title=title, title_align="left", border_style="red" if hot else "yellow"))


def use_ai(args):
    if not args.ai and args.cmd == "hunt":
        console.print("[dim]Free rules: no key, no cost. In our test about 4 in 10 of these alerts were wrong, so read before you reply.[/]")
    args.ai_provider = None if args.ai in (True, "auto") else args.ai
    return bool(args.ai)


def cmd_hunt(args):
    pack, store = packs.find(args.pack), Store()
    ai = use_ai(args)
    sweep(args, pack, store, ai, judge.make_client(args.ai_provider) if ai else None)


def cmd_find(args):
    client = judge.make_client(args.ai_provider if args.ai_provider != "auto" else None)
    with console.status(f"Learning what {args.company} sells") as status:
        pack = scout.build(args.company, client, lambda step=None, **k: step and status.update(step))
    console.print(f"[bold]{clean(pack['name'])}[/]: {clean(pack['sells'])}", highlight=False)
    console.print(f"[dim]{len(packs.searches(pack))} searches ready. Wrong company? Try its website instead of its name.[/]")
    if not settings.key("serper"):
        console.print("[yellow]No search key, so LinkedIn and Reddit are left out. Add one in dibs ui, or set SERPER_API_KEY.[/]")
    store = Store()
    before = {r["n"] for r in store.leads(limit=5000)}
    with console.status("Searching") as status:
        got = hunt.deep(pack, store, client, settings.key("serper"), lambda step=None, **k: step and status.update(step))
    for p in got["problems"]:
        console.print(f"[yellow]Note: {clean(p)}[/]", highlight=False)
    rows = [r for r in store.leads(limit=5000) if r["pack"] == pack["name"] and r["n"] not in before]
    for row in rows[:20]:
        card(row)
    console.print(f"{got['swept']} posts found, [bold]{len(rows)} new leads[/], {got['searches']} search credits used. See them all in [bold]dibs ui[/].")
    alert(store, args.min_score)


def cmd_refresh(args):
    name = args.pack or settings.load()["pack"]
    if not name:
        raise ValueError("say which one, such as: dibs refresh --pack crm")
    pack, store, started = packs.find(name), Store(), now().isoformat()
    provider = args.ai_provider if args.ai_provider != "auto" else settings.load()["provider"]
    client = judge.make_client(provider) if provider != "free" else None
    last = store.last_runs().get(pack["name"])
    since = datetime.fromisoformat(last["started_at"]).timestamp() if last else None
    got, error = None, ""
    try:
        with console.status("Refreshing") as status:
            got = hunt.refresh(pack, store, client, settings.key("serper"), lambda step=None, **k: step and status.update(step), since=since)
    except judge.JudgeError as e:
        error = str(e)
        raise
    finally:
        store.log(pack["name"], "refresh", started, got, error)
    for p in got["problems"]:
        console.print(f"[yellow]Note: {clean(p)}[/]", highlight=False)
    for row in [r for r in store.leads(limit=5000) if r["pack"] == pack["name"] and r["found_at"] >= started][:20]:
        card(row)
    console.print(f"{got['swept']} posts found, [bold]{got['leads']} new {'person' if got['leads'] == 1 else 'people'}[/], {got['searches']} search credits used.")
    alert(store, args.min_score)


def sweep(args, pack, store, ai, client):
    while True:
        with console.status(f"Sweeping for people who need: {pack['sells']}"):
            posts, problems = hunt.collect(pack, time.time() - args.days * 86400)
            more, trouble = hunt.collect_web(pack, args.days, settings.key("serper"))
            posts, problems = posts + more, problems + trouble
            saved, judged = hunt.triage(posts, pack, store, ai, client)
        for p in problems:
            console.print(f"[yellow]Skipped {clean(p)}[/]", highlight=False)
        console.print(f"{len(posts)} posts swept, {judged} worth a look, [bold]{len(saved)} lead{'' if len(saved) == 1 else 's'}[/].")
        for row in sorted(saved, key=lambda r: -r["score"]):
            card(row)
        alert(store, args.min_score)
        if not args.every:
            return
        console.print(f"[dim]Next sweep in {args.every} minutes. Ctrl+C to stop.[/]")
        time.sleep(max(15, args.every) * 60)


def alert(store, minimum):
    hook = os.environ.get("DIBS_SLACK_WEBHOOK")
    if not hook:
        return
    for row in store.unalerted(minimum):
        try:
            slack.send(hook, row)
        except (OSError, ValueError) as e:
            reason = e if isinstance(e, ValueError) else type(e).__name__
            console.print(f"[yellow]Slack alert failed: {reason}[/]")
            return
        store.mark_alerted(row["n"])


def cmd_patrol(args):
    pack = packs.find(args.pack)
    for url in patrol.links(pack, args.site):
        console.print(url, style="cyan", soft_wrap=True, highlight=False)
        if not args.print_only:
            webbrowser.open(url)
    console.print("See a real ask? Copy the post, then run [bold]dibs add --pack " + pack["name"] + "[/] and paste it.")


def cmd_add(args):
    pack, store = packs.find(args.pack), Store()
    if args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    else:
        if sys.stdin.isatty():
            console.print(f"Paste the post, then press Enter and {'Ctrl+Z, Enter' if os.name == 'nt' else 'Ctrl+D'}.")
        text = sys.stdin.read()
    text = text.strip()
    if not text:
        raise ValueError("nothing was pasted")
    if args.url and not args.url.startswith("https://"):
        raise ValueError("--url must start with https://")
    created = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - args.hours_ago * 3600))
    post = Post("paste:" + hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:16], args.source, args.url, "", text, created, args.replies)
    ai = use_ai(args)
    saved, _ = hunt.triage([post], pack, store, ai, judge.make_client(args.ai_provider) if ai else None, force=True)
    if saved:
        card(saved[0])
        alert(store, args.min_score)
    else:
        console.print("Not a work buyer, as far as I can tell. Nothing saved.")


def cmd_list(args):
    rows = Store().leads(limit=args.limit)
    for row in rows:
        card(row)
    if not rows:
        console.print("No open leads. Try [bold]dibs hunt[/] or [bold]dibs patrol[/].")


def cmd_claim(args):
    store = Store()
    row = store.get(args.n)
    if not row:
        raise ValueError(f"no lead #{args.n}")
    if row["status"] == "claimed":
        console.print("You already called dibs on that one.")
        return
    store.set_status(args.n, "claimed")
    console.print(f"[bold green]DIBS![/] #{args.n} is yours, posted {ago(row['created_at'])}. Go say hello: {clean(row['url'])}", highlight=False)


def cmd_drop(args):
    if not Store().set_status(args.n, "dropped"):
        raise ValueError(f"no lead #{args.n}")
    console.print(f"Dropped #{args.n}.")


def cmd_graveyard(args):
    rows = Store().graveyard()
    console.print(f"[bold]The graveyard[/]: {len(rows)} leads nobody called dibs on within 3 days.")
    for row in rows[:20]:
        console.print(Text(f"  RIP #{row['n']} ({row['score']}) " + (clean(row["wants"]) or " ".join(clean(row["text"]).split())[:80])))


def cmd_stats(args):
    s = Store().stats()
    def span(m):
        return "-" if m is None else f"{m:.0f} min" if m < 120 else f"{m / 60:.1f} h"
    console.print(f"Dibs called: {s['claimed']}   Fastest: {span(s['fastest'])}   Average: {span(s['average'])}   "
                  f"Weekly streak: {s['streak']}   Graveyard: {s['graveyard']}")


def cmd_packs(args):
    for name, path in sorted(packs.available().items()):
        console.print(f"[bold]{name}[/]  {packs.load(path)['sells']}")


def cmd_demo(args):
    demo.run(card, console)


def cmd_ui(args):
    from . import server
    server.run(args.port, demo_mode=args.demo, open_browser=not args.no_open, say=lambda s: console.print(s, highlight=False))


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="dibs", description="Someone just asked for what you sell. Call dibs.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, text):
        p = sub.add_parser(name, help=text)
        p.set_defaults(fn=fn)
        return p

    def scoring_args(p):
        p.add_argument("--pack", default="b2b-data-india", help="bundled pack name or path to your own .json")
        mode = p.add_mutually_exclusive_group()
        mode.add_argument("--ai", nargs="?", const="auto", choices=["auto", "gemini", "deepseek", "claude"], help="also check posts with AI, using your own account")
        mode.add_argument("--no-ai", dest="ai", action="store_false", help="free rules only (this is the default)")
        p.set_defaults(ai=False)
        p.add_argument("--min-score", type=int, default=60, help="lowest score sent to Slack")

    p = add("ui", cmd_ui, "open the dibs app in your browser")
    p.add_argument("--port", type=int, default=4747)
    p.add_argument("--demo", action="store_true", help="made-up leads in a throwaway folder")
    p.add_argument("--no-open", action="store_true", help="do not open a browser")
    p = add("find", cmd_find, "type a company, get the people asking for what it sells")
    p.add_argument("company", help="a company name or website")
    p.add_argument("--ai", dest="ai_provider", choices=["auto", "gemini", "deepseek", "claude"], default="auto", help="which AI to use")
    p.add_argument("--min-score", type=int, default=60, help="lowest score sent to Slack")
    p = add("refresh", cmd_refresh, "who is new since last time (run it once a day)")
    p.add_argument("--pack", help="which company or market; the one open in the app if left out")
    p.add_argument("--ai", dest="ai_provider", choices=["auto", "gemini", "deepseek", "claude"], default="auto", help="which AI to use")
    p.add_argument("--min-score", type=int, default=60, help="lowest score sent to Slack")
    p = add("hunt", cmd_hunt, "search open sites for buyers")
    scoring_args(p)
    p.add_argument("--days", type=float, default=7)
    p.add_argument("--every", type=int, metavar="MINUTES", help="keep sweeping (15 minutes or more)")
    p = add("patrol", cmd_patrol, "open buyer searches in your own browser")
    p.add_argument("--pack", default="b2b-data-india")
    p.add_argument("--site", choices=patrol.SITES, default="linkedin")
    p.add_argument("--print-only", action="store_true")
    p = add("add", cmd_add, "score a post you paste in")
    scoring_args(p)
    p.add_argument("--file")
    p.add_argument("--url", default="")
    p.add_argument("--source", default="linkedin")
    p.add_argument("--hours-ago", type=float, default=0)
    p.add_argument("--replies", type=int, default=0)
    p = add("list", cmd_list, "show open leads")
    p.add_argument("--limit", type=int, default=20)
    for name, fn, text in (("claim", cmd_claim, "call dibs on a lead"), ("drop", cmd_drop, "dismiss a lead")):
        add(name, fn, text).add_argument("n", type=int)
    add("graveyard", cmd_graveyard, "leads that got away")
    add("stats", cmd_stats, "your speed and streak")
    add("packs", cmd_packs, "list signal packs")
    add("demo", cmd_demo, "see it work on made-up posts, offline")
    args = ap.parse_args(argv)
    try:
        args.fn(args)
    except judge.JudgeError as e:
        console.print(Text(f"AI check unavailable: {e}\nSet it up, or leave out --ai to use the free rules.", style="red"))
        return 2
    except (ValueError, OSError) as e:
        console.print(Text(str(e), style="red"))
        return 1
    except KeyboardInterrupt:
        console.print("Stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
