"""One primary backend (local Ollama). FakeLLM exists only for tests."""
import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from . import config


class LLMError(Exception):
    """Backend unreachable, timed out or returned an HTTP error."""


@dataclass
class LLMResult:
    text: str
    latency_ms: int
    model: str
    backend: str


class OllamaClient:
    backend = "ollama"

    def __init__(self, base_url: str = config.OLLAMA_URL, model: str = config.MODEL,
                 timeout: float = 120.0):
        self.base_url, self.model, self.timeout = base_url.rstrip("/"), model, timeout

    def complete(self, system: str, user: str, schema: dict) -> LLMResult:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "stream": False,
            "think": False,
            "format": schema,
            "options": {"temperature": 0, "num_ctx": 4096},
            "keep_alive": "10m",
        }
        t0 = time.perf_counter()
        try:
            r = httpx.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout)
            r.raise_for_status()
            text = r.json()["message"]["content"]
        except (httpx.HTTPError, KeyError, ValueError) as e:
            raise LLMError(f"{type(e).__name__}: {e}") from e
        return LLMResult(text, int((time.perf_counter() - t0) * 1000), self.model, self.backend)


class FakeLLM:
    """Scripted responses for tests. Each item is a str, an Exception, or a callable(user)->str."""

    backend = "fake"
    model = "fake"

    def __init__(self, script: list | Callable[[str], str]):
        self.script, self.calls = script, 0

    def complete(self, system: str, user: str, schema: dict) -> LLMResult:
        self.calls += 1
        item = self.script(user) if callable(self.script) else self.script[
            min(self.calls - 1, len(self.script) - 1)]
        if isinstance(item, Exception):
            raise item
        return LLMResult(item, 1, self.model, self.backend)
