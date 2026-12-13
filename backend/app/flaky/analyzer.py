"""Flaky-test intelligence: reliability scoring from execution history.

Design rules (documented in DESIGN_DECISIONS.md):
  * a single failure never makes a test "flaky";
  * fewer than MIN_RUNS terminal results => "insufficient_data";
  * passing only after an automatic retry counts as half a failure;
  * failures that stay constant across a version change are regressions, not flakiness.
"""

from __future__ import annotations

import statistics
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import FlakyMetric, TestResult, utcnow

MIN_RUNS = 5
WINDOW = 30
FAIL = {"failed", "error", "timeout"}
TERMINAL = FAIL | {"passed"}
TIMING_HINTS = ("timed out", "timeout", "not visible", "deadline", "exceeded")


@dataclass
class Run:
    status: str
    duration_ms: int = 0
    attempts: int = 1
    error: str | None = None
    category: str | None = None
    version: str | None = None


def analyze(runs: list[Run]) -> dict[str, Any]:
    """`runs` oldest -> newest, terminal statuses only."""
    n = len(runs)
    if n == 0:
        return {
            "runs": 0,
            "fail_rate": 0.0,
            "flip_rate": 0.0,
            "reliability": 100.0,
            "classification": "no_data",
            "confidence": "none",
            "details": {"explanation": "No executions yet."},
        }
    fails = [r for r in runs if r.status in FAIL]
    recoveries = [r for r in runs if r.status == "passed" and r.attempts > 1]
    flips = sum(1 for a, b in pairwise(runs) if (a.status in FAIL) != (b.status in FAIL))
    fail_rate = len(fails) / n
    flip_rate = flips / (n - 1) if n > 1 else 0.0
    eff_fail = (len(fails) + 0.5 * len(recoveries)) / n
    reliability = round(max(0.0, 100 * (1 - eff_fail) * (1 - 0.5 * flip_rate)), 1)

    # same-version evidence: strongest signal that failures are not caused by a code change
    by_version: dict[str, set[bool]] = {}
    for r in runs:
        if r.version:
            by_version.setdefault(r.version, set()).add(r.status in FAIL)
    mixed_versions = sorted(v for v, s in by_version.items() if len(s) == 2)

    last = runs[-1].status in FAIL
    trailing = 0
    for r in reversed(runs):
        if r.status in FAIL:
            trailing += 1
        else:
            break
    first_fail_version = last_pass_version = None
    if fails and last and flips <= 1:
        idx = n - trailing
        first_fail_version = runs[idx].version
        last_pass_version = runs[idx - 1].version if idx > 0 else None

    if n < MIN_RUNS:
        cls, conf = "insufficient_data", "low"
        expl = f"Only {n} terminal run(s); at least {MIN_RUNS} are needed before a flakiness verdict."
    elif not fails and not recoveries:
        cls, conf, expl = "stable", "high" if n >= 10 else "medium", "No failures in the analysed window."
    elif fail_rate == 1.0 or (last and trailing >= 3 and flips <= 1):
        cls, conf = "consistently_failing", "high" if n >= 8 else "medium"
        expl = (
            f"Failing for the last {trailing} run(s) without alternation; this pattern suggests a regression "
            f"or broken test rather than flakiness."
        )
    elif (flips >= 2 or len(recoveries) >= 2) and fail_rate < 1:
        cls = "flaky"
        conf = "high" if n >= 15 and flips >= 4 else "medium" if n >= 8 else "low"
        expl = f"{flips} pass/fail alternations and {len(recoveries)} retry recoveries across {n} runs."
    else:
        cls, conf = "isolated_failure", "medium" if n >= 8 else "low"
        expl = "Failure(s) present but no repeated alternation; not enough evidence to call this flaky."

    durs = [r.duration_ms for r in runs if r.status == "passed" and r.duration_ms > 0]
    slow: dict[str, Any] = {"is_slow": False}
    if len(durs) >= MIN_RUNS:
        med = statistics.median(durs)
        mad = statistics.median([abs(d - med) for d in durs]) * 1.4826
        thresh = max(2 * med, med + 3 * mad)
        slow_runs = [d for d in durs if d > thresh]
        recent = durs[-3:]
        slow = {
            "is_slow": bool(slow_runs) or statistics.median(recent) > thresh,
            "median_ms": int(med),
            "threshold_ms": int(thresh),
            "slow_runs": len(slow_runs),
            "p95_ms": int(sorted(durs)[int(0.95 * (len(durs) - 1))]),
        }

    timing_fails = [r for r in fails if any(h in (r.error or "").lower() for h in TIMING_HINTS)]
    timing = {
        "timing_sensitive": len(timing_fails) >= 2 and len(timing_fails) >= 0.6 * len(fails) and len(fails) < n,
        "timing_failures": len(timing_fails),
        "total_failures": len(fails),
    }
    return {
        "runs": n,
        "fail_rate": round(fail_rate, 3),
        "flip_rate": round(flip_rate, 3),
        "reliability": reliability,
        "classification": cls,
        "confidence": conf,
        "details": {
            "explanation": expl,
            "flips": flips,
            "recoveries": len(recoveries),
            "trailing_failures": trailing,
            "mixed_result_versions": mixed_versions,
            "first_failing_version": first_fail_version,
            "last_passing_version": last_pass_version,
            "slow": slow,
            "timing": timing,
            "history": [r.status for r in runs[-WINDOW:]],
            "limitations": f"Verdicts use at most the last {WINDOW} runs; pass/fail alternation can also come from "
            "changes in data or environment that Atlas did not observe.",
            "recommendation": _recommend(cls, bool(timing["timing_sensitive"]), bool(mixed_versions), slow["is_slow"]),
        },
    }


