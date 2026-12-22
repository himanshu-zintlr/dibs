"""Signal packs: what you sell, as a small JSON file anyone can share."""
import json
import re
from pathlib import Path


def load(path):
    pack = json.loads(Path(path).read_text(encoding="utf-8"))
    for key in ("name", "sells", "queries", "need"):
        if not pack.get(key):
            raise ValueError(f"{path}: missing '{key}'")
    return pack


def matches(terms, text):
    return [t for t in terms if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text, re.I)]


def fit(pack, text):
    """Return matched need terms, or [] when the post is about something else."""
    return [] if matches(pack.get("exclude", []), text) else matches(pack["need"], text)


def folders():
    here = Path(__file__).parent
    return [p for p in (here / "_packs", here.parents[1] / "packs") if p.is_dir()]


def available():
    return {p.stem: p for folder in reversed(folders()) for p in sorted(folder.glob("*.json"))}


def find(name_or_path):
    """A bundled pack name, or a path to your own .json file."""
    if name_or_path in available():
        return load(available()[name_or_path])
    if Path(name_or_path).is_file():
        return load(name_or_path)
    raise ValueError(f"no pack '{name_or_path}'. Try: {', '.join(sorted(available()))}")
