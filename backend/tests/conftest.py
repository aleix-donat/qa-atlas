from __future__ import annotations

import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

ADMIN = {"authorization": "Bearer admin-token-aaaa"}
ADMIN2 = {"authorization": "Bearer admin-token-bbbb"}
ENG = {"authorization": "Bearer engineer-token-1"}
VIEW = {"authorization": "Bearer viewer-token-1"}
DEMO_DIR = Path(__file__).resolve().parents[2] / "demo_app"


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    from app.ai.service import set_ai_for_tests
    from app.core.config import reset_settings_cache
    from app.db import dispose_engine
    from app.execution.orchestrator import reset_manager

    monkeypatch.setenv("QA_ATLAS_DATABASE_URL", f"sqlite:///{tmp_path / 'test.db'}")
    monkeypatch.setenv("QA_ATLAS_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv(
        "QA_ATLAS_TOKENS", "admin:admin-token-aaaa,admin:admin-token-bbbb,engineer:engineer-token-1,viewer:viewer-token-1"
    )
    monkeypatch.setenv("QA_ATLAS_AUTO_CREATE_SCHEMA", "1")
    monkeypatch.setenv("QA_ATLAS_AI_PROVIDER", "none")
    monkeypatch.setenv("QA_ATLAS_ANTHROPIC_API_KEY", "")
    monkeypatch.setenv("QA_ATLAS_MAX_RETRIES", "0")
    reset_settings_cache()
    dispose_engine()
    set_ai_for_tests(None)
    yield tmp_path
    reset_manager()
    set_ai_for_tests(None)
    dispose_engine()
    reset_settings_cache()


@pytest.fixture
def client(env: Path) -> Iterator[TestClient]:
    from app.main import create_app

    with TestClient(create_app()) as c:
        yield c


def _free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


@pytest.fixture(scope="session")
def demo_app() -> Iterator[str]:
    """Start the ShopLite demo app once per session (port 8100, the bootstrap-allowlisted port)."""
    url = "http://127.0.0.1:8100"
    proc = None
    if _free(8100):
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "main:app", "--port", "8100", "--log-level", "warning"],
            cwd=str(DEMO_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    for _ in range(50):
        try:
            if httpx.get(url + "/api/health", timeout=1).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.2)
    else:
        raise RuntimeError("demo app did not start")
    httpx.post(url + "/__control/reset")
    yield url
    if proc:
        proc.terminate()
        proc.wait(timeout=10)


@pytest.fixture
def seeded(client: TestClient, demo_app: str) -> dict:
    httpx.post(demo_app + "/__control/reset")
    r = client.post("/api/v1/demo/seed", headers=ADMIN)
    assert r.status_code == 201, r.text
    pid = r.json()["project_id"]
    apps = client.get(f"/api/v1/projects/{pid}/applications", headers=VIEW).json()
    tests = client.get(f"/api/v1/projects/{pid}/tests?page_size=100", headers=VIEW).json()["items"]
    return {"pid": pid, "aid": apps[0]["id"], "tests": {t["name"]: t for t in tests}}


def wait_execution(client: TestClient, eid: int, timeout: float = 120) -> dict:
    t0 = time.time()
    while time.time() - t0 < timeout:
        ex = client.get(f"/api/v1/executions/{eid}", headers=VIEW).json()
        if ex["status"] not in ("queued", "running"):
            return ex
        time.sleep(0.4)
    raise TimeoutError("execution did not finish")
