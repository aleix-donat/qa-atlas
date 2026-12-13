"""Accessibility scanning: axe-core (bundled, offline) plus a keyboard-navigation probe."""

from __future__ import annotations

from pathlib import Path
from typing import Any

IMPACT_ORDER = {"critical": 4, "serious": 3, "moderate": 2, "minor": 1, None: 0}

KEYBOARD_JS = """() => { const a = document.activeElement; if (!a || a === document.body) return null;
  const cs = getComputedStyle(a);
  const outline = cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0;
  const shadow = cs.boxShadow && cs.boxShadow !== 'none';
  return {idx: Array.from(document.querySelectorAll('*')).indexOf(a), tag: a.tagName.toLowerCase(), id: a.id, text: (a.innerText || a.value || a.getAttribute('aria-label') || '').trim().slice(0, 40), visibleFocus: outline || !!shadow}; }"""
FOCUSABLE_JS = """() => [...document.querySelectorAll('a[href], button, input:not([type=hidden]), select, textarea, [tabindex]:not([tabindex="-1"])')]
  .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && !e.disabled; }).length"""


def scan(url: str, policy: Any, shot_path: Path, headless: bool, no_sandbox: bool) -> dict[str, Any]:
    from axe_playwright_python.sync_playwright import Axe
    from playwright.sync_api import sync_playwright

    policy.check(url)
    shot_path.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=headless, args=["--disable-dev-shm-usage"] + (["--no-sandbox"] if no_sandbox else []))
        try:
            ctx = b.new_context(service_workers="block")
            ctx.route(
                "**/*",
                lambda r: r.continue_() if policy.is_allowed(r.request.url) or r.request.url.startswith("data:") else r.abort(),
            )
            page = ctx.new_page()
            page.set_default_timeout(8000)
            page.goto(url, wait_until="networkidle")
            raw = Axe().run(page).response
            page.screenshot(path=str(shot_path))
            violations = [
                {
                    "id": v["id"],
                    "impact": v.get("impact"),
                    "help": v["help"],
                    "description": v["description"],
                    "help_url": v.get("helpUrl"),
                    "wcag": [t for t in v.get("tags", []) if t.startswith("wcag")][:4],
                    "nodes": [
                        {"html": n["html"][:200], "target": n["target"], "summary": n.get("failureSummary", "")[:240]}
                        for n in v["nodes"][:5]
                    ],
                    "node_count": len(v["nodes"]),
                }
                for v in raw.get("violations", [])
            ]
            violations.sort(key=lambda v: IMPACT_ORDER.get(v["impact"], 0), reverse=True)
            keyboard = _keyboard_probe(page)
        finally:
            b.close()
    counts = {k: sum(1 for v in violations if v["impact"] == k) for k in ("critical", "serious", "moderate", "minor")}
    return {"violations": violations, "counts": counts, "keyboard": keyboard}


def _keyboard_probe(page: Any) -> dict[str, Any]:
    total = page.evaluate(FOCUSABLE_JS)
    stops: list[dict[str, Any]] = []
    no_focus_style: list[str] = []
    stuck = False
    last = None
    for _ in range(min(40, total + 3)):
        page.keyboard.press("Tab")
        cur = page.evaluate(KEYBOARD_JS)
        if cur is None:
            continue
        sig = cur["idx"]
        if sig == last:
            stuck = True
            break
        last = sig
        if sig in {s["idx"] for s in stops}:
            break  # focus cycle completed
        stops.append(cur)
        if not cur["visibleFocus"]:
            no_focus_style.append(f"{cur['tag']} '{cur['text'] or cur['id']}'")
    return {
        "focusable_elements": total,
        "tab_stops": len(stops),
        "reached_all": len(stops) >= total,
        "possible_keyboard_trap": stuck,
        "without_visible_focus": no_focus_style[:10],
        "note": "Heuristic probe: 'visible focus' checks outline/box-shadow only; custom focus styles may be missed.",
    }
