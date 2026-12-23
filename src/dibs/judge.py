"""The AI check. Uses your own DeepSeek or Anthropic account; nothing here runs without one."""
import os
from importlib.resources import files
from types import SimpleNamespace

from . import settings
from .deepseek import DeepSeek, DeepSeekError

MODEL = "claude-haiku-5-5"
BATCH = 20
MAX_CHARS = 1500
LABELS = ("work", "personal", "no")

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
    return "deepseek" if settings.deepseek_key() else "claude"


def make_client(provider=None):
    if pick_provider(provider) == "deepseek":
        key = settings.deepseek_key()
        if not key:
            raise JudgeError("no DeepSeek key yet. Add one in Settings, or set DEEPSEEK_API_KEY")
        return DeepSeek(key)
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


def _deepseek(client, system, user):
    try:
        return client.ask(system, user)
    except DeepSeekError as e:
        raise JudgeError(str(e))


def strings(value, most=50, longest=200):
    """Keep only sane strings from an AI answer."""
    return [v.strip()[:longest] for v in value if isinstance(v, str) and v.strip()][:most] if isinstance(value, list) else []


def ask(client, system, user, fields):
    """One JSON object with the given fields ({name: str or list}). Missing or wrong types become empty."""
    if isinstance(client, DeepSeek):
        raw = _deepseek(client, system, user)
    else:
        from pydantic import create_model
        shape = create_model("Answer", **{k: (list[str] if t is list else str, ...) for k, t in fields.items()})
        raw = _claude(client, system, user, shape).model_dump()
    return {k: strings(raw.get(k)) if t is list else (raw.get(k) if isinstance(raw.get(k), str) else "").strip() for k, t in fields.items()}


def _schema():
    from typing import Literal

    from pydantic import BaseModel

    class Item(BaseModel):
        n: int
        label: Literal["work", "personal", "no"]
        wants: str
        must_haves: list[str]
        reason: str

    class Result(BaseModel):
        items: list[Item]

    return Result


def fence(tag, text, attrs=""):
    """Posts are untrusted: keep them inside a tag they cannot close."""
    return f"<{tag}{attrs}>\n{text[:MAX_CHARS].replace('</' + tag, '')}\n</{tag}>"


def _judge(client, texts):
    system = prompt("judge_prompt.md") + FORMAT
    posts = "\n\n".join(fence("post", t, f' n="{i}"') for i, t in enumerate(texts))
    if not isinstance(client, DeepSeek):
        items = _claude(client, system, posts, _schema()).items
        return {i.n: i for i in items if 0 <= i.n < len(texts)}
    raw = _deepseek(client, system + JSON_EXAMPLE, posts).get("items")
    out = {}
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict) and type(item.get("n")) is int and 0 <= item["n"] < len(texts) and item.get("label") in LABELS:
            wants = item.get("wants")
            out[item["n"]] = SimpleNamespace(n=item["n"], label=item["label"], wants=wants[:200] if isinstance(wants, str) else "",
                                             must_haves=strings(item.get("must_haves"), 5))
    if not out:
        raise JudgeError("unreadable DeepSeek answer")
    return out


def judge_many(texts, client=None):
    """Return one item (or None if the AI skipped it) per text. Raises JudgeError; never invents an answer."""
    client = client or make_client()
    out = []
    for start in range(0, len(texts), BATCH):
        chunk = texts[start:start + BATCH]
        got = _judge(client, chunk)
        out += [got.get(i) for i in range(len(chunk))]
    return out


def has_claude():
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))
