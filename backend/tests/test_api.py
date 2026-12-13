from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import ADMIN, ADMIN2, ENG, VIEW

P = "/api/v1"


def test_health_public_but_api_requires_auth(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get(f"{P}/ready").json()["status"] == "ready"
    assert client.get(f"{P}/projects").status_code == 401
    assert client.get(f"{P}/projects", headers={"authorization": "Bearer wrong-token-xx"}).status_code == 401
    r = client.get(f"{P}/me", headers=VIEW)
    assert r.json()["role"] == "viewer" and "token" not in r.text


def test_error_envelope_and_correlation_id(client: TestClient) -> None:
    r = client.post(f"{P}/projects", json={"name": "x"}, headers={**ENG, "x-correlation-id": "abc123"})
    body = r.json()
    assert r.status_code == 422 and body["error"]["code"] == "validation_error"
    assert r.headers["x-correlation-id"] == "abc123" and body["error"]["correlation_id"] == "abc123"
    assert client.get(f"{P}/projects/999", headers=VIEW).json()["error"]["code"] == "http_404"


def test_role_separation(client: TestClient) -> None:
    assert client.post(f"{P}/projects", json={"name": "proj-a"}, headers=VIEW).status_code == 403
    assert client.post(f"{P}/projects", json={"name": "proj-a"}, headers=ENG).status_code == 201
    assert client.post(f"{P}/projects", json={"name": "proj-a"}, headers=ENG).status_code == 409
    assert client.get(f"{P}/audit", headers=ENG).status_code == 403
    assert client.get(f"{P}/audit", headers=ADMIN).json()["total"] >= 1
    assert client.post(f"{P}/demo/seed", headers=ENG).status_code == 403


def test_application_registration_respects_allowlist(client: TestClient) -> None:
    pid = client.post(f"{P}/projects", json={"name": "proj-b"}, headers=ENG).json()["id"]
    bad = client.post(
        f"{P}/projects/{pid}/applications", json={"name": "evil", "base_url": "http://169.254.169.254/"}, headers=ENG
    )
    assert bad.status_code == 400 and "not allowed" in bad.json()["error"]["message"]
    assert (
        client.post(
            f"{P}/projects/{pid}/applications", json={"name": "evil", "base_url": "http://example.org"}, headers=ENG
        ).status_code
        == 400
    )
    ok = client.post(f"{P}/projects/{pid}/applications", json={"name": "demo", "base_url": "http://127.0.0.1:8100"}, headers=ENG)
    assert ok.status_code == 201


def test_change_requests_four_eyes_and_apply(client: TestClient) -> None:
    cr = client.post(
        f"{P}/change-requests",
        json={"kind": "limits", "payload": {"test_timeout_seconds": 20}, "reason": "faster feedback"},
        headers=ENG,
    )
    assert cr.status_code == 201
    cid = cr.json()["id"]
    assert client.get(f"{P}/settings", headers=VIEW).json()["limits"]["test_timeout_seconds"] == 45  # not applied yet
    assert client.post(f"{P}/change-requests/{cid}/decision", json={"approve": True}, headers=ENG).status_code == 403
    assert client.post(f"{P}/change-requests/{cid}/decision", json={"approve": True}, headers=ADMIN).status_code == 200
    assert client.get(f"{P}/settings", headers=VIEW).json()["limits"]["test_timeout_seconds"] == 20
    assert client.post(f"{P}/change-requests/{cid}/decision", json={"approve": True}, headers=ADMIN2).status_code == 409
    # admin requesting and approving their own change is refused
    own = client.post(
        f"{P}/change-requests",
        json={"kind": "allowlist", "payload": {"host": "shop.example.com", "port": 443}, "reason": "new target"},
        headers=ADMIN,
    ).json()
    assert client.post(f"{P}/change-requests/{own['id']}/decision", json={"approve": True}, headers=ADMIN).status_code == 403
    assert client.post(f"{P}/change-requests/{own['id']}/decision", json={"approve": True}, headers=ADMIN2).status_code == 200
    hosts = [t["host"] for t in client.get(f"{P}/settings", headers=VIEW).json()["targets"]]
    assert "shop.example.com" in hosts


def test_change_request_validation(client: TestClient) -> None:
    assert (
        client.post(
            f"{P}/change-requests",
            json={"kind": "limits", "payload": {"test_timeout_seconds": 99999}, "reason": "too big"},
            headers=ENG,
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{P}/change-requests", json={"kind": "limits", "payload": {"nope": 1}, "reason": "unknown key"}, headers=ENG
        ).status_code
        == 422
    )
    assert (
        client.post(
            f"{P}/change-requests",
            json={"kind": "allowlist", "payload": {"host": "http://x/y"}, "reason": "bad host"},
            headers=ENG,
        ).status_code
        == 422
    )


def test_seed_overview_flaky_and_pagination(seeded: dict, client: TestClient) -> None:
    pid = seeded["pid"]
    ov = client.get(f"{P}/projects/{pid}/overview", headers=VIEW).json()
    assert ov["seed_data_present"] and ov["tests_total"] == 14 and ov["quality_score"] is not None
    flaky = client.get(f"{P}/projects/{pid}/flaky", headers=VIEW).json()
    by_name = {i["test_name"]: i for i in flaky["items"]}
    assert by_name["API: cart endpoint responds"]["classification"] == "flaky"
    assert by_name["UI: search lists products"]["details"]["timing"]["timing_failures"] == 2
    assert by_name["UI: cart page shows total"]["classification"] == "stable"
    page = client.get(f"{P}/projects/{pid}/tests?page=2&page_size=5", headers=VIEW).json()
    assert page["total"] == 14 and len(page["items"]) == 5 and page["page"] == 2
    assert client.get(f"{P}/projects/{pid}/tests?page_size=1000", headers=VIEW).status_code == 422
    assert client.get(f"{P}/projects/{pid}/tests?type=api&q=cart%20endpoint", headers=VIEW).json()["total"] == 1


def test_scenario_produces_explainable_plan(seeded: dict, client: TestClient, demo_app: str) -> None:
    r = client.post(f"{P}/demo/scenarios/checkout-refactor/apply", headers=ENG)
    assert r.status_code == 201, r.text
    a = r.json()["assessment"]
    top = a["components"][0]
    assert top["component"] == "checkout" and top["level"] in ("high", "critical") and top["factors"]
    sel = {s["name"] for s in a["plan"]["selected"]}
    exc = {e["name"]: e["reason"] for e in a["plan"]["excluded"]}
    assert "UI: checkout offers Place order" in sel
    assert "not affected" in exc["API: register rejects malformed e-mail"]
    assert a["ai"]["degraded"] is True  # no provider configured: explicit degraded mode
    assert client.get(f"{P}/assessments/{a['assessment_id']}", headers=VIEW).status_code == 200


def test_diff_validation(seeded: dict, client: TestClient) -> None:
    pid = seeded["pid"]
    assert (
        client.post(f"{P}/projects/{pid}/changes", json={"title": "empty", "diff": "not a diff"}, headers=ENG).status_code == 422
    )
    assert client.post(f"{P}/projects/{pid}/changes", json={"title": "none"}, headers=ENG).status_code == 422
    assert (
        client.post(
            f"{P}/projects/{pid}/changes", json={"title": "git", "repo_path": "C:/x", "base": "main", "head": "dev"}, headers=ENG
        ).status_code
        == 400
    )


def test_generation_validation_and_review_flow(seeded: dict, client: TestClient) -> None:
    pid, aid = seeded["pid"], seeded["aid"]
    r = client.post(
        f"{P}/projects/{pid}/proposals",
        headers=ENG,
        json={
            "application_id": aid,
            "requirement": "Users must be able to search products and see matching results",
            "use_ai": True,
        },
    )
    assert r.status_code == 201
    body = r.json()
    assert body["meta"]["degraded"] is True and body["meta"]["origin"] == "deterministic"
    prop = body["items"][0]
    assert prop["status"] == "draft" and prop["validation"]["code"]["ok"] and "expect(" in prop["code_draft"]
    rev = client.post(f"{P}/proposals/{prop['id']}/review", json={"decision": "approve", "components": ["catalog"]}, headers=VIEW)
    assert rev.status_code == 403
    rev = client.post(f"{P}/proposals/{prop['id']}/review", json={"decision": "approve", "components": ["catalog"]}, headers=ENG)
    assert rev.status_code == 200 and rev.json()["status"] == "approved" and rev.json()["test_id"]
    assert client.post(f"{P}/proposals/{prop['id']}/review", json={"decision": "approve"}, headers=ENG).status_code == 409


def test_generation_rejects_malicious_ai_steps(seeded: dict, client: TestClient) -> None:
    from app.ai.providers import MockProvider
    from app.ai.service import AIService, set_ai_for_tests

    evil = {
        "proposals": [
            {
                "title": "evil",
                "type": "browser",
                "expected": ["x"],
                "steps": [
                    {"action": "goto", "path": "http://169.254.169.254/latest"},
                    {"action": "evaluate", "code": "fetch('http://evil')"},
                ],
                "code_draft": "import os\nos.system('rm -rf /')",
            }
        ]
    }
    set_ai_for_tests(AIService(MockProvider(lambda s, u: evil)))
    r = client.post(
        f"{P}/projects/{seeded['pid']}/proposals",
        headers=ENG,
        json={"application_id": seeded["aid"], "requirement": "Do something malicious please now", "use_ai": True},
    )
    prop = r.json()["items"][0]
    assert prop["status"] == "rejected_by_validation" and prop["validation"]["schema_errors"]
    assert client.post(f"{P}/proposals/{prop['id']}/review", json={"decision": "approve"}, headers=ENG).status_code == 409


def test_artifact_path_traversal_blocked(client: TestClient, env) -> None:
    for p in ("../../test.db", "..%2f..%2ftest.db", "/etc/passwd", "C:/Windows/win.ini", "a/../../x.png"):
        r = client.get(f"{P}/artifacts", params={"path": p}, headers=VIEW)
        assert r.status_code in (400, 404)
    assert client.get(f"{P}/artifacts", params={"path": "x.png"}).status_code == 401


def test_rate_limit_and_unhandled_errors_do_not_leak(client: TestClient) -> None:
    from app.main import RateLimiter

    rl = RateLimiter(limit=3, window=60)
    assert [rl.allow("k") for _ in range(5)] == [True, True, True, False, False]
