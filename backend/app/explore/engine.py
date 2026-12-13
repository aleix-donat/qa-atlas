"""State-aware, policy-bound exploratory testing with Playwright.

Strategy: best-first search over (url, interaction-signature) states. Priority favours critical
paths (login/checkout/...), forms, and states not yet seen; duplicates are skipped by state hash.
Safety policy:
  * every navigation and sub-request is checked against the target allowlist;
  * non-synthetic targets: GET navigation and a short list of read-only button labels only,
    no form submission, no data entry;
  * synthetic targets (is_synthetic=true): forms are filled with synthetic data and submitted,
    destructive-looking controls are still skipped unless the policy explicitly allows them.
"""

from __future__ import annotations

import hashlib
import heapq
import re
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urldefrag, urljoin, urlsplit

from app.security.targets import TargetNotAllowed, TargetPolicy

CRITICAL = re.compile(r"(?i)(login|signin|register|signup|checkout|cart|payment|profile|account|order)")
DESTRUCTIVE = re.compile(r"(?i)\b(delete|remove|destroy|purge|drop|pay now|wire|deactivate|unsubscribe|logout|sign out)\b")
SAFE_CLICK = re.compile(r"(?i)\b(search|filter|next|previous|show|more|expand|open|view|sort|add to cart)\b")


@dataclass
class ExploreLimits:
    max_pages: int = 15
    max_actions: int = 60
    max_seconds: int = 120


@dataclass
class ExploreCallbacks:
    step: Callable[[str, str, str, str, str, dict[str, Any]], None]
    finding: Callable[[str, str, str, dict[str, Any], str | None], None]
    route: Callable[[str], None]
    screenshot_dir: str = ""
    cancelled: Callable[[], bool] = lambda: False


@dataclass(order=True)
class _Item:
    priority: float
    url: str = field(compare=False)
    depth: int = field(compare=False, default=0)


GATHER_JS = """() => {
  const vis = e => { const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const labeled = e => !!(e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || e.getAttribute('title') ||
    (e.id && document.querySelector('label[for="' + CSS.escape(e.id) + '"]')) || e.closest('label'));
  const inputs = [...document.querySelectorAll('input:not([type=hidden]), textarea, select')].filter(vis).map((e, i) =>
    ({tag: e.tagName.toLowerCase(), type: e.type || '', id: e.id, name: e.name, labeled: labeled(e), form: e.form ? [...document.forms].indexOf(e.form) : -1}));
  return {
    links: [...document.querySelectorAll('a[href]')].filter(vis).map(a => ({href: a.getAttribute('href'), text: (a.innerText || '').trim().slice(0, 60)})),
    buttons: [...document.querySelectorAll('button, [role=button], input[type=button]')].filter(vis).map(b => ({text: (b.innerText || b.value || '').trim().slice(0, 60), submit: b.type === 'submit'})),
    inputs, forms: document.forms.length,
    imgNoAlt: [...document.querySelectorAll('img')].filter(i => !i.hasAttribute('alt')).length,
    h1: document.querySelectorAll('h1').length, textLen: (document.body ? document.body.innerText : '').length,
    status: [...document.querySelectorAll('[role=status],[role=alert]')].map(e => e.innerText.trim()).filter(Boolean).slice(0, 3)
  };
}"""


def _hash(url: str, info: dict[str, Any]) -> str:
    sig = (
        urlsplit(url).path
        + "|"
        + ",".join(sorted(b["text"] for b in info["buttons"]))
        + "|"
        + ",".join(sorted(f"{i['type']}:{i['name']}" for i in info["inputs"]))
    )
    return hashlib.sha1(sig.encode(), usedforsecurity=False).hexdigest()[:12]


def synthetic_value(inp: dict[str, Any], n: int) -> str:
    kind, name = (inp.get("type") or "").lower(), (inp.get("name") or inp.get("id") or "").lower()
    if kind == "email" or "email" in name:
        return f"explorer{n}@example.test"
    if kind == "password" or "pass" in name:
        return "Synthetic#1234"
    if kind == "number":
        return "1"
    return "synthetic-text"


