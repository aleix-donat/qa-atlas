"""Browser test worker. Runs ONE test in its own process so it can be hard-killed on timeout/cancel.

Protocol: JSON job on stdin, single JSON result on the last stdout line prefixed with RESULT:.
The worker enforces the target allowlist itself for every request the browser makes.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

from app.execution.dsl import BrowserSpec, Click, ExpectHidden, ExpectText, ExpectUrl, ExpectVisible, Fill, Goto, Press, WaitMs
from app.security.redact import redact_text
from app.security.targets import AllowedEntry, TargetNotAllowed, TargetPolicy

STEP_TIMEOUT_MS = 8000
MAX_NETWORK_EVENTS = 250


class StepFailure(Exception):
    def __init__(self, message: str, expected: str, actual: str, category: str) -> None:
        super().__init__(message)
        self.expected, self.actual, self.category = expected, actual, category


def run_job(job: dict[str, Any]) -> dict[str, Any]:
    from playwright.sync_api import Error as PwError
    from playwright.sync_api import TimeoutError as PwTimeout
    from playwright.sync_api import sync_playwright

    spec = BrowserSpec.model_validate(job["spec"])
    base = job["base_url"].rstrip("/")
    policy = TargetPolicy([AllowedEntry(**e) for e in job["allowed"]])
    out_dir = Path(job["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    now = lambda: int((time.monotonic() - t0) * 1000)  # noqa: E731
    console: list[dict[str, Any]] = []
    network: list[dict[str, Any]] = []
    blocked: list[str] = []
    evidence: list[dict[str, Any]] = []
    result: dict[str, Any] = {
        "status": "passed",
        "stage": None,
        "error": None,
        "expected": None,
        "actual": None,
        "category": None,
    }
    step_timeout = min(STEP_TIMEOUT_MS, int(job["timeout_s"] * 1000))

    with sync_playwright() as pw:
        args = ["--disable-dev-shm-usage"] + (["--no-sandbox"] if job.get("no_sandbox") else [])
        browser = pw.chromium.launch(headless=job["headless"], args=args)
        try:
            ctx = browser.new_context(viewport={"width": 1280, "height": 800}, service_workers="block", accept_downloads=False)

            def guard(route: Any) -> None:
                url = route.request.url
                if url.startswith(("data:", "blob:", "about:")):
                    return route.continue_()
                try:
                    policy.check(url)
                except TargetNotAllowed as exc:
                    blocked.append(f"{url} ({exc.reason})")
                    return route.abort("blockedbyclient")
                return route.continue_()

            ctx.route("**/*", guard)
            ctx.tracing.start(screenshots=True, snapshots=True, sources=False)
            page = ctx.new_page()
            page.set_default_timeout(step_timeout)
            page.on(
                "console",
                lambda m: (
                    console.append(
                        {"t": now(), "type": m.type, "text": redact_text(m.text, 400), "url": m.location.get("url", "")}
                    )
                    if m.type in ("error", "warning")
                    else None
                ),
            )
            page.on(
                "pageerror",
                lambda e: console.append({"t": now(), "type": "pageerror", "text": redact_text(str(e), 400), "url": ""}),
            )

            def on_failed(req: Any) -> None:
                if len(network) < MAX_NETWORK_EVENTS:
                    network.append(
                        {
                            "t": now(),
                            "method": req.method,
                            "url": req.url,
                            "status": 0,
                            "failure": req.failure or "failed",
                            "resource": req.resource_type,
                        }
                    )

            def on_response(resp: Any) -> None:
                if len(network) >= MAX_NETWORK_EVENTS:
                    return
                ev = {
                    "t": now(),
                    "method": resp.request.method,
                    "url": resp.url,
                    "status": resp.status,
                    "resource": resp.request.resource_type,
                }
                if resp.status >= 400 or "/api/" in resp.url:
                    try:
                        ev["body_snippet"] = redact_text(resp.text(), 500)
                    except Exception:  # body may be unavailable after navigation
                        ev["body_snippet"] = ""
                network.append(ev)

            page.on("requestfailed", on_failed)
            page.on("response", on_response)

            try:
                for i, step in enumerate(spec.steps, 1):
                    result["stage"] = f"step {i}: {step.action}" + (f" {getattr(step, 'selector', getattr(step, 'path', ''))}")
                    if job["timeout_s"] and time.monotonic() - t0 > job["timeout_s"]:
                        raise StepFailure("test deadline exceeded", "test completes in time", "deadline exceeded", "timeout")
                    _exec(page, step, base, PwTimeout)
                result["stage"] = "completed"
            except StepFailure as sf:
                result.update(status="failed", error=str(sf), expected=sf.expected, actual=sf.actual, category=sf.category)
            except PwTimeout as exc:
                result.update(
                    status="failed",
                    error=redact_text(str(exc).splitlines()[0], 300),
                    expected="step completes",
                    actual="timed out",
                    category="timeout",
                )
            except PwError as exc:
                result.update(
                    status="error",
                    error=redact_text(str(exc).splitlines()[0], 300),
                    expected="step completes",
                    actual="browser error",
                    category="navigation_error",
                )

            # ---- evidence capture (always attempted, never allowed to mask the verdict)
            try:
                shot = out_dir / "screenshot.png"
                page.screenshot(path=str(shot), full_page=False)
                evidence.append(
                    {
                        "kind": "screenshot",
                        "title": "Final page state",
                        "path": "screenshot.png",
                        "seq_ms": now(),
                        "data": {"url": page.url},
                    }
                )
            except Exception as exc:
                evidence.append(
                    {"kind": "timing", "title": "screenshot unavailable", "seq_ms": now(), "data": {"error": str(exc)[:200]}}
                )
            try:
                dom = page.evaluate("""() => ({title: document.title, h1: [...document.querySelectorAll('h1')].map(e=>e.innerText).slice(0,3),
                    text: document.body ? document.body.innerText.slice(0,1200) : '', ready: document.readyState})""")
                dom["url"] = page.url
                evidence.append({"kind": "dom", "title": "Page snapshot", "seq_ms": now(), "data": dom})
            except Exception:
                pass
            if result["status"] != "passed":
                try:
                    ctx.tracing.stop(path=str(out_dir / "trace.zip"))
                    evidence.append(
                        {"kind": "trace", "title": "Playwright trace", "path": "trace.zip", "seq_ms": now(), "data": {}}
                    )
                except Exception:
                    pass
            else:
                try:
                    ctx.tracing.stop()
                except Exception:
                    pass
        finally:
            try:
                browser.close()
            except Exception:
                pass

    if console:
        evidence.append(
            {"kind": "console", "title": f"{len(console)} console messages", "seq_ms": now(), "data": {"messages": console[:100]}}
        )
    if network:
        evidence.append(
            {"kind": "network", "title": f"{len(network)} network events", "seq_ms": now(), "data": {"events": network}}
        )
    if blocked:
        evidence.append(
            {"kind": "network", "title": "Requests blocked by target policy", "seq_ms": now(), "data": {"blocked": blocked[:50]}}
        )
    result["evidence"] = evidence
    result["duration_ms"] = now()
    return result


def _exec(page: Any, step: Any, base: str, PwTimeout: type[Exception]) -> None:
    if isinstance(step, Goto):
        resp = page.goto(base + step.path, wait_until="load")
        if resp is not None and resp.status >= 400:
            raise StepFailure(
                f"navigation returned HTTP {resp.status}",
                "HTTP status < 400",
                f"HTTP {resp.status} for {step.path}",
                "navigation_error",
            )
    elif isinstance(step, Click):
        try:
            page.locator(step.selector).first.click()
        except PwTimeout as exc:
            raise StepFailure(
                "element to click not found",
                f"clickable element '{step.selector}'",
                _diag(page, step.selector),
                "element_missing",
            ) from exc
    elif isinstance(step, Fill):
        try:
            page.locator(step.selector).first.fill(step.value)
        except PwTimeout as exc:
            raise StepFailure(
                "field to fill not found", f"fillable element '{step.selector}'", _diag(page, step.selector), "element_missing"
            ) from exc
    elif isinstance(step, Press):
        page.locator(step.selector).first.press(step.key)
    elif isinstance(step, ExpectVisible):
        try:
            page.locator(step.selector).first.wait_for(state="visible")
        except PwTimeout as exc:
            raise StepFailure(
                "expected element is not visible", f"'{step.selector}' visible", _diag(page, step.selector), "element_missing"
            ) from exc
    elif isinstance(step, ExpectHidden):
        try:
            page.locator(step.selector).first.wait_for(state="hidden")
        except PwTimeout as exc:
            raise StepFailure(
                "element still visible", f"'{step.selector}' hidden", "element is visible", "assertion_failed"
            ) from exc
    elif isinstance(step, ExpectText):
        loc = page.locator(step.selector).first
        try:
            loc.wait_for(state="visible")
        except PwTimeout as exc:
            raise StepFailure(
                "element for text check not found",
                f"'{step.selector}' containing '{step.text}'",
                _diag(page, step.selector),
                "element_missing",
            ) from exc
        deadline = time.monotonic() + 4
        actual = ""
        while time.monotonic() < deadline:
            actual = loc.inner_text()
            if step.text.lower() in actual.lower():
                return
            page.wait_for_timeout(150)
        raise StepFailure(
            "text mismatch",
            f"'{step.selector}' contains '{step.text}'",
            f"text was '{redact_text(actual, 200)}'",
            "assertion_failed",
        )
    elif isinstance(step, ExpectUrl):
        try:
            page.wait_for_url(lambda u: step.contains in u, timeout=4000)
        except PwTimeout as exc:
            raise StepFailure(
                "unexpected url", f"url contains '{step.contains}'", f"url is {page.url}", "assertion_failed"
            ) from exc
    elif isinstance(step, WaitMs):
        page.wait_for_timeout(step.ms)


def _diag(page: Any, selector: str) -> str:
    try:
        count = page.locator(selector).count()
        return f"{count} element(s) match; page '{page.title()}' at {page.url}"
    except Exception:
        return "page unavailable"


def main() -> None:
    job = json.loads(sys.stdin.read())
    try:
        res = run_job(job)
    except Exception as exc:  # worker crash is reported, never swallowed
        res = {
            "status": "error",
            "error": redact_text(f"{type(exc).__name__}: {exc}", 400),
            "category": "infrastructure",
            "stage": "worker",
            "expected": None,
            "actual": "worker crashed",
            "evidence": [],
            "duration_ms": 0,
        }
    sys.stdout.write("\nRESULT:" + json.dumps(res) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
