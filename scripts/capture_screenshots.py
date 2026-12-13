"""Capture README screenshots from a live run of the demo workflow (requires built frontend + demo app on :8100)."""
from __future__ import annotations

import re

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
PORT = 8766
TOKEN = "screenshot-admin-token"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    env = {**os.environ, "QA_ATLAS_DATABASE_URL": f"sqlite:///{tmp / 's.db'}", "QA_ATLAS_DATA_DIR": str(tmp / "data"), "QA_ATLAS_TOKENS": f"admin:{TOKEN}",
           "QA_ATLAS_AUTO_CREATE_SCHEMA": "1", "QA_ATLAS_AI_PROVIDER": "mock", "QA_ATLAS_STATIC_DIR": str(ROOT / "frontend" / "dist"), "QA_ATLAS_MAX_RETRIES": "0"}
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT), "--log-level", "warning"], cwd=str(ROOT / "backend"), env=env)
    base = f"http://127.0.0.1:{PORT}"
    for _ in range(60):
        try:
            httpx.get(base + "/health", timeout=1)
            break
        except httpx.HTTPError:
            time.sleep(0.3)
    try:
        httpx.post("http://127.0.0.1:8100/__control/reset")
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            page = b.new_page(viewport={"width": 1440, "height": 900})
            page.set_default_timeout(30000)
            page.goto(base)
            page.get_by_label("API token").fill(TOKEN)
            page.get_by_role("button", name="Sign in").click()
            nav = lambda n: page.get_by_role("link", name=n, exact=True).click()  # noqa: E731
            nav("Settings")
            page.get_by_role("tab", name="Demo lab").click()
            page.get_by_role("button", name="Load demo project").click()
            expect(page.get_by_text("Demo project ready.")).to_be_visible()
            nav("Change Impact")
            page.get_by_role("button", name="Simulate on demo app").click()
            page.get_by_role("button", name="Simulate", exact=True).first.click()
            expect(page.get_by_role("heading", name="Risk by component")).to_be_visible()
            page.get_by_role("button", name=re.compile(r"^checkout, ")).first.click()
            time.sleep(0.6)
            page.screenshot(path=str(OUT / "change-impact.png"), full_page=True)
            page.get_by_role("button", name="Run prioritised plan").click()
            page.wait_for_url("**/execution/*")
            page.wait_for_function("() => !document.querySelector('.badge.run') && !!document.querySelector('.badge.bad')", timeout=180000)
            time.sleep(1.2)
            page.screenshot(path=str(OUT / "execution-center.png"), full_page=True)
            page.get_by_role("link", name="Investigate").first.click()
            expect(page.get_by_role("heading", name="Likely cause")).to_be_visible()
            time.sleep(1.8)
            page.screenshot(path=str(OUT / "failure-investigation.png"), full_page=True)
            url = page.url
            page.evaluate("document.documentElement.setAttribute('data-theme','dark')")
            time.sleep(0.6)
            page.screenshot(path=str(OUT / "failure-investigation-dark.png"), full_page=True)
            page.evaluate("document.documentElement.setAttribute('data-theme','light')")
            for name, link in (("overview", "Overview"), ("flaky", "Flaky Tests"), ("tests", "Test Suites"), ("generation", "Test Generation"), ("applications", "Applications"), ("settings", "Settings")):
                nav(link)
                time.sleep(1.2)
                page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.goto(url)
            time.sleep(2)
            page.screenshot(path=str(OUT / "failure-investigation-mobile.png"), full_page=False)
            b.close()
    finally:
        proc.terminate()
        proc.wait(timeout=15)


if __name__ == "__main__":
    main()
