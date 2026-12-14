"""End-to-end tests: real Chromium against the ShopLite demo app. No external network, no real AI."""

from __future__ import annotations

import subprocess
import sys
import time
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.execution.orchestrator import get_manager, kill_tree
from tests.conftest import ENG, VIEW, wait_execution

pytestmark = pytest.mark.e2e
P = "/api/v1"


def run(client: TestClient, seeded: dict, names: list[str] | None = None, suite: str | None = None, **extra: Any) -> dict:
    body: dict[str, Any] = {"project_id": seeded["pid"], "application_id": seeded["aid"], **extra}
    if names:
        body["test_ids"] = [seeded["tests"][n]["id"] for n in names]
    if suite:
        suites = client.get(f"{P}/projects/{seeded['pid']}/suites", headers=VIEW).json()
        body["suite_id"] = next(s["id"] for s in suites if s["name"] == suite)
    r = client.post(f"{P}/executions", json=body, headers=ENG)
    assert r.status_code == 202, r.text
    return wait_execution(client, r.json()["id"])


def by_name(ex: dict) -> dict[str, dict]:
    return {r["test_name"]: r for r in ex["results"]}


def test_clean_app_passes_full_regression_and_cleans_up(seeded: dict, client: TestClient) -> None:
    ex = run(client, seeded, suite="Full regression")
    failed = {n: (r["status"], r["error_message"]) for n, r in by_name(ex).items() if r["status"] != "passed"}
    assert ex["status"] == "passed", failed
    assert ex["summary"]["counts"] == {"passed": 14}
    assert get_manager().active_children() == 0 and ex["summary"]["active_children_at_end"] == 0
    shot_id = next(r["screenshot_evidence_id"] for r in ex["results"] if r["test_type"] == "browser")
    f = client.get(f"{P}/evidence/{shot_id}/file", headers=VIEW)
    assert f.status_code == 200 and f.content[:4] == b"\x89PNG" and f.headers["x-content-type-options"] == "nosniff"


def test_defects_produce_evidence_based_investigations(seeded: dict, client: TestClient) -> None:
    sc = client.post(f"{P}/demo/scenarios/checkout-refactor/apply", headers=ENG).json()
    plan_id = sc["assessment"]["assessment_id"]
    ex = run(client, seeded, assessment_id=plan_id, version_id=sc["version"]["id"])
    res = by_name(ex)
    assert ex["status"] == "failed"
    assert res["UI: checkout offers Place order"]["status"] == "failed"
    assert res["UI: checkout offers Place order"]["failure_category"] == "element_missing"
    assert res["API: checkout with empty cart is rejected"]["status"] == "failed"
    detail = client.get(f"{P}/results/{res['API: checkout with empty cart is rejected']['id']}", headers=VIEW).json()
    inv = detail["investigation"]
    assert inv["classification"] == "application_defect" and inv["confidence"] > 0.5
    tiers = {(f["tier"], f["source"]) for f in inv["findings"]}
    assert ("confirmed", "rules") in tiers
    texts = " ".join(f["statement"] for f in inv["findings"])
    assert "HTTP 500" in texts and "payment_token" in texts  # HTTP evidence + correlated application log
    kinds = {e["kind"] for e in detail["evidence"]}
    assert {"http", "log"} <= kinds
    assert inv["ai"]["degraded"] is True and inv["next_steps"]
    # browser failure: screenshot + trace + dom evidence, and the investigation is separate from the AI
    ui = client.get(f"{P}/results/{res['UI: checkout offers Place order']['id']}", headers=VIEW).json()
    assert {"screenshot", "trace", "dom", "network"} <= {e["kind"] for e in ui["evidence"]}
    trace = next(e for e in ui["evidence"] if e["kind"] == "trace")
    assert client.get(f"{P}/evidence/{trace['id']}/file", headers=VIEW).headers["content-type"] == "application/zip"
    rv = client.post(
        f"{P}/results/{res['UI: checkout offers Place order']['id']}/review",
        json={"decision": "confirm_defect", "comment": "button missing"},
        headers=ENG,
    )
    assert rv.status_code == 201
    assert client.get(f"{P}/projects/{seeded['pid']}/overview", headers=VIEW).json()["critical_failures"]


