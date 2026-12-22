"""Stable dev/test split, so rules can be written without seeing the test half."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent


def load(split=None):
    """Splits: dev/test (round 1), b2bdev/b2btest (round 2)."""
    b2b = (split or "").startswith("b2b")
    split = split[3:] if b2b else split
    rows = [json.loads(line) for line in (HERE / ("corpus_b2b.jsonl" if b2b else "corpus.jsonl")).read_text(encoding="utf-8").split("\n") if line]
    rows.sort(key=lambda r: hashlib.sha256(r["id"].encode()).hexdigest())
    half = [r for r in rows if (int(hashlib.sha256(r["id"].encode()).hexdigest()[-1], 16) % 2 == 0) == (split == "dev")]
    return rows if split is None else half
