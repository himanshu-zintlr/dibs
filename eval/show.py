import re
import sys
from split import load

sys.stdout.reconfigure(encoding="utf-8")
split, start, stop = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
LOOSE = re.compile(r"\?|recommend|looking|need|seeking|suggest|anyone|alternative", re.I)
WIDE = split.startswith("b2b")
for i, r in list(enumerate(load(split)))[start:stop]:
    text = re.sub(r"\s+", " ", r["text"])
    if WIDE and not LOOSE.search(text):
        continue
    if WIDE and len(text) <= 330:
        print(f"{i}|{r['source'][0]}{'r' if r['is_reply'] else ''}|{text}")
        continue
    if WIDE and not r["is_reply"]:
        print(f"{i}|{r['source'][0]}|{text[:330]}")
        continue
    words = re.findall(r'"([^"]+)"', r["query"])
    at = max(0, text.lower().find(words[0].lower()) - 130) if words else 0
    print(f"{i}|{r['source'][0]}{'r' if r['is_reply'] else ''}|{r['topic'][:4]}|{text[at:at+270]}")
