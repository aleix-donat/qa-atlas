"""Redaction of secrets and sensitive payloads before logging or storing evidence."""

from __future__ import annotations

import re

_PATTERNS = [
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)bearer\s+[A-Za-z0-9._\-~+/=]{6,}"), "Bearer [REDACTED]"),
    (re.compile(r"(?i)(authorization|x-api-key|cookie|set-cookie)\s*[:=]\s*[^\s,;]+"), r"\1: [REDACTED]"),
    (re.compile(r'(?i)("?(?:password|passwd|secret|token|api[_-]?key)"?\s*[:=]\s*)"?[^",\s&}]+"?'), r"\1[REDACTED]"),
    (re.compile(r"\b\d{13,19}\b"), "[REDACTED_NUMBER]"),
]


def redact_text(text: str, max_len: int = 2000) -> str:
    out = text
    for pattern, repl in _PATTERNS:
        out = pattern.sub(repl, out)
    if len(out) > max_len:
        out = out[:max_len] + f"...[truncated {len(out) - max_len} chars]"
    return out


def redact_headers(headers: dict[str, str]) -> dict[str, str]:
    sensitive = {"authorization", "cookie", "set-cookie", "x-api-key", "proxy-authorization"}
    return {k: ("[REDACTED]" if k.lower() in sensitive else v) for k, v in headers.items()}
