import gzip
import json
import urllib.parse
import urllib.request

USER_AGENT = "dibs-radar/0.4.0"


def get_json(base, params, timeout=20):
    """GET public JSON. Errors are raised, never retried around: a block is a no."""
    req = urllib.request.Request(
        base + "?" + urllib.parse.urlencode(params), headers={"User-Agent": USER_AGENT}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
