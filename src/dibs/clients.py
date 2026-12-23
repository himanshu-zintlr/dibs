"""Tiny AI clients on the standard library: a key, a question, one JSON object back."""
import json
import re
import time
import urllib.error
import urllib.request

WAITS = (2, 6, 15, 30, 60)  # seconds between tries while a server is busy


class AIError(RuntimeError):
    pass


class KeyClient:
    """Shared behaviour. A subclass says how to ask (request) and how to read the reply (read)."""
    name, limit_hint, done = "", "", ()

    def __init__(self, key, opener=urllib.request.urlopen, sleep=time.sleep):
        self.key, self.opener, self.sleep = key, opener, sleep
        self.tokens = 0

    def vary(self, body):
        body["temperature"] = .4

    def _explain(self, e):
        """Return a plain message, and how many seconds to wait before another try (None means give up)."""
        try:
            detail = e.read(4000).decode("utf-8", "replace")
        except (OSError, AttributeError):
            detail = ""
        if e.code in (401, 403) or "API_KEY_INVALID" in detail:
            return f"{self.name} rejected the key", None
        if e.code == 402:
            return f"your {self.name} balance is empty", None
        if e.code == 429:
            asked = re.search(r'"retryDelay":\s*"(\d+)', detail)  # Google says how long a per-minute limit lasts
            wait = int(asked[1]) + 1 if asked and int(asked[1]) <= 60 and "PerDay" not in detail else None
            return f"{self.name} rate limit reached; try again later{self.limit_hint}", wait
        if e.code >= 500:
            return f"{self.name} is too busy right now (error {e.code}); try again in a few minutes", 0
        return f"{self.name} error {e.code}", None

    def ask(self, system, user, max_tokens=8000):
        url, headers, body = self.request(system, user, max_tokens)
        problem, bad_answers, asked = "", 0, 0
        for wait in (0, *WAITS):  # a busy server gets every try, a bad answer only two more
            if bad_answers > 2:
                break
            if bad_answers:
                self.vary(body)  # the same question gets the same broken answer
            if wait:
                self.sleep(max(wait, asked))
            try:
                req = urllib.request.Request(url, json.dumps(body).encode(), {**headers, "Content-Type": "application/json"})
                with self.opener(req, timeout=90) as resp:
                    content, finish, tokens = self.read(json.loads(resp.read()))
            except urllib.error.HTTPError as e:
                problem, asked = self._explain(e)
                if asked is None:
                    raise AIError(problem)
                continue
            except OSError:
                problem = f"could not reach {self.name}"
                continue
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                problem, bad_answers = f"unreadable {self.name} answer", bad_answers + 1
                continue
            self.tokens += tokens or 0
            if finish not in (*self.done, None):
                raise AIError(f"{self.name} stopped early ({finish})")
            try:
                answer = json.loads(content or "")
            except ValueError:
                problem, bad_answers = f"{self.name} sent a blank or broken answer", bad_answers + 1
                continue
            if isinstance(answer, list) and answer and all(isinstance(a, dict) for a in answer):
                answer = {"items": answer}  # sometimes the wrapper is left out
            if isinstance(answer, dict):
                return answer
            problem, bad_answers = f"unreadable {self.name} answer", bad_answers + 1
        raise AIError(problem)


class DeepSeek(KeyClient):
    name, done = "DeepSeek", ("stop",)

    def request(self, system, user, max_tokens):
        return "https://api.deepseek.com/chat/completions", {"Authorization": f"Bearer {self.key}"}, {
            "model": "deepseek-flash", "max_tokens": max_tokens, "temperature": 0, "thinking": {"type": "disabled"},
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}

    def read(self, data):
        choice = data["choices"][0]
        return choice["message"].get("content"), choice.get("finish_reason"), (data.get("usage") or {}).get("total_tokens")


class Gemini(KeyClient):
    name, done, limit_hint = "Gemini", ("STOP",), ". The free plan resets every day"
    model = "gemini-3.5-flash-lite"

    def request(self, system, user, max_tokens):
        return f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent", {"x-goog-api-key": self.key}, {
            "systemInstruction": {"parts": [{"text": system}]}, "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": max_tokens, "responseMimeType": "application/json"}}

    def vary(self, body):
        body["generationConfig"]["temperature"] = .4

    def read(self, data):
        if (data.get("promptFeedback") or {}).get("blockReason"):
            raise AIError("Gemini refused to read these posts")
        choice = data["candidates"][0]
        parts = (choice.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        return text, choice.get("finishReason"), (data.get("usageMetadata") or {}).get("totalTokenCount")


CLIENTS = {"gemini": Gemini, "deepseek": DeepSeek}
