"""Settings kept on this computer in ~/.dibs/config.json. An environment key always wins over a saved one."""
import json
import os

from .store import home

DEFAULTS = {"provider": "free", "gemini_key": "", "deepseek_key": "", "serper_key": "", "pack": "", "auto_minutes": 0, "daily": []}
PROVIDERS = ("free", "gemini", "deepseek", "claude")


def load():
    path = home() / "config.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    conf = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}
    if conf["auto_minutes"] >= 1440:  # "once a day" used to be one setting; now each company has its own
        conf.update(auto_minutes=0, daily=sorted({*conf["daily"], conf["pack"]} - {""}))
    return conf


def save(**changes):
    if changes.get("provider", "free") not in PROVIDERS:
        raise ValueError("unknown AI provider")
    conf = {**load(), **changes}
    path = home() / "config.json"
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(conf, f, indent=2)
    os.replace(tmp, path)
    return conf


ENV = {"gemini": "GEMINI_API_KEY", "deepseek": "DEEPSEEK_API_KEY", "serper": "SERPER_API_KEY"}


def key(provider):
    return (os.environ.get(ENV[provider]) or load()[provider + "_key"]).strip()
