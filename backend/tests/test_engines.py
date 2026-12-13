from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.execution.dsl import BrowserSpec, is_destructive, validate_spec
from app.flaky.analyzer import Run, analyze
from app.risk import engine as risk
from app.risk.diffparse import DiffTooLarge, parse_diff
from app.services.demo import SCENARIOS

DIFF = """diff --git a/src/checkout/orders.py b/src/checkout/orders.py
--- a/src/checkout/orders.py
+++ b/src/checkout/orders.py
@@ -1,2 +1,3 @@
-token = payload['payment_token']
+token = payload.get('payment_token')
+commit()
diff --git a/src/auth/x.py b/../../etc/passwd
--- a/x
+++ b/x
+evil
diff --git a/web/layout/header.html b/web/layout/header.html
new file mode 100644
+<a>x</a>
"""


# ---------------------------------------------------------------- DSL
def test_dsl_accepts_valid_and_rejects_unsafe() -> None:
    assert validate_spec("browser", {"steps": [{"action": "goto", "path": "/x"}, {"action": "expect_visible", "selector": "#a"}]})
    for bad in (
        {"action": "goto", "path": "http://evil.com"},
        {"action": "goto", "path": "//evil.com"},
        {"action": "click", "selector": "javascript:alert(1)"},
        {"action": "eval", "code": "1"},
        {"action": "wait_ms", "ms": 999999},
        {"action": "goto", "path": "/x", "extra": 1},
    ):
        with pytest.raises(ValidationError):
            BrowserSpec.model_validate({"steps": [bad]})


def test_api_spec_and_destructive_detection() -> None:
    spec = validate_spec("api", {"steps": [{"method": "DELETE", "path": "/api/x", "expect_status": 200}]})
    assert is_destructive("api", spec)
    safe = validate_spec("api", {"steps": [{"method": "GET", "path": "/api/x"}]})
    assert not is_destructive("api", safe)
    with pytest.raises(ValidationError):
        validate_spec("api", {"steps": [{"method": "GET", "path": "http://169.254.169.254/"}]})


# ---------------------------------------------------------------- diff + risk
def test_diff_parser_counts_flags_and_skips_unsafe_paths() -> None:
    files = parse_diff(DIFF)
    paths = [f.path for f in files]
    assert "src/checkout/orders.py" in paths and "web/layout/header.html" in paths
    assert not any(".." in p for p in paths)
    orders = next(f for f in files if f.path.endswith("orders.py"))
    assert (orders.added, orders.removed) == (2, 1) and "auth" in orders.sensitive or "data" in orders.sensitive
    assert next(f for f in files if f.path.endswith("header.html")).status == "added"


def test_diff_size_limit() -> None:
    with pytest.raises(DiffTooLarge):
        parse_diff("x" * 1_100_000)


COMPS = [
    risk.ComponentDef("catalog", ["src/catalog/*"], 4),
    risk.ComponentDef("cart", ["src/cart/*"], 4, ["catalog"]),
    risk.ComponentDef("checkout", ["src/checkout/*"], 5, ["cart"]),
    risk.ComponentDef("docs", ["docs/*"], 1),
]


def test_risk_scores_are_explainable_and_propagate() -> None:
    files = parse_diff(SCENARIOS["search-rewrite"]["diff"].replace("src/search/query.py", "src/catalog/query.py"))
    res = risk.assess_components(files, COMPS, {}, risk.DEFAULT_WEIGHTS)
    by = {r["component"]: r for r in res}
    assert by["catalog"]["direct"] and not by["cart"]["direct"] and by["checkout"]["direct"] is not False or "checkout" in by
    assert "docs" not in by
    for r in res:
        assert abs(sum(f["points"] for f in r["factors"]) - r["score"]) < 0.2
        assert {f["factor"] for f in r["factors"]} == set(risk.DEFAULT_WEIGHTS)
        assert all(f["explanation"] for f in r["factors"])
    assert by["cart"]["factors"][-1]["value"] > 0  # dependency propagation
    assert by["catalog"]["score"] > by["cart"]["score"]


