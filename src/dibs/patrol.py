"""Patrol: opens searches in YOUR browser. dibs never logs in, reads or clicks anything there."""
from urllib.parse import quote

SITES = {
    "linkedin": "https://www.linkedin.com/search/results/content/?keywords={q}&sortBy=%22date_posted%22",
    "reddit": "https://www.reddit.com/search/?q={q}&sort=new",
    "hubspot": "https://community.hubspot.com/search?q={q}%20order%3Alatest",
}


def links(pack, site):
    return [SITES[site].format(q=quote(phrase)) for phrase in pack.get("patrol") or pack["queries"]]