def explore(
    base_url: str,
    policy: TargetPolicy,
    is_synthetic: bool,
    limits: ExploreLimits,
    cb: ExploreCallbacks,
    critical_paths: list[str],
    headless: bool,
    no_sandbox: bool,
    cancel: threading.Event,
) -> dict[str, Any]:
    from playwright.sync_api import Error as PwError
    from playwright.sync_api import sync_playwright

    t0 = time.monotonic()
    origin = "{0.scheme}://{0.netloc}".format(urlsplit(base_url))
    seen_states: set[str] = set()
    seen_urls: set[str] = set()
    seen_findings: set[tuple[str, str, str]] = set()
    heap: list[_Item] = []
    stats: dict[str, Any] = {
        "pages": 0,
        "states": 0,
        "actions": 0,
        "findings": 0,
        "skipped_duplicates": 0,
        "policy_skips": 0,
        "discovered": 1,
    }
    seq = 0

    def prio(url: str, depth: int, form: bool = False) -> float:
        p = (
            1.0
            + (3.0 if CRITICAL.search(url) or any(c in url for c in critical_paths) else 0)
            + (1.5 if form else 0)
            - 0.3 * depth
        )
        return -p  # heapq is a min-heap

    def budget_ok() -> bool:
        return (
            not cancel.is_set()
            and not cb.cancelled()
            and stats["pages"] < limits.max_pages
            and stats["actions"] < limits.max_actions
            and time.monotonic() - t0 < limits.max_seconds
        )

    def record_step(action: str, target: str, url: str, state: str, detail: dict[str, Any] | None = None) -> None:
        nonlocal seq
        seq += 1
        cb.step(action, target, url, state, (detail or {}).get("outcome", "ok"), detail or {})

    def find(kind: str, sev: str, url: str, detail: dict[str, Any], page: Any = None, key: str = "") -> None:
        k = (kind, urlsplit(url).path, key or str(sorted(detail.items()))[:120])
        if k in seen_findings:
            return
        seen_findings.add(k)
        shot = None
        if page is not None and cb.screenshot_dir and sev in ("high", "medium"):
            try:
                shot = f"{cb.screenshot_dir}/finding_{len(seen_findings)}.png"
                page.screenshot(path=shot)
            except Exception:
                shot = None
        stats["findings"] += 1
        cb.finding(kind, sev, url, detail, shot)

    heapq.heappush(heap, _Item(prio(base_url, 0), base_url, 0))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=headless, args=["--disable-dev-shm-usage"] + (["--no-sandbox"] if no_sandbox else [])
        )
        try:
            ctx = browser.new_context(service_workers="block", accept_downloads=False)

            def guard(route: Any) -> None:
                if route.request.url.startswith(("data:", "blob:", "about:")) or policy.is_allowed(route.request.url):
                    return route.continue_()
                stats["policy_skips"] += 1
                return route.abort("blockedbyclient")

            ctx.route("**/*", guard)
            page = ctx.new_page()
            page.set_default_timeout(5000)
            page_console: list[str] = []
            page_failed: list[str] = []
            page_http: list[tuple[int, str]] = []
            page.on("console", lambda m: page_console.append(m.text[:200]) if m.type == "error" else None)
            page.on("pageerror", lambda e: page_console.append("pageerror: " + str(e)[:200]))
            page.on("requestfailed", lambda r: page_failed.append(f"{r.method} {r.url}"))
            page.on("response", lambda r: page_http.append((r.status, r.url)) if r.status >= 400 else None)

            def visit(url: str) -> tuple[int, int]:
                page_console.clear()
                page_failed.clear()
                page_http.clear()
                t = time.monotonic()
                resp = page.goto(url, wait_until="load")
                return (resp.status if resp else 0), int((time.monotonic() - t) * 1000)

            def report_runtime(url: str) -> None:
                for status, u in page_http:
                    if u.rstrip("/") == url.rstrip("/"):
                        continue
                    find("http_error", "high" if status >= 500 else "medium", url, {"status": status, "request": u}, page, u)
                for msg in page_console:
                    find("console_error", "medium", url, {"message": msg}, page, msg[:60])
                for f in page_failed:
                    find("failed_request", "medium", url, {"request": f}, page, f)

            while heap and budget_ok():
                item = heapq.heappop(heap)
                url = urldefrag(item.url)[0]
                if url in seen_urls:
                    continue
                try:
                    policy.check(url)
                except TargetNotAllowed as exc:
                    stats["policy_skips"] += 1
                    record_step("skip", url, url, "", {"outcome": "blocked_by_policy", "reason": exc.reason})
                    continue
                seen_urls.add(url)
                try:
                    status, ms = visit(url)
                except PwError as exc:
                    find("navigation_error", "high", url, {"error": str(exc).splitlines()[0][:200]})
                    record_step("navigate", url, url, "", {"outcome": "error"})
                    continue
                stats["actions"] += 1
                if status >= 400:
                    find("broken_navigation" if status < 500 else "http_error", "high", url, {"status": status})
                    record_step("navigate", url, url, "", {"outcome": f"http_{status}", "status": status})
                    continue
                info = page.evaluate(GATHER_JS)
                h = _hash(url, info)
                if h in seen_states:
                    stats["skipped_duplicates"] += 1
                    record_step("navigate", url, url, h, {"outcome": "duplicate_state"})
                    continue
                seen_states.add(h)
                stats["pages"] += 1
                stats["states"] += 1
                cb.route(urlsplit(url).path or "/")
                record_step(
                    "navigate",
                    url,
                    url,
                    h,
                    {
                        "outcome": "ok",
                        "ms": ms,
                        "status": status,
                        "links": len(info["links"]),
                        "buttons": len(info["buttons"]),
                        "inputs": len(info["inputs"]),
                    },
                )
                report_runtime(url)
                if ms > 2500:
                    find("slow_page", "medium", url, {"load_ms": ms})
                if info["textLen"] < 20:
                    find("empty_page", "high", url, {"text_length": info["textLen"]}, page)
                for inp in info["inputs"]:
                    if not inp["labeled"]:
                        find(
                            "unlabeled_input",
                            "medium",
                            url,
                            {"input": inp["name"] or inp["id"] or inp["type"]},
                            page,
                            inp["id"] or inp["name"],
                        )
                if info["imgNoAlt"]:
                    find("missing_alt", "low", url, {"images": info["imgNoAlt"]})

                for link in info["links"]:
                    target = urldefrag(urljoin(url, link["href"]))[0]
                    if target.startswith(("mailto:", "tel:", "javascript:")):
                        continue
                    if not target.startswith(origin):
                        stats["policy_skips"] += 1
                        record_step("skip", target, url, h, {"outcome": "external_link_skipped"})
                        continue
                    if target not in seen_urls:
                        stats["discovered"] += 1
                        heapq.heappush(heap, _Item(prio(target, item.depth + 1), target, item.depth + 1))

                # ---- interactions -------------------------------------------------------------
                if info["forms"] and info["inputs"]:
                    if not is_synthetic:
                        stats["policy_skips"] += 1
                        record_step("skip", "form", url, h, {"outcome": "form_skipped_non_synthetic"})
                    elif budget_ok():
                        _submit_forms(
                            page, url, info, visit, record_step, find, report_runtime, stats, origin, heap, seen_urls, item, prio
                        )
                for b in info["buttons"][:6]:
                    if not budget_ok():
                        break
                    text = b["text"]
                    if not text or b["submit"]:
                        continue
                    if DESTRUCTIVE.search(text) or (not is_synthetic and not SAFE_CLICK.search(text)):
                        stats["policy_skips"] += 1
                        record_step("skip", text, url, h, {"outcome": "skipped_by_safety_policy"})
                        continue
                    try:
                        visit(url)
                        before = page.url
                        page.get_by_role("button", name=text, exact=True).first.click()
                        page.wait_for_timeout(400)
                        stats["actions"] += 1
                        after = page.evaluate(GATHER_JS)
                        nh = _hash(page.url, after)
                        new_state = nh not in seen_states
                        if new_state:
                            seen_states.add(nh)
                            stats["states"] += 1
                        record_step(
                            "click",
                            text,
                            url,
                            nh,
                            {
                                "outcome": "new_state" if new_state else "known_state",
                                "navigated": page.url != before,
                                "status_text": after["status"],
                            },
                        )
                        report_runtime(url)
                        if page.url != before and page.url not in seen_urls and page.url.startswith(origin):
                            heapq.heappush(heap, _Item(prio(page.url, item.depth + 1), page.url, item.depth + 1))
                    except PwError as exc:
                        record_step("click", text, url, h, {"outcome": "error", "error": str(exc).splitlines()[0][:150]})
        finally:
            try:
                browser.close()
            except Exception:
                pass
    stats["duration_s"] = round(time.monotonic() - t0, 1)
    stats["stopped_by"] = (
        "cancelled"
        if cancel.is_set()
        else "page_limit"
        if stats["pages"] >= limits.max_pages
        else "action_limit"
        if stats["actions"] >= limits.max_actions
        else "time_limit"
        if time.monotonic() - t0 >= limits.max_seconds
        else "frontier_exhausted"
    )
    stats["coverage"] = round(stats["pages"] / max(1, stats["discovered"]), 2)
    return stats


