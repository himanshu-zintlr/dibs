"""Made-up posts with canned AI answers, so anyone can see dibs work offline."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from . import packs, scoring
from .models import Post
from .store import Store

EXAMPLES = [
    ("b2b-data-india", 3, 9, "Looking for a B2B data vendor in India. We need verified work emails of HR and finance contacts, around 1 lakh to start. "
     "Bounce under 2% and DPDP compliant. DM me with the price per email.", "1 lakh verified HR and finance emails in India", ["bounce under 2%", "DPDP compliant"]),
    ("crm", 20, 4, "Can anyone recommend a CRM for a 12 person sales team? We're moving away from HubSpot, it got too expensive.",
     "CRM for a 12-person sales team", ["cheaper than HubSpot"]),
    ("b2b-data-india", 1, 0, "Looking for a B2B data vendor in India? We've got you covered! Free trial.", None, []),
]


def run(card, console):
    store = Store(":memory:")
    console.print("[bold]Demo:[/] made-up posts, prepared AI answers, nothing sent anywhere.\n")
    for i, (name, hours, replies, text, wants, needs) in enumerate(EXAMPLES):
        when = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
        post, pack = Post(f"demo:{i}", "demo", "", "", text, when, replies), packs.find(name)
        if wants is None:
            console.print(f"[dim]Ignored a vendor pitch: {text}[/]")
            continue
        ai = SimpleNamespace(wants=wants, must_haves=needs)
        total, why = scoring.score(post, pack, ai)
        card(store.add(post, name, total, why, ai))
