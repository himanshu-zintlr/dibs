"""The AI check. Uses your own Gemini, DeepSeek or Anthropic account; nothing here runs without one."""
import os
from importlib.resources import files
from types import SimpleNamespace

from . import settings
from .clients import CLIENTS, AIError, KeyClient

MODEL = "claude-haiku-5-5"
BATCH = 20
MAX_CHARS = 1500
LABELS = ("work", "personal", "no")
FIT_LABELS = ("asking", "problem", "maybe", "no")

FORMAT = """
Return one item per post, using the post's number as `n`.
Also fill in, from the post only (never guess):
- wants: what they are asking for, in 15 words or fewer. Empty if label is "no".
- must_haves: up to 5 short requirements they state. Empty list if none.
- reason: why you chose the label, in 15 words or fewer.
"""

JSON_EXAMPLE = """
Answer with json only, in this shape:
{"items": [{"n": 0, "label": "work", "wants": "CRM for a 12-person sales team", "must_haves": ["cheaper than HubSpot"], "reason": "asks which CRM to buy for their team"},
           {"n": 1, "label": "no", "wants": "", "must_haves": [], "reason": "a vendor pitching"}]}
"""


class JudgeError(RuntimeError):
    pass


def prompt(name):
    return files("dibs").joinpath(name).read_text(encoding="utf-8")


def pick_provider(provider=None):
    """An explicit choice, else the saved one, else whichever key is around."""
    provider = provider or settings.load()["provider"]
    if provider != "free":
        return provider
    return next((p for p in CLIENTS if settings.key(p)), "claude")


def make_client(provider=None):
    provider = pick_provider(provider)
    if provider in CLIENTS:
        key = settings.key(provider)
        if not key:
            raise JudgeError(f"no {CLIENTS[provider].name} key yet. Add one in Settings, or set {settings.ENV[provider]}")
        return CLIENTS[provider](key)
    try:
        import anthropic
    except ImportError:
        raise JudgeError('the Claude check needs the SDK: pip install "dibs-radar[ai]"')
    try:
        return anthropic.Anthropic()
    except anthropic.AnthropicError as e:
        raise JudgeError(f"no usable Anthropic credentials ({e})")


def _claude(client, system, user, shape):
    import anthropic
    from pydantic import ValidationError

    try:
        resp = client.messages.parse(
            model=MODEL, max_tokens=16000, system=system, messages=[{"role": "user", "content": user}],
            output_config={"effort": "low"}, output_format=shape)
    except anthropic.AuthenticationError:
        raise JudgeError("Anthropic rejected the credentials")
    except anthropic.RateLimitError:
        raise JudgeError("Anthropic rate limit reached; try again later")
    except anthropic.APIStatusError as e:
        raise JudgeError(f"Anthropic API error {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        raise JudgeError("could not reach the Anthropic API")
    except (ValidationError, ValueError) as e:
        raise JudgeError(f"unreadable AI answer ({type(e).__name__})")
    except (anthropic.AnthropicError, TypeError) as e:
        raise JudgeError(f"no usable Anthropic credentials ({e})")
    if resp.stop_reason != "end_turn" or resp.parsed_output is None:
        raise JudgeError(f"AI stopped early ({resp.stop_reason})")
    return resp.parsed_output


def _keyed(client, system, user):
    try:
        return client.ask(system, user)
    except AIError as e:
        raise JudgeError(str(e))


def strings(value, most=50, longest=300):
    """Keep only sane strings from an AI answer."""
    return [v.strip()[:longest] for v in value if isinstance(v, str) and v.strip()][:most] if isinstance(value, list) else []


def ask(client, system, user, fields):
    """One JSON object with the given fields ({name: str or list}). Missing or wrong types become empty."""
    if isinstance(client, KeyClient):
        raw = _keyed(client, system, user)
    else:
        from pydantic import create_model
        shape = create_model("Answer", **{k: (list[str] if t is list else str, ...) for k, t in fields.items()})
        raw = _claude(client, system, user, shape).model_dump()
    return {k: strings(raw.get(k)) if t is list else (raw.get(k) if isinstance(raw.get(k), str) else "").strip() for k, t in fields.items()}


def _schema(labels):
    from typing import Literal

    from pydantic import BaseModel, create_model

    class Item(BaseModel):
        n: int
        wants: str
        must_haves: list[str]
        reason: str

    item = create_model("LabelledItem", __base__=Item, label=(Literal[labels], ...))
    return create_model("Result", items=(list[item], ...))


def fence(tag, text, attrs="", limit=MAX_CHARS):
    """Posts are untrusted: keep them inside a tag they cannot close."""
    return f"<{tag}{attrs}>\n{text[:limit].replace('</' + tag, '')}\n</{tag}>"


def _judge(client, texts, sells=""):
    labels = FIT_LABELS if sells else LABELS
    system = prompt("fit_prompt.md") if sells else prompt("judge_prompt.md") + FORMAT
    posts = "\n\n".join(fence("post", t, f' n="{i}"') for i, t in enumerate(texts))
    posts = fence("product", sells) + "\n\n" + posts if sells else posts
    if not isinstance(client, KeyClient):
        items = _claude(client, system, posts, _schema(labels)).items
        return {i.n: i for i in items if 0 <= i.n < len(texts)}
    raw = _keyed(client, system if sells else system + JSON_EXAMPLE, posts).get("items")
    out = {}
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and type(item.get("n")) is int and 0 <= item["n"] < len(texts) and item.get("label") in labels:
            wants, reason = (item.get(k) if isinstance(item.get(k), str) else "" for k in ("wants", "reason"))
            out[item["n"]] = SimpleNamespace(n=item["n"], label=item["label"], wants=wants[:200], reason=reason[:250], must_haves=strings(item.get("must_haves"), 5))
    if not out:
        raise JudgeError(f"unreadable {client.name} answer")
    return out


def judge_many(texts, client=None, sells=""):
    """Return one item (or None if the AI skipped it) per text. With `sells`, posts are sorted by how well they fit that product.
    Raises JudgeError; never invents an answer."""
    client = client or make_client()
    out = []
    for start in range(0, len(texts), BATCH):
        chunk = texts[start:start + BATCH]
        got = _judge(client, chunk, sells)
        out += [got.get(i) for i in range(len(chunk))]
    return out


def second_look(texts, client, sells):
    """For posts already kept: "" if the person looks real, else why not. None if the AI skipped it."""
    out = []
    for start in range(0, len(texts), BATCH):
        chunk = texts[start:start + BATCH]
        posts = fence("product", sells) + "\n\n" + "\n\n".join(fence("post", t, f' n="{i}"') for i, t in enumerate(chunk))
        if isinstance(client, KeyClient):
            items = _keyed(client, prompt("doubt_prompt.md"), posts).get("items")
        else:
            items = [i.model_dump() for i in _claude(client, prompt("doubt_prompt.md"), posts, _doubts()).items]
        got = {i["n"]: i for i in items or [] if isinstance(i, dict) and type(i.get("n")) is int and type(i.get("keep")) is bool} if isinstance(items, list) else {}
        out += [None if i not in got else "" if got[i]["keep"] else (str(got[i].get("doubt") or "").strip() or "This does not look like a buyer.")[:200] for i in range(len(chunk))]
    return out


def _doubts():
    from pydantic import create_model
    item = create_model("Doubt", n=(int, ...), speaker=(str, ...), data=(str, ...), topic=(str, ...), keep=(bool, ...), doubt=(str, ...))
    return create_model("Doubts", items=(list[item], ...))


def has_claude():
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