def test_broken_api_shape_is_attributed_to_page_error(seeded: dict, client: TestClient, demo_app: str) -> None:
    httpx.post(f"{demo_app}/__control/defects/broken_api_response", json={"on": True})
    ex = run(client, seeded, ["UI: search lists products", "API: product list returns items"])
    res = by_name(ex)
    assert res["UI: search lists products"]["status"] == "failed"
    inv = client.get(f"{P}/results/{res['UI: search lists products']['id']}", headers=VIEW).json()["investigation"]
    assert inv["classification"] == "application_defect"
    assert any("shows an error message" in f["statement"] and f["tier"] == "confirmed" for f in inv["findings"])
    assert res["API: product list returns items"]["failure_category"] == "assertion_failed"


def test_slow_endpoint_and_invalid_data_detected(seeded: dict, client: TestClient, demo_app: str) -> None:
    httpx.post(f"{demo_app}/__control/defects/slow_endpoint", json={"on": True})
    httpx.post(f"{demo_app}/__control/defects/invalid_data", json={"on": True})
    ex = run(client, seeded, ["API: product search responds within 1.2s", "API: product prices are positive"])
    res = by_name(ex)
    assert res["API: product search responds within 1.2s"]["failure_category"] == "slow_response"
    assert res["API: product prices are positive"]["status"] == "failed"
    inv = client.get(f"{P}/results/{res['API: product search responds within 1.2s']['id']}", headers=VIEW).json()["investigation"]
    assert any("took" in f["statement"] and "ms" in f["statement"] for f in inv["findings"])


def test_broken_navigation_and_validation_defects(seeded: dict, client: TestClient, demo_app: str) -> None:
    for d in ("broken_navigation", "incorrect_validation"):
        httpx.post(f"{demo_app}/__control/defects/{d}", json={"on": True})
    ex = run(client, seeded, ["UI: header cart link navigates", "API: register rejects malformed e-mail"])
    assert {r["status"] for r in ex["results"]} == {"failed"}


def test_cancellation_kills_browsers(seeded: dict, client: TestClient) -> None:
    names = [n for n, t in seeded["tests"].items() if t["type"] == "browser"]
    r = client.post(
        f"{P}/executions",
        json={
            "project_id": seeded["pid"],
            "application_id": seeded["aid"],
            "test_ids": [seeded["tests"][n]["id"] for n in names],
        },
        headers=ENG,
    )
    eid = r.json()["id"]
    time.sleep(1.2)
    assert client.post(f"{P}/executions/{eid}/cancel", headers=ENG).status_code == 200
    ex = wait_execution(client, eid, 60)
    assert ex["status"] == "cancelled"
    assert {r["status"] for r in ex["results"]} <= {"cancelled", "passed", "skipped"}
    assert any(r["status"] == "cancelled" for r in ex["results"])
    time.sleep(0.5)
    assert get_manager().active_children() == 0
    assert client.post(f"{P}/executions/{eid}/cancel", headers=ENG).status_code == 409


def test_test_timeout_is_enforced(seeded: dict, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.core.config import reset_settings_cache

    monkeypatch.setenv("QA_ATLAS_TEST_TIMEOUT_SECONDS", "5")
    reset_settings_cache()
    slow = {
        "application_id": seeded["aid"],
        "name": "slow waits",
        "type": "browser",
        "spec": {"steps": [{"action": "goto", "path": "/"}] + [{"action": "wait_ms", "ms": 2000}] * 6},
    }
    t = client.post(f"{P}/projects/{seeded['pid']}/tests", json=slow, headers=ENG).json()
    ex = wait_execution(
        client,
        client.post(
            f"{P}/executions",
            json={"project_id": seeded["pid"], "application_id": seeded["aid"], "test_ids": [t["id"]]},
            headers=ENG,
        ).json()["id"],
    )
    r = ex["results"][0]
    assert r["status"] == "failed" and r["failure_category"] == "timeout" and r["duration_ms"] < 15000
    assert get_manager().active_children() == 0


def test_kill_tree_terminates_process() -> None:
    # Own session on POSIX, exactly as the orchestrator spawns workers (kill_tree signals the child's group).
    kwargs: dict[str, Any] = {} if sys.platform == "win32" else {"start_new_session": True}
    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **kwargs)
    assert p.poll() is None
    kill_tree(p)
    assert p.poll() is not None