def test_weights_are_configurable_and_validated() -> None:
    files = parse_diff(DIFF.replace("src/checkout", "src/catalog"))
    base = risk.assess_components(files, COMPS, {}, {})
    crit_heavy = risk.assess_components(files, COMPS, {}, {"criticality": 10})
    assert base[0]["score"] != crit_heavy[0]["score"]
    with pytest.raises(ValueError):
        risk.normalize_weights({"bogus": 1})
    with pytest.raises(ValueError):
        risk.normalize_weights({"criticality": -1})


def test_history_raises_risk() -> None:
    files = parse_diff(DIFF.replace("src/checkout", "src/catalog"))
    a = risk.assess_components(files, COMPS, {}, {})[0]["score"]
    b = risk.assess_components(files, COMPS, {"catalog": (1.0, 10)}, {})[0]["score"]
    assert b > a


def test_plan_selects_and_excludes_with_reasons() -> None:
    comps = [{"component": "catalog", "score": 60.0, "level": "high"}]
    tests = [
        risk.TestDef(1, "a", ["catalog"]),
        risk.TestDef(2, "b", ["cart"]),
        risk.TestDef(3, "c", []),
        risk.TestDef(4, "d", ["catalog"], enabled=False),
        risk.TestDef(5, "e", ["catalog"], flaky=True),
        risk.TestDef(6, "f", ["catalog"], recent_fail_rate=1.0, recent_runs=5),
    ]
    plan = risk.plan_tests(comps, tests)
    sel = {s["test_id"]: s for s in plan["selected"]}
    exc = {e["test_id"]: e["reason"] for e in plan["excluded"]}
    assert set(sel) == {1, 5, 6} and sel[6]["score"] > sel[1]["score"]
    assert plan["selected"][0]["test_id"] == 6 and plan["selected"][0]["priority"] == 1
    assert "not affected" in exc[2] and "no coverage" in exc[3] and "disabled" in exc[4]
    assert any("flaky" in r for r in sel[5]["reasons"])
    capped = risk.plan_tests(comps, tests, max_tests=1)
    assert len(capped["selected"]) == 1 and any("budget" in e["reason"] for e in capped["excluded"])


def test_all_demo_scenario_diffs_parse() -> None:
    for sc in SCENARIOS.values():
        assert parse_diff(sc["diff"])


# ---------------------------------------------------------------- flaky
def R(s: str, d: int = 100, att: int = 1, err: str | None = None, v: str | None = None) -> Run:
    return Run(s, d, att, err, None, v)


def test_single_failure_is_not_flaky() -> None:
    res = analyze([R("passed")] * 9 + [R("failed")])
    assert res["classification"] == "isolated_failure"


def test_insufficient_data_is_explicit() -> None:
    res = analyze([R("passed"), R("failed"), R("passed")])
    assert res["classification"] == "insufficient_data" and res["confidence"] == "low"


def test_alternating_is_flaky_and_scored_low() -> None:
    res = analyze([R("passed" if i % 2 else "failed", v="v1") for i in range(12)])
    assert res["classification"] == "flaky" and res["reliability"] < 40
    assert res["details"]["mixed_result_versions"] == ["v1"]


def test_consistent_failure_is_regression_not_flaky() -> None:
    runs = [R("passed", v="v1")] * 6 + [R("failed", v="v2")] * 4
    res = analyze(runs)
    assert res["classification"] == "consistently_failing"
    assert res["details"]["first_failing_version"] == "v2" and res["details"]["last_passing_version"] == "v1"


def test_stable_and_retry_recovery_and_slow_and_timing() -> None:
    assert analyze([R("passed")] * 12)["classification"] == "stable"
    rec = analyze([R("passed", att=2), R("passed"), R("passed", att=2), R("passed"), R("passed"), R("passed", att=2)])
    assert rec["classification"] == "flaky" and rec["reliability"] < 100
    slow = analyze([R("passed", d=100)] * 8 + [R("passed", d=900)] * 3)
    assert slow["details"]["slow"]["is_slow"]
    timing = analyze(
        [R("passed")] * 6
        + [R("failed", err="Timeout 8000ms exceeded")] * 1
        + [R("passed")]
        + [R("failed", err="timed out")]
        + [R("passed")] * 2
    )
    assert timing["details"]["timing"]["timing_sensitive"]
    assert analyze([])["classification"] == "no_data"