def _submit_forms(
    page: Any,
    url: str,
    info: dict[str, Any],
    visit: Callable[[str], Any],
    record_step: Callable[..., None],
    find: Callable[..., None],
    report_runtime: Callable[[str], None],
    stats: dict[str, Any],
    origin: str,
    heap: list[_Item],
    seen_urls: set[str],
    item: _Item,
    prio: Callable[..., float],
) -> None:
    from playwright.sync_api import Error as PwError

    for form_idx in range(min(info["forms"], 2)):
        fields = [i for i in info["inputs"] if i["form"] == form_idx and i["tag"] != "select"]
        if not fields:
            continue
        try:
            visit(url)
            for inp in fields:
                sel = f"#{inp['id']}" if inp["id"] else f"[name='{inp['name']}']"
                page.locator(sel).first.fill(synthetic_value(inp, stats["actions"]))
            page.locator("form").nth(form_idx).locator("[type=submit], button").first.click()
            page.wait_for_timeout(600)
            stats["actions"] += 1
            after = page.evaluate(GATHER_JS)
            record_step(
                "submit_form",
                f"form#{form_idx}",
                url,
                "",
                {"outcome": "submitted", "status_text": after["status"], "fields": [f["name"] or f["id"] for f in fields]},
            )
            report_runtime(url)
            for text in after["status"]:
                if re.search(r"(?i)(error|could not|unavailable|failed)", text) and "invalid" not in text.lower():
                    find("form_error", "medium", url, {"message": text[:160]}, page, text[:40])
            if page.url != url and page.url.startswith(origin) and page.url not in seen_urls:
                heapq.heappush(heap, _Item(prio(page.url, item.depth + 1), page.url, item.depth + 1))
        except PwError as exc:
            record_step("submit_form", f"form#{form_idx}", url, "", {"outcome": "error", "error": str(exc).splitlines()[0][:150]})
