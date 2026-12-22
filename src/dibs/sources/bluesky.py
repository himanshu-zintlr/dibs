from datetime import datetime, timezone

from ..models import Post
from .http import get_json

API = "https://api.bsky.app/xrpc/app.bsky.feed.searchPosts"


def parse(item):
    rec, handle = item["record"], item["author"]["handle"]
    return Post(
        id=f"bsky:{item['uri']}",
        source="bluesky",
        url=f"https://bsky.app/profile/{handle}/post/{item['uri'].rsplit('/', 1)[-1]}",
        author=handle,
        text=rec.get("text", ""),
        created_at=item.get("indexedAt") or rec["createdAt"],
        replies=item.get("replyCount", 0),
        is_reply="reply" in rec,
    )


def search(query, since_ts, limit=50):
    since = datetime.fromtimestamp(since_ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    data = get_json(API, {"q": query, "limit": min(limit, 100), "sort": "latest", "since": since})
    return [parse(p) for p in data["posts"]]
