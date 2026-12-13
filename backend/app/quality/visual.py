"""Visual regression: tolerant pixel comparison plus DOM-geometry (layout) comparison."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image, ImageChops

DEFAULT_THRESHOLDS = {"pixel_tolerance": 24, "minor_ratio": 0.005, "significant_ratio": 0.05, "layout_tolerance_px": 8}

LAYOUT_JS = """() => {
  const out = []; const seen = new Set();
  for (const e of document.querySelectorAll('header, nav, main, h1, h2, button, input, a, img, form, label')) {
    const r = e.getBoundingClientRect(); if (r.width === 0 || r.height === 0) continue;
    const key = e.tagName.toLowerCase() + '|' + (e.id || (e.innerText || e.getAttribute('name') || '').trim().slice(0, 24));
    if (seen.has(key)) continue; seen.add(key);
    out.push({key, x: Math.round(r.x), y: Math.round(r.y + window.scrollY), w: Math.round(r.width), h: Math.round(r.height),
              color: getComputedStyle(e).backgroundColor});
    if (out.length >= 40) break;
  }
  return out; }"""


def capture(
    url: str, out_png: Path, viewport: tuple[int, int], headless: bool, no_sandbox: bool, policy: Any
) -> list[dict[str, Any]]:
    from playwright.sync_api import sync_playwright

    policy.check(url)
    out_png.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=headless, args=["--disable-dev-shm-usage"] + (["--no-sandbox"] if no_sandbox else []))
        try:
            ctx = b.new_context(viewport={"width": viewport[0], "height": viewport[1]}, service_workers="block")
            ctx.route(
                "**/*",
                lambda r: r.continue_() if policy.is_allowed(r.request.url) or r.request.url.startswith("data:") else r.abort(),
            )
            page = ctx.new_page()
            page.set_default_timeout(8000)
            page.goto(url, wait_until="networkidle")
            page.add_style_tag(content="*{animation:none!important;transition:none!important;caret-color:transparent!important}")
            page.screenshot(path=str(out_png), full_page=True)
            return list(page.evaluate(LAYOUT_JS))
        finally:
            b.close()


def compare(
    baseline: Path,
    current: Path,
    diff_out: Path,
    base_layout: list[dict[str, Any]],
    cur_layout: list[dict[str, Any]],
    thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    t = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    a, b = Image.open(baseline).convert("RGB"), Image.open(current).convert("RGB")
    size_changed = a.size != b.size
    w, h = min(a.width, b.width), min(a.height, b.height)
    a_c, b_c = a.crop((0, 0, w, h)), b.crop((0, 0, w, h))
    diff = ImageChops.difference(a_c, b_c).convert("L").point(lambda v: 255 if v > t["pixel_tolerance"] else 0)
    changed = diff.histogram()[255]
    ratio = changed / max(1, w * h)
    bbox = diff.getbbox()
    overlay = b_c.copy()
    overlay.paste((255, 40, 60), mask=diff)
    diff_out.parent.mkdir(parents=True, exist_ok=True)
    overlay.save(diff_out)

    base_map = {e["key"]: e for e in base_layout}
    shifted: list[dict[str, Any]] = []
    for e in cur_layout:
        o = base_map.get(e["key"])
        if o is None:
            continue
        d = {k: e[k] - o[k] for k in ("x", "y", "w", "h")}
        if max(abs(v) for v in d.values()) > t["layout_tolerance_px"]:
            shifted.append({"element": e["key"], "delta": d})
    color_changes = [e["key"] for e in cur_layout if e["key"] in base_map and base_map[e["key"]]["color"] != e["color"]][:8]
    missing = [k for k in base_map if k not in {e["key"] for e in cur_layout}][:8]
    added = [e["key"] for e in cur_layout if e["key"] not in base_map][:8]

    if changed == 0 and not size_changed and not shifted and not color_changes and not missing and not added:
        verdict = "identical"
    elif shifted or size_changed or missing:
        verdict = "layout_shift"
    elif ratio >= t["significant_ratio"]:
        verdict = "significant"
    elif ratio <= t["minor_ratio"] and not color_changes:
        verdict = "minor"
    else:
        verdict = "significant" if color_changes or ratio > t["minor_ratio"] * 4 else "minor"
    notes = [
        f"Per-channel tolerance {t['pixel_tolerance']}/255 absorbs anti-aliasing; differences below it are ignored.",
        "Dynamic content (timestamps, ads, animations) can produce differences that are not defects.",
    ]
    if size_changed:
        notes.append(f"Page size changed from {a.size} to {b.size}; only the overlapping area was compared pixel-wise.")
    return {
        "changed_pixel_ratio": round(ratio, 5),
        "changed_pixels": changed,
        "bbox": bbox,
        "size_changed": size_changed,
        "baseline_size": a.size,
        "current_size": b.size,
        "shifted_elements": shifted[:12],
        "color_changes": color_changes,
        "missing_elements": missing,
        "new_elements": added,
        "thresholds": t,
        "verdict": verdict,
        "uncertainty": notes,
    }
