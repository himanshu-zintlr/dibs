"""Score the shipped AI check on the 260 held-out posts, with your own key.

Usage: python eval/run_ai.py gemini     (or deepseek, claude). Needs eval/corpus_b2b.jsonl, which is not in the repo.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]
sys.stdout.reconfigure(encoding="utf-8")
from dibs import hunt, judge, packs
from split import load

provider = sys.argv[1]
rows = load("b2btest")
truth = json.loads((HERE / "labels_b2btest.json").read_text())
bundled = [packs.load(p) for p in sorted((HERE.parent / "packs").glob("*.json"))]
shown = [r for r in rows if hunt.MAYBE.search(r["text"])]
client = judge.make_client(provider)
batches = [shown[i:i + judge.BATCH] for i in range(0, len(shown), judge.BATCH)]
with ThreadPoolExecutor(2) as pool:
    answers = [a for got in pool.map(lambda b: judge.judge_many([r["text"] for r in b], client), batches) for a in got]
real = {r["id"] for r in rows if truth.get(r["id"]) == "work"}
alerts = {r["id"] for r, a in zip(shown, answers) if a and a.label == "work" and any(packs.fit(p, r["text"]) for p in bundled)}
hits = len(alerts & real)
print(f"{provider}: {hits} of {len(alerts)} alerts were real work buyers ({hits / max(1, len(alerts)):.0%}). Found {hits} of {len(real)}.")
print(f"Skipped by the AI: {sum(a is None for a in answers)}. Tokens: {getattr(client, 'tokens', 'not counted')}. The bar is 80%.")
for r, a in zip(shown, answers):
    if (r["id"] in alerts) != (r["id"] in real):
        print("  FALSE " if r["id"] in alerts else "  missed", " ".join(r["text"].split())[:130])
