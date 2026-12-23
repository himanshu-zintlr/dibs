"""Settings kept on this computer in ~/.dibs/config.json. An environment key always wins over a saved one."""
import json
import os

from .store import home

DEFAULTS = {"provider": "free", "deepseek_key": "", "pack": "", "auto_minutes": 0}
PROVIDERS = ("free", "deepseek", "claude")


def load():
    path = home() / "config.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}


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


def deepseek_key():
    return (os.environ.get("DEEPSEEK_API_KEY") or load()["deepseek_key"]).strip()
