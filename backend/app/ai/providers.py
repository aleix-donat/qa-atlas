from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from app.ai.base import AIUnavailable, LLMResponse


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str, model: str) -> None:
        import anthropic  # imported lazily: tests never need the network client

        self._client = anthropic.Anthropic(api_key=api_key, max_retries=0)
        self.model = model

    def complete(self, system: str, user: str, max_tokens: int, timeout: float) -> LLMResponse:
        import anthropic

        try:
            msg = self._client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                timeout=timeout,
                messages=[{"role": "user", "content": user}],
            )
        except anthropic.APIError as exc:  # includes timeouts, rate limits, connection errors
            raise AIUnavailable(f"{type(exc).__name__}") from exc
        text = "".join(getattr(b, "text", "") for b in msg.content)
        return LLMResponse(text, msg.usage.input_tokens, msg.usage.output_tokens, self.model)


class MockProvider:
    """Deterministic stand-in used by tests and by the offline demo mode.

    `handler(system, user) -> dict | str` produces the reply. It never calls a network and is
    always labelled as a mock in stored results and in the UI.
    """

    name = "mock"
    model = "mock-deterministic-1"

    def __init__(self, handler: Callable[[str, str], Any] | None = None, fail_times: int = 0) -> None:
        self.handler = handler or (lambda s, u: {})
        self.fail_times = fail_times
        self.calls = 0

    def complete(self, system: str, user: str, max_tokens: int, timeout: float) -> LLMResponse:
        self.calls += 1
        if self.fail_times > 0:
            self.fail_times -= 1
            raise AIUnavailable("mock provider failure")
        out = self.handler(system, user)
        text = out if isinstance(out, str) else json.dumps(out)
        return LLMResponse(text, max(1, len(user) // 4), max(1, len(text) // 4), self.model)
