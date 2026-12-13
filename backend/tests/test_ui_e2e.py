"""Drives the real Atlas UI (built SPA served by the API) through the headline demo workflow."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "frontend" / "dist"
PORT = 8765

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not (DIST / "index.html").exists(), reason="frontend not built (npm run build)"),
]


@pytest.fixture
def atlas(tmp_path: Path, demo_app: str):
    env = {
        **os.environ,
        "QA_ATLAS_DATABASE_URL": f"sqlite:///{tmp_path / 'ui.db'}",
        "QA_ATLAS_DATA_DIR": str(tmp_path / "data"),
        "QA_ATLAS_TOKENS": "admin:ui-admin-token-1,engineer:ui-engineer-token",
        "QA_ATLAS_AUTO_CREATE_SCHEMA": "1",
        "QA_ATLAS_AI_PROVIDER": "mock",
        "QA_ATLAS_STATIC_DIR": str(DIST),
        "QA_ATLAS_MAX_RETRIES": "0",
    }
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(PORT), "--log-level", "warning"],
        cwd=str(ROOT / "backend"),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    for _ in range(60):
        try:
            if httpx.get(f"http://127.0.0.1:{PORT}/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.3)
    yield f"http://127.0.0.1:{PORT}"
    proc.terminate()
    proc.wait(timeout=15)


def test_headline_demo_workflow_through_the_ui(atlas: str) -> None:
    httpx.post("http://127.0.0.1:8100/__control/reset")
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.set_default_timeout(20000)
            page.goto(atlas)
            page.get_by_label("API token").fill("ui-admin-token-1")
            page.get_by_role("button", name="Sign in").click()
            expect(page.get_by_text("No projects yet")).to_be_visible()

            page.get_by_role("link", name="Settings", exact=True).click()
            page.get_by_role("tab", name="Demo lab").click()
            page.get_by_role("button", name="Load demo project").click()
            expect(page.get_by_text("Demo project ready.")).to_be_visible()

            page.get_by_role("link", name="Overview", exact=True).click()
            expect(page.get_by_text("seeded demo data").first).to_be_visible()

            page.get_by_role("link", name="Change Impact").click()
            page.get_by_role("button", name="Simulate on demo app").click()
            page.get_by_role("button", name="Simulate", exact=True).first.click()
            expect(page.get_by_role("heading", name="Risk by component")).to_be_visible()
            expect(page.get_by_text("checkout", exact=True).first).to_be_visible()
            page.get_by_role("button", name=re.compile(r"^checkout, ")).first.click()
            expect(page.get_by_text("declared criticality").first).to_be_visible()

            page.get_by_role("button", name="Run prioritised plan").click()
            page.wait_for_url("**/execution/*")
            expect(page.get_by_role("progressbar")).to_be_visible()
            expect(page.locator(".badge.bad").first).to_be_visible(timeout=120000)  # failed execution
            page.wait_for_function("() => !document.querySelector('.badge.run')", timeout=120000)

            page.get_by_role("link", name="Investigate").first.click()
            expect(page.get_by_role("heading", name="Likely cause")).to_be_visible()
            expect(page.get_by_text("Confirmed observations").first).to_be_visible()
            expect(page.get_by_text("AI summary (mock")).to_be_visible()
            page.get_by_role("button", name="Confirm application defect").click()
            expect(page.get_by_text("Decision recorded").first).to_be_visible()

            for link in (
                "Flaky Tests",
                "Test Suites",
                "Exploratory Testing",
                "Accessibility",
                "Visual Regression",
                "Test Generation",
                "Audit Log",
                "Applications",
            ):
                page.get_by_role("link", name=link).click()
                expect(page.locator("h1")).to_be_visible()
            assert page.locator("text=Something went wrong").count() == 0
        finally:
            browser.close()