def _recommend(cls: str, timing: bool, mixed: bool, slow: bool) -> str:
    if cls == "flaky":
        base = "Investigate test stability: replace fixed waits with explicit conditions, isolate test data, check shared state."
        if timing:
            base += " Failures are dominated by timeouts - likely timing sensitivity."
        if mixed:
            base += " Results differ within the same app version, which points away from a code regression."
        return base
    if cls == "consistently_failing":
        return "Treat as a probable regression or outdated test: compare first failing version and review the investigation."
    if cls == "insufficient_data":
        return "Run the test several more times before drawing conclusions."
    if cls == "isolated_failure":
        return "Re-run to confirm; no stabilization work justified yet."
    if slow:
        return "Test is getting slower; profile the slowest step."
    return "No action needed."


def history_for(db: Session, test_id: int, limit: int = WINDOW, before_result_id: int | None = None) -> list[Run]:
    q = select(TestResult).where(TestResult.test_id == test_id, TestResult.status.in_(TERMINAL))
    if before_result_id is not None:
        q = q.where(TestResult.id < before_result_id)
    rows = db.scalars(q.order_by(TestResult.id.desc()).limit(limit)).all()
    return [
        Run(r.status, r.duration_ms, r.attempts or 1, r.error_message, r.failure_category, r.version_label)
        for r in reversed(rows)
    ]


def recompute_for_tests(db: Session, test_ids: list[int]) -> None:
    for tid in sorted(set(test_ids)):
        res = analyze(history_for(db, tid))
        row = db.scalar(select(FlakyMetric).where(FlakyMetric.test_id == tid))
        if row is None:
            row = FlakyMetric(
                test_id=tid, runs=0, fail_rate=0, flip_rate=0, reliability=100, classification="no_data", confidence="none"
            )
            db.add(row)
        row.runs, row.fail_rate, row.flip_rate = res["runs"], res["fail_rate"], res["flip_rate"]
        row.reliability, row.classification, row.confidence = res["reliability"], res["classification"], res["confidence"]
        row.details, row.computed_at = res["details"], utcnow()
    db.flush()
