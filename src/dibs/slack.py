import json
import urllib.request


def message(row):
    def esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    wants = row["wants"] or " ".join(row["text"].split())[:200]
    return f"*DIBS? {row['score']}* · {esc(row['pack'])} · {row['source']}\n{esc(wants)}\n{esc(row['url'])}\n`dibs claim {row['n']}`"


def send(webhook, row, opener=urllib.request.urlopen):
    if not webhook.startswith("https://hooks.slack.com/"):
        raise ValueError("DIBS_SLACK_WEBHOOK must start with https://hooks.slack.com/")
    body = json.dumps({"text": message(row), "unfurl_links": False}).encode()
    opener(urllib.request.Request(webhook, body, {"Content-Type": "application/json"}), timeout=15)
