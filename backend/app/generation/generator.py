"""Controlled test generation: structured proposals -> validation -> human review -> TestCase.

AI (or the deterministic fallback) proposes DSL steps. Steps are schema-validated, a Playwright code
draft is rendered FROM the validated steps for reviewers, and any AI-authored code is statically
checked but never executed. Only the validated steps can ever run, and only after approval.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.ai.base import AIError
from app.ai.schemas import ProposalsAI
from app.ai.service import AIService
from app.execution.dsl import (
    ApiRequest,
    ApiSpec,
    BrowserSpec,
    Click,
    ExpectHidden,
    ExpectText,
    ExpectUrl,
    ExpectVisible,
    Fill,
    Goto,
    Press,
    WaitMs,
    is_destructive,
    validate_spec,
)
from app.security.codecheck import check_python_draft


def render_code(test_type: str, spec: BrowserSpec | ApiSpec, title: str) -> str:
    fn = re.sub(r"\W+", "_", title.lower()).strip("_")[:50] or "generated"
    if test_type == "api":
        lines = [
            "import httpx",
            "",
            "",
            f"def test_{fn}(base_url: str) -> None:",
            "    client = httpx.Client(base_url=base_url, timeout=10)",
        ]
        for s in spec.steps:
            assert isinstance(s, ApiRequest)
            kw = f", json={s.json_body!r}" if s.json_body else ""
            lines.append(f"    r = client.request({s.method!r}, {s.path!r}{kw})")
            codes = s.expect_status if isinstance(s.expect_status, list) else [s.expect_status]
            lines.append(f"    assert r.status_code in {codes!r}")
            for c in s.expect_json:
                if c.exists is not None:
                    lines.append(f"    assert ({c.path!r} in r.json()) is {c.exists}")
                elif c.equals is not None:
                    lines.append(f"    assert r.json()[{c.path.split('.')[0]!r}] == {c.equals!r}")
        return "\n".join(lines) + "\n"
    lines = ["from playwright.sync_api import Page, expect", "", "", f"def test_{fn}(page: Page, base_url: str) -> None:"]
    for s in spec.steps:
        if isinstance(s, Goto):
            lines.append(f"    page.goto(base_url + {s.path!r})")
        elif isinstance(s, Click):
            lines.append(f"    page.locator({s.selector!r}).first.click()")
        elif isinstance(s, Fill):
            lines.append(f"    page.locator({s.selector!r}).first.fill({s.value!r})")
        elif isinstance(s, Press):
            lines.append(f"    page.locator({s.selector!r}).first.press({s.key!r})")
        elif isinstance(s, ExpectVisible):
            lines.append(f"    expect(page.locator({s.selector!r}).first).to_be_visible()")
        elif isinstance(s, ExpectHidden):
            lines.append(f"    expect(page.locator({s.selector!r}).first).to_be_hidden()")
        elif isinstance(s, ExpectText):
            lines.append(f"    expect(page.locator({s.selector!r}).first).to_contain_text({s.text!r})")
        elif isinstance(s, ExpectUrl):
            lines.append(f"    expect(page).to_have_url(re.compile({re.escape(s.contains)!r}))")
        elif isinstance(s, WaitMs):
            lines.append(f"    page.wait_for_timeout({s.ms})")
    return "\n".join(lines) + "\n"


def validate_proposal(
    test_type: str, steps: list[dict[str, Any]], ai_code: str, allowed_hosts: set[str], is_synthetic: bool
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "spec_valid": False,
        "schema_errors": [],
        "destructive": [],
        "code": None,
        "ai_draft": None,
        "requires_synthetic_target": False,
    }
    try:
        spec = validate_spec(test_type, {"steps": steps})
    except (ValidationError, ValueError) as exc:
        result["schema_errors"] = (
            [f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()][:8]
            if isinstance(exc, ValidationError)
            else [str(exc)]
        )
        result["ok"] = False
        return result
    result["spec_valid"] = True
    result["destructive"] = is_destructive(test_type, spec)
    result["requires_synthetic_target"] = bool(result["destructive"])
    rendered = render_code(test_type, spec, "x")
    result["code"] = check_python_draft(rendered, allowed_hosts)
    if ai_code.strip():
        result["ai_draft"] = check_python_draft(ai_code, allowed_hosts)
        result["ai_draft"]["note"] = "AI-authored draft shown for review only; it is never executed."
    blocked = bool(result["destructive"]) and not is_synthetic
    result["blocked_reason"] = (
        "contains state-changing actions and the target is not a synthetic application" if blocked else None
    )
    result["ok"] = result["code"]["ok"] and not blocked
    return result


def deterministic_proposals(requirement: str, api_routes: list[str]) -> list[dict[str, Any]]:
    """Keyword/route-driven templates used when no AI provider is available (clearly labelled)."""
    req = requirement.lower()
    out: list[dict[str, Any]] = []
    if "search" in req:
        out.append(
            {
                "title": "Search returns matching products",
                "type": "browser",
                "preconditions": ["Catalogue contains 'Backpack'"],
                "expected": ["Matching product card is displayed"],
                "test_data": {"query": "Backpack"},
                "steps": [
                    {"action": "goto", "path": "/products"},
                    {"action": "fill", "selector": "#q", "value": "Backpack"},
                    {"action": "click", "selector": "#search-btn"},
                    {"action": "expect_visible", "selector": "[data-testid=product-1]"},
                ],
            }
        )
    if "register" in req or "sign up" in req:
        out.append(
            {
                "title": "User can register with valid details",
                "type": "browser",
                "preconditions": ["E-mail not yet registered"],
                "expected": ["Confirmation message 'Registered' appears"],
                "test_data": {"email": "gen.user@example.test"},
                "steps": [
                    {"action": "goto", "path": "/register"},
                    {"action": "fill", "selector": "#email", "value": "gen.user@example.test"},
                    {"action": "fill", "selector": "#password", "value": "Synthetic#1234"},
                    {"action": "click", "selector": "button[type=submit]"},
                    {"action": "expect_text", "selector": "#msg", "text": "Registered"},
                ],
            }
        )
    if "invalid" in req and ("email" in req or "validation" in req):
        out.append(
            {
                "title": "Registration rejects invalid e-mail",
                "type": "api",
                "preconditions": [],
                "expected": ["HTTP 422 for malformed e-mail"],
                "test_data": {"email": "not-an-email"},
                "steps": [
                    {
                        "action": "x",
                        "method": "POST",
                        "path": "/api/register",
                        "json": {"email": "not-an-email", "password": "Synthetic#1234"},
                        "expect_status": 422,
                    }
                ],
            }
        )
    if "cart" in req or "checkout" in req:
        out.append(
            {
                "title": "Checkout page offers an order button",
                "type": "browser",
                "preconditions": ["Cart may be empty"],
                "expected": ["Place order button is visible"],
                "test_data": {},
                "steps": [{"action": "goto", "path": "/checkout"}, {"action": "expect_visible", "selector": "#place-order"}],
            }
        )
    for r in api_routes[:3]:
        if r.startswith("/api/") and "{" not in r and not r.startswith("/api/health"):
            out.append(
                {
                    "title": f"GET {r} responds successfully",
                    "type": "api",
                    "preconditions": [],
                    "expected": ["HTTP 200 with JSON body"],
                    "test_data": {},
                    "steps": [{"method": "GET", "path": r, "expect_status": 200}],
                }
            )
    return out[:5]


def _normalise_api_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{k: v for k, v in s.items() if k != "action"} for s in steps]


def generate(
    db: Session, ai: AIService, requirement: str, api_routes: list[str], allowed_hosts: set[str], is_synthetic: bool, use_ai: bool
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return (validated proposal dicts, meta). Falls back to deterministic templates if AI is unavailable."""
    meta: dict[str, Any] = {"origin": "deterministic", "degraded": False}
    raw: list[dict[str, Any]] = []
    if use_ai and ai.available:
        try:
            out = ai.structured(
                db,
                "test_generation",
                ProposalsAI,
                "Propose up to 3 test cases for the requirement. Steps must use ONLY these actions: goto(path), click(selector), "
                "fill(selector,value), press(selector,key), expect_visible, expect_hidden, expect_text(selector,text), "
                "expect_url(contains), wait_ms(ms) for browser tests; API tests use steps with method, path, json, "
                "expect_status, expect_json, max_ms. Paths must be relative.",
                {"requirement": requirement, "known_api_routes": api_routes[:30]},
            )
            raw = [p.model_dump() for p in out.proposals]
            meta = {"origin": "ai", "provider": ai.label, "degraded": False}
        except AIError as exc:
            meta = {"origin": "deterministic", "degraded": True, "reason": str(exc)[:160]}
    elif use_ai:
        meta = {"origin": "deterministic", "degraded": True, "reason": "no AI provider configured"}
    if not raw:
        raw = deterministic_proposals(requirement, api_routes)
    proposals: list[dict[str, Any]] = []
    for p in raw:
        steps = _normalise_api_steps(p["steps"]) if p["type"] == "api" else p["steps"]
        val = validate_proposal(p["type"], steps, p.get("code_draft", ""), allowed_hosts, is_synthetic)
        code = (
            render_code(p["type"], validate_spec(p["type"], {"steps": steps}), p["title"])
            if val["spec_valid"]
            else p.get("code_draft", "")
        )
        proposals.append(
            {
                **p,
                "spec": {"steps": steps},
                "code_draft": code,
                "validation": val,
                "status": "draft" if val["ok"] else "rejected_by_validation",
                "origin": meta["origin"],
            }
        )
    return proposals, meta
