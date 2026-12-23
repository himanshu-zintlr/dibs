import pytest


@pytest.fixture(autouse=True)
def own_home(tmp_path, monkeypatch):
    """Never touch the real ~/.dibs, keys or webhook."""
    monkeypatch.setenv("DIBS_HOME", str(tmp_path / "home"))
    for name in ("DIBS_SLACK_WEBHOOK", "DEEPSEEK_API_KEY", "GEMINI_API_KEY", "SERPER_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(name, raising=False)
