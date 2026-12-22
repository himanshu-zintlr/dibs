"""The AI check. Uses your own Anthropic credentials; nothing runs without them."""
from importlib.resources import files
from typing import Literal

MODEL = "claude-haiku-5-5"
BATCH = 20
MAX_CHARS = 1500

FORMAT = """
Return one item per post, using the post's number as `n`.
Also fill in, from the post only (never guess):
- wants: what they are asking for, in 15 words or fewer. Empty if label is "no".
- must_haves: up to 5 short requirements they state. Empty list if none.
- reason: why you chose the label, in 15 words or fewer.
"""


class JudgeError(RuntimeError):
    pass


def _schema():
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


def make_client():
    try:
        import anthropic
    except ImportError:
        raise JudgeError('the AI check needs the SDK: pip install "dibs-radar[ai]"')
    try:
        return anthropic.Anthropic()
    except anthropic.AnthropicError as e:
        raise JudgeError(f"no usable Anthropic credentials ({e})")


def _ask(client, texts):
    import anthropic
    from pydantic import ValidationError

    posts = "\n\n".join(f"<post n=\"{i}\">\n{t[:MAX_CHARS].replace('</post', '')}\n</post>" for i, t in enumerate(texts))
    try:
        resp = client.messages.parse(
            model=MODEL,
            max_tokens=16000,
            system=files("dibs").joinpath("judge_prompt.md").read_text(encoding="utf-8") + FORMAT,
            messages=[{"role": "user", "content": posts}],
            output_config={"effort": "low"},
            output_format=_schema(),
        )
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
    return {i.n: i for i in resp.parsed_output.items if 0 <= i.n < len(texts)}


def judge_many(texts, client=None):
    """Return one item (or None if the AI skipped it) per text. Raises JudgeError; never invents an answer."""
    client = client or make_client()
    out = []
    for start in range(0, len(texts), BATCH):
        chunk = texts[start:start + BATCH]
        got = _ask(client, chunk)
        out += [got.get(i) for i in range(len(chunk))]
    return out