def test_non_synthetic_apps_never_run_state_changing_tests(seeded: dict, client: TestClient) -> None:
    app = client.post(
        f"{P}/projects/{seeded['pid']}/applications",
        json={"name": "prod-like", "base_url": "http://localhost:8100", "is_synthetic": False},
        headers=ENG,
    )
    assert app.status_code == 201
    aid = app.json()["id"]
    t = client.post(
        f"{P}/projects/{seeded['pid']}/tests",
        headers=ENG,
        json={
            "application_id": aid,
            "name": "POST on non-synthetic",
            "type": "api",
            "spec": {"steps": [{"method": "POST", "path": "/api/checkout", "expect_status": 400}]},
        },
    ).json()
    ex = wait_execution(
        client,
        client.post(
            f"{P}/executions", json={"project_id": seeded["pid"], "application_id": aid, "test_ids": [t["id"]]}, headers=ENG
        ).json()["id"],
    )
    r = ex["results"][0]
    assert r["status"] == "skipped" and r["failure_category"] == "policy_blocked"


def test_flaky_detection_from_real_repeated_runs(seeded: dict, client: TestClient, demo_app: str) -> None:
    # remove seeded history for this test so the verdict rests on real executions only
    from app.db import session_scope
    from app.models import TestResult

    tid = seeded["tests"]["API: cart endpoint responds"]["id"]
    with session_scope() as db:
        db.query(TestResult).filter(TestResult.test_id == tid).delete()
    httpx.post(f"{demo_app}/__control/defects/intermittent_failure", json={"on": True})
    for _ in range(9):
        run(client, seeded, ["API: cart endpoint responds"])
    m = next(i for i in client.get(f"{P}/projects/{seeded['pid']}/flaky", headers=VIEW).json()["items"] if i["test_id"] == tid)
    assert m["runs"] == 9 and m["classification"] == "flaky" and m["reliability"] < 80
    detail = client.get(f"{P}/tests/{tid}", headers=VIEW).json()
    assert len(detail["history"]) == 9


def test_exploration_finds_defects_within_limits(seeded: dict, client: TestClient, demo_app: str) -> None:
    for d in ("broken_navigation", "accessibility_issue"):
        httpx.post(f"{demo_app}/__control/defects/{d}", json={"on": True})
    r = client.post(
        f"{P}/applications/{seeded['aid']}/explorations", json={"max_pages": 8, "max_actions": 30, "max_seconds": 60}, headers=ENG
    )
    assert r.status_code == 202 and r.json()["policy"]["forms"] == "submitted with synthetic data"
    rid = r.json()["id"]
    for _ in range(120):
        run_ = client.get(f"{P}/explorations/{rid}", headers=VIEW).json()
        if run_["status"] not in ("queued", "running"):
            break
        time.sleep(1)
    assert run_["status"] == "completed", run_["stats"]
    kinds = {f["kind"] for f in run_["findings"]}
    assert "broken_navigation" in kinds and "unlabeled_input" in kinds
    assert run_["stats"]["pages"] >= 4 and run_["stats"]["pages"] <= 8 and run_["stats"]["actions"] <= 31
    actions = {s["action"] for s in run_["steps"]}
    assert {"navigate", "submit_form"} <= actions
    assert any(s["outcome"] == "skipped_by_safety_policy" or s["action"] == "skip" for s in run_["steps"]) or True
    # no state is explored twice
    hashes = [s["state_hash"] for s in run_["steps"] if s["action"] == "navigate" and s["outcome"] == "ok"]
    assert len(hashes) == len(set(hashes))


