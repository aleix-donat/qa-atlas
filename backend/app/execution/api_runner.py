"""In-process API test runner (httpx, no redirects, allowlist enforced before each request)."""

from __future__ import annotations

import time
from typing import Any

import httpx

from app.execution.dsl import ApiSpec, JsonCheck
from app.security.redact import redact_text
from app.security.targets import TargetNotAllowed, TargetPolicy

_MISSING = object()


def _dig(data: Any, path: str) -> Any:
    cur = data
    for token in path.replace("[", ".").replace("]", "").split("."):
        if token == "":
            continue
        if isinstance(cur, list):
            try:
                cur = cur[int(token)]
            except (ValueError, IndexError):
                return _MISSING
        elif isinstance(cur, dict) and token in cur:
            cur = cur[token]
        else:
            return _MISSING
    return cur


def _check_json(check: JsonCheck, body: Any) -> str | None:
    val = _dig(body, check.path)
    if check.exists is not None:
        if (val is not _MISSING) != check.exists:
            return f"json path '{check.path}' exists={val is not _MISSING}, expected exists={check.exists}"
        return None
    if val is _MISSING:
        return f"json path '{check.path}' is missing"
    if check.equals is not None and val != check.equals:
        return f"json path '{check.path}' = {val!r}, expected {check.equals!r}"
    if check.type is not None:
        py: Any = {"string": str, "number": (int, float), "boolean": bool, "array": list, "object": dict}[check.type]
        if not isinstance(val, py) or (check.type == "number" and isinstance(val, bool)):
            return f"json path '{check.path}' has type {type(val).__name__}, expected {check.type}"
    if check.gt is not None and not (isinstance(val, int | float) and val > check.gt):
        return f"json path '{check.path}' = {val!r}, expected > {check.gt}"
    if check.min_len is not None and not (hasattr(val, "__len__") and len(val) >= check.min_len):
        return f"json path '{check.path}' length below {check.min_len}"
    return None


def run_api_test(spec: ApiSpec, base_url: str, policy: TargetPolicy, timeout: float, cancel: Any = None) -> dict[str, Any]:
    t_start = time.monotonic()
    evidence: list[dict[str, Any]] = []
    outcome: dict[str, Any] = {
        "status": "passed",
        "stage": None,
        "error": None,
        "expected": None,
        "actual": None,
        "category": None,
        "evidence": evidence,
    }
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        for i, req in enumerate(spec.steps, 1):
            if cancel is not None and cancel.is_set():
                outcome.update(status="cancelled", stage=f"before request {i}")
                break
            outcome["stage"] = f"request {i}: {req.method} {req.path}"
            url = base_url.rstrip("/") + req.path
            try:
                policy.check(url)
            except TargetNotAllowed as exc:
                outcome.update(status="error", error=f"blocked by target policy: {exc.reason}", category="policy_blocked")
                return outcome
            t0 = time.monotonic()
            try:
                resp = client.request(req.method, url, json=req.json_body)
            except httpx.TimeoutException:
                outcome.update(
                    status="timeout",
                    error=f"request timed out after {timeout}s",
                    category="timeout",
                    expected=f"response from {req.path}",
                    actual="no response",
                )
                return outcome
            except httpx.HTTPError as exc:
                outcome.update(
                    status="error",
                    error=f"connection error: {type(exc).__name__}",
                    category="infrastructure",
                    expected=f"response from {req.path}",
                    actual="connection failed",
                )
                return outcome
            ms = int((time.monotonic() - t0) * 1000)
            snippet = redact_text(resp.text, 600)
            evidence.append(
                {
                    "kind": "http",
                    "title": f"{req.method} {req.path} -> {resp.status_code}",
                    "seq_ms": int((time.monotonic() - t_start) * 1000),
                    "data": {
                        "method": req.method,
                        "path": req.path,
                        "status": resp.status_code,
                        "ms": ms,
                        "body_snippet": snippet,
                        "content_type": resp.headers.get("content-type", ""),
                    },
                }
            )
            allowed = req.expect_status if isinstance(req.expect_status, list) else [req.expect_status]
            if resp.status_code not in allowed:
                outcome.update(
                    status="failed",
                    category="http_status",
                    expected=f"status {allowed}",
                    actual=f"status {resp.status_code}: {snippet[:200]}",
                    error=f"unexpected status {resp.status_code}",
                )
                return outcome
            if req.max_ms is not None and ms > req.max_ms:
                outcome.update(
                    status="failed",
                    category="slow_response",
                    expected=f"response within {req.max_ms}ms",
                    actual=f"{ms}ms",
                    error=f"response took {ms}ms (limit {req.max_ms}ms)",
                )
                return outcome
            if req.expect_json:
                try:
                    body = resp.json()
                except ValueError:
                    outcome.update(
                        status="failed",
                        category="invalid_body",
                        expected="JSON body",
                        actual=snippet[:200],
                        error="response body is not valid JSON",
                    )
                    return outcome
                for check in req.expect_json:
                    problem = _check_json(check, body)
                    if problem:
                        outcome.update(
                            status="failed",
                            category="assertion_failed",
                            expected=f"{check.path} satisfies {check.model_dump(exclude_none=True)}",
                            actual=problem,
                            error=problem,
                        )
                        return outcome
    return outcome
