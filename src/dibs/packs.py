"""Signal packs: what you sell, as a small JSON file anyone can share."""
import json
import re
from pathlib import Path

from .store import home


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
    return [p for p in (home() / "packs", here / "_packs", here.parents[1] / "packs") if p.is_dir()]


def searches(pack):
    """Every Google search for a pack: patterns that found real buyers in our tests, then the ones written for this pack."""
    rivals, nouns = (pack.get("rivals") or [])[:8], (pack.get("nouns") or [])[:10]
    made = []
    for n in nouns:
        both = [re.sub("(vendor|provider)$", w, n) for w in ("vendor", "provider")] if re.search("(vendor|provider)$", n) else [n]  # buyers use either word
        made += ['site:linkedin.com/posts "looking for" ' + ("(" + " OR ".join(f'"{b}"' for b in both) + ")" if len(both) > 1 else f'"{n}"'), f'site:reddit.com intitle:"{n}" (best OR recommend OR need OR "looking for" OR which)']
    made += [f'site:reddit.com intitle:"{r}" (alternative OR alternatives OR worth OR cheaper OR "better than")' for r in rivals]
    made += [f'site:linkedin.com/posts "{r}" ("alternative to" OR "instead of" OR "switching from")' for r in rivals[:4]]
    for n in nouns[:4]:
        made += [f'site:{site} "{n}" (recommend OR "looking for" OR which OR need)' for site in ("quora.com", "facebook.com/groups", "x.com")]
    written = pack.get("google") or []
    mixed = [q for pair in zip(written, made) for q in pair] + written[len(made):] + made[len(written):]
    return list(dict.fromkeys(mixed))


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40]


def save(pack):
    """Save the user's own pack in ~/.dibs/packs. Bundled packs are never overwritten."""
    name = slug(str(pack.get("name", "")))
    if not name:
        raise ValueError("give the pack a name")
    if name in {p.stem for folder in folders()[-2:] if folder != home() / "packs" for p in folder.glob("*.json")}:
        raise ValueError(f"'{name}' is a built-in pack; pick another name")
    clean = {"name": name, "sells": str(pack.get("sells", "")).strip()[:300], "facts": str(pack.get("facts", "")).strip()[:1500],
             "company": str(pack.get("company", "")).strip()[:80]}
    country = str(pack.get("country", "")).strip().lower()
    clean["country"] = country if re.fullmatch("[a-z]{2}", country) else ""
    for key in ("queries", "need", "boost", "exclude", "patrol", "rivals", "nouns"):
        clean[key] = [t.strip()[:100] for t in pack.get(key) or [] if isinstance(t, str) and t.strip()][:40]
    clean["queries"] = clean["queries"][:8]
    clean["google"] = [q.strip()[:300] for q in pack.get("google") or [] if isinstance(q, str) and q.strip()][:40]
    for key, label in (("sells", "what you sell"), ("queries", "at least one search"), ("need", "at least one keyword")):
        if not clean[key]:
            raise ValueError(f"add {label}")
    folder = home() / "packs"
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.json").write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
    return clean


def is_custom(name):
    return available().get(name, Path()).parent == home() / "packs"


def available():
    return {p.stem: p for folder in reversed(folders()) for p in sorted(folder.glob("*.json"))}


def find(name_or_path):
    """A bundled pack name, or a path to your own .json file."""
    if name_or_path in available():
        return load(available()[name_or_path])
    if Path(name_or_path).is_file():
        return load(name_or_path)
    raise ValueError(f"no pack '{name_or_path}'. Try: {', '.join(sorted(available()))}")
