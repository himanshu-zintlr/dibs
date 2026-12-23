"""A tiny DeepSeek client on the standard library: one JSON answer per call."""
import json
import time
import urllib.error
import urllib.request

URL = "https://api.deepseek.com/chat/completions"
MODEL = "deepseek-flash"
MEANING = {401: "DeepSeek rejected the key", 402: "your DeepSeek balance is empty", 429: "DeepSeek rate limit reached; try again later"}


class DeepSeekError(RuntimeError):
    pass


class DeepSeek:
    def __init__(self, key, opener=urllib.request.urlopen, sleep=time.sleep):
        self.key, self.opener, self.sleep = key, opener, sleep
        self.tokens = 0

    def _post(self, body):
        req = urllib.request.Request(URL, json.dumps(body).encode(), {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"})
        with self.opener(req, timeout=90) as resp:
            return json.loads(resp.read())

    def ask(self, system, user, max_tokens=8000):
        body = {"model": MODEL, "max_tokens": max_tokens, "temperature": 0, "thinking": {"type": "disabled"},
                "response_format": {"type": "json_object"},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
        problem = ""
        for attempt in range(2):  # one retry: DeepSeek documents blank answers and short overloads
            if attempt:
                self.sleep(2)
            try:
                data = self._post(body)
                choice = data["choices"][0]
                content = (choice["message"].get("content") or "").strip()
            except urllib.error.HTTPError as e:
                if e.code < 500:
                    raise DeepSeekError(MEANING.get(e.code, f"DeepSeek error {e.code}"))
                problem = f"DeepSeek error {e.code}"
                continue
            except OSError:
                problem = "could not reach DeepSeek"
                continue
            except (ValueError, KeyError, IndexError, TypeError, AttributeError):
                problem = "unreadable DeepSeek answer"
                continue
            self.tokens += (data.get("usage") or {}).get("total_tokens", 0)
            if choice.get("finish_reason") not in ("stop", None):
                raise DeepSeekError(f"DeepSeek stopped early ({choice['finish_reason']})")
            try:
                answer = json.loads(content)
            except ValueError:
                problem = "DeepSeek sent a blank or broken answer"
                continue
            if isinstance(answer, dict):
                return answer
            problem = "unreadable DeepSeek answer"
        raise DeepSeekError(problem)
