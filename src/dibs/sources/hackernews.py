import html
import re

from ..models import Post
from .http import get_json

API = "https://hn.algolia.com/api/v1/search_by_date"


def clean(raw):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw or ""))).strip()


def parse(hit):
    title = hit.get("title") or ""
    body = clean(hit.get("story_text") or hit.get("comment_text"))
    return Post(
        id=f"hn:{hit['objectID']}",
        source="hackernews",
        url=f"https://news.ycombinator.com/item?id={hit['objectID']}",
        author=hit.get("author") or "",
        text=f"{title}\n{body}".strip(),
        created_at=hit["created_at"],
        replies=hit.get("num_comments") or 0,
        is_reply="comment" in hit.get("_tags", []),
    )


def search(query, since_ts, limit=50):
    data = get_json(API, {
        "query": query, "tags": "(story,comment)", "hitsPerPage": limit,
        "advancedSyntax": "true", "numericFilters": f"created_at_i>{int(since_ts)}",
    })
    return [parse(h) for h in data["hits"]]