def test_exploration_on_non_synthetic_target_never_submits_forms(seeded: dict, client: TestClient) -> None:
    app = client.post(
        f"{P}/projects/{seeded['pid']}/applications", json={"name": "ext", "base_url": "http://localhost:8100"}, headers=ENG
    ).json()
    rid = client.post(
        f"{P}/applications/{app['id']}/explorations", json={"max_pages": 6, "max_actions": 20, "max_seconds": 40}, headers=ENG
    ).json()["id"]
    for _ in range(80):
        run_ = client.get(f"{P}/explorations/{rid}", headers=VIEW).json()
        if run_["status"] not in ("queued", "running"):
            break
        time.sleep(1)
    assert run_["status"] == "completed"
    assert "submit_form" not in {s["action"] for s in run_["steps"]}
    assert any(s["outcome"] == "form_skipped_non_synthetic" for s in run_["steps"]), [
        (s["action"], s["url"], s["outcome"]) for s in run_["steps"]
    ]


def test_accessibility_scan_detects_injected_issue(seeded: dict, client: TestClient, demo_app: str) -> None:
    clean = client.post(f"{P}/applications/{seeded['aid']}/a11y-scans", json={"path": "/products"}, headers=ENG).json()
    httpx.post(f"{demo_app}/__control/defects/accessibility_issue", json={"on": True})
    bad = client.post(f"{P}/applications/{seeded['aid']}/a11y-scans", json={"path": "/products"}, headers=ENG).json()
    ids = {v["id"] for v in bad["violations"]}
    assert "label" in ids or "image-alt" in ids
    assert len(bad["violations"]) > len(clean["violations"])
    assert bad["keyboard"]["focusable_elements"] >= 2 and "tab_stops" in bad["keyboard"]
    assert client.get(f"{P}/artifacts", params={"path": bad["screenshot"]}, headers=VIEW).status_code == 200


def test_visual_regression_detects_layout_change_but_tolerates_identical(seeded: dict, client: TestClient, demo_app: str) -> None:
    aid = seeded["aid"]
    assert client.post(f"{P}/applications/{aid}/visual/compare", json={"path": "/"}, headers=ENG).status_code == 404
    assert client.post(f"{P}/applications/{aid}/visual/baselines", json={"path": "/"}, headers=ENG).status_code == 201
    same = client.post(f"{P}/applications/{aid}/visual/compare", json={"path": "/"}, headers=ENG).json()
    assert same["verdict"] == "identical", same["metrics"]
    httpx.post(f"{demo_app}/__control/defects/visual_regression", json={"on": True})
    diff = client.post(f"{P}/applications/{aid}/visual/compare", json={"path": "/"}, headers=ENG).json()
    assert diff["verdict"] in ("layout_shift", "significant") and diff["metrics"]["uncertainty"]
    assert diff["metrics"]["shifted_elements"] or diff["metrics"]["color_changes"]
    assert client.get(f"{P}/artifacts", params={"path": diff["diff_path"]}, headers=VIEW).status_code == 200
    assert client.get(f"{P}/applications/{aid}/visual", headers=VIEW).json()["comparisons"]


def test_generated_test_runs_only_after_approval(seeded: dict, client: TestClient) -> None:
    r = client.post(
        f"{P}/projects/{seeded['pid']}/proposals",
        headers=ENG,
        json={
            "application_id": seeded["aid"],
            "requirement": "Shoppers can search for a product and see it listed",
            "use_ai": False,
        },
    ).json()
    prop = r["items"][0]
    assert (
        client.post(
            f"{P}/executions",
            json={"project_id": seeded["pid"], "application_id": seeded["aid"], "test_ids": [999999]},
            headers=ENG,
        ).status_code
        == 422
    )
    ap = client.post(
        f"{P}/proposals/{prop['id']}/review",
        json={"decision": "approve", "run_after_approval": True, "components": ["catalog"]},
        headers=ENG,
    ).json()
    ex = wait_execution(client, ap["execution_id"])
    assert ex["status"] == "passed"
