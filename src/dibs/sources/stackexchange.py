import re
from datetime import datetime, timezone

from ..models import Post
from .hackernews import clean
from .http import get_json

API = "https://api.stackexchange.com/2.3/search/advanced"
SITE = "softwarerecs"


def parse(item):
    title = clean(item["title"])
    return Post(
        id=f"se:{SITE}:{item['question_id']}", source="stackexchange", url=item["link"],
        author=clean(item.get("owner", {}).get("display_name")), text=f"{title}\n{clean(item.get('body'))}",
        created_at=datetime.fromtimestamp(item["creation_date"], timezone.utc).isoformat(), replies=item.get("answer_count", 0),
    )


def search(query, since_ts, limit=50):
    # This API matches plain words, so drop quotes and filler. It may also ask us to wait: then we stop.
    words = re.sub(r'"|looking for|(?:any)?one recommend|recommend|alternative to', " ", query).split()
    if not words:
        return []
    data = get_json(API, {"site": SITE, "q": " ".join(words), "fromdate": int(since_ts), "pagesize": min(limit, 50),
                          "order": "desc", "sort": "creation", "filter": "withbody"})
    posts = [parse(i) for i in data["items"]]
    if data.get("backoff"):
        import time
        time.sleep(min(int(data["backoff"]), 30))
    return posts
