from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class AIError(Exception):
    """Any failure to obtain a valid AI result. Callers must degrade gracefully."""


class AIUnavailable(AIError):
    pass


class AIInvalidOutput(AIError):
    pass


@dataclass
class LLMResponse:
    text: str
    input_tokens: int
    output_tokens: int
    model: str


class LLMProvider(Protocol):
    name: str
    model: str

    def complete(self, system: str, user: str, max_tokens: int, timeout: float) -> LLMResponse: ...
