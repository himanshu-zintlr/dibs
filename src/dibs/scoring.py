"""A 0-100 score that only decides the order of the list. Every point has a reason."""
from datetime import datetime, timezone

from . import intent, packs
from .store import STAGES

BASE = {"asking": (50, "AI: asking for this now"), "problem": (30, "AI: has the problem"), "maybe": (10, "AI: worth a look")}


def age_hours(created_at, now=None):
    then = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
    then = then if then.tzinfo else then.replace(tzinfo=timezone.utc)
    return max(0.0, ((now or datetime.now(timezone.utc)) - then).total_seconds() / 3600)


def score(post, pack, ai=None, now=None):
    parts = [BASE[STAGES.get(getattr(ai, "label", "work"), "asking")] if ai else (25, "rules only, not AI-checked")]
    if ai and ai.must_haves:
        parts.append((min(12, 4 * len(ai.must_haves)), "says exactly what they need"))
    details = intent.judge(post.text).details
    parts += [(min(20, 5 * len(details)), ", ".join(details))] if details else []
    need, boost = packs.matches(pack["need"], post.text), packs.matches(pack.get("boost", []), post.text)
    if need:
        parts.append((12, "mentions " + ", ".join(need[:3])))
    if boost:
        parts.append((8, "your niche: " + ", ".join(boost[:3])))
    hours = age_hours(post.created_at, now) if post.created_at else float("inf")  # no date, no points for being fresh
    for limit, points in ((6, 15), (24, 12), (72, 7), (168, 3)):
        if hours <= limit:
            parts.append((points, "fresh" if limit <= 24 else "this week"))
            break
    if post.replies is not None and post.replies <= 10 and hours <= 168:
        parts.append((5, f"only {post.replies} replies"))
    return min(100, sum(p for p, _ in parts)), [f"+{p} {why}" for p, why in parts]
