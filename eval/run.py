import json
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parent / "src"))
sys.stdout.reconfigure(encoding="utf-8")
from dibs import intent, packs
from split import load

PACKS = [packs.load(p) for p in sorted((HERE.parent / "packs").glob("*.json"))]


def alert(text):
    v = intent.judge(text)
    return v, [p["name"] for p in PACKS if v.buyer and packs.fit(p, text)]


if __name__ == "__main__":
    split = sys.argv[1]
    labels = json.loads((HERE / f"labels_{split}.json").read_text())
    rows = load(split)
    for title, positive, predict in (
        ("ask filter (any genuine ask)", ("work", "personal"), lambda v, f: v.buyer),
        ("ALERTS (ask + pack), work buyers only", ("work",), lambda v, f: bool(f)),
    ):
        tp = fp = fn = 0
        for i, r in enumerate(rows):
            v, f = alert(r["text"])
            truth, guess = labels.get(r["id"], "no") in positive, predict(v, f)
            tp += truth and guess; fp += guess and not truth; fn += truth and not guess
            if truth != guess:
                print(f"  {'FALSE ALERT' if guess else 'missed'} {i} {f or v.blocks or v.asks} {' '.join(r['text'].split())[:130]}")
        print(f"{split} {title}: precision {tp}/{tp+fp}, recall {tp}/{tp+fn}\n")
