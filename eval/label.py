"""Write labels by index: python label.py dev work=1,2 personal=3,4. Unlisted posts are 'no'."""
import json
import sys
from pathlib import Path
from split import load

split, rows, out = sys.argv[1], load(sys.argv[1]), {}
for arg in sys.argv[2:]:
    name, ids = arg.split("=")
    out.update({rows[int(i)]["id"]: name for i in ids.split(",")})
Path(__file__).with_name(f"labels_{split}.json").write_text(json.dumps(out, indent=1))
