"""Score the blind AI judge on the sealed half. Usage: python eval/score_ai.py a b"""
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]
sys.stdout.reconfigure(encoding="utf-8")
from dibs import packs
from split import load

LOOSE = re.compile(r"\?|recommend|looking|need|seeking|suggest|anyone|alternative", re.I)
PACKS = [packs.load(p) for p in sorted((HERE.parent / "packs").glob("*.json"))]
rows = load("b2btest")
truth = json.loads((HERE / "labels_b2btest.json").read_text())
shown = [i for i, r in enumerate(rows) if LOOSE.search(r["text"])]
halves = {"a": shown[:len(shown) // 2], "b": shown[len(shown) // 2:]}
ai, ids = {}, []
for part in sys.argv[1:]:
    ai.update(json.loads((HERE / f"ai_b2btest_{part}.json").read_text()))
    ids += halves[part]
for name, pick in (("AI says work", lambda i: ai.get(str(i)) == "work"),
                   ("AI says work + pack match (= alert)", lambda i: ai.get(str(i)) == "work" and any(packs.fit(p, rows[i]["text"]) for p in PACKS))):
    got = [i for i in ids if pick(i)]
    real = [i for i in ids if truth.get(rows[i]["id"]) == "work"]
    tp = set(got) & set(real)
    print(f"{name}: precision {len(tp)}/{len(got)}, recall {len(tp)}/{len(real)}")
    for i in sorted(set(got) ^ set(real)):
        print("  ", "FALSE" if i in got else "missed", i, truth.get(rows[i]["id"], "no"), " ".join(rows[i]["text"].split())[:120])
