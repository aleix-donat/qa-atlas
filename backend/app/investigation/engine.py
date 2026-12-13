"""Evidence-based failure investigation.

Deterministic rules correlate collected evidence into findings with three tiers:
  confirmed   - directly observed in captured evidence
  probable    - a rule infers a cause from several confirmed observations
  hypothesis  - plausible but unverified (includes everything the AI proposes)
The AI layer may only add hypotheses that cite real evidence ids; it can never upgrade a tier.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.base import AIError
from app.ai.schemas import InvestigationAI
from app.ai.service import detect_injection, get_ai
from app.flaky.analyzer import analyze, history_for
from app.models import Evidence, Execution, Investigation, TestCase, TestResult

log = logging.getLogger("qa_atlas.investigation")
CLASSES = ("application_defect", "test_instability", "infrastructure", "environment", "unknown")
ERROR_TEXT = ("could not", "unavailable", "something went wrong", "exception", "failed to", "error:", "(500)", "(503)", "(502)")


@dataclass
class Finding:
    tier: str
    statement: str
    evidence_ids: list[int] = field(default_factory=list)
    cls: str = "unknown"
    weight: float = 0.0
    source: str = "rules"

    def as_dict(self) -> dict[str, Any]:
        return {
            "tier": self.tier,
            "statement": self.statement,
            "evidence_ids": self.evidence_ids,
            "classification_hint": self.cls,
            "source": self.source,
        }


def _by_kind(evs: list[Evidence], kind: str) -> list[Evidence]:
    return [e for e in evs if e.kind == kind]


def build_findings(res: TestResult, evs: list[Evidence], prior: list[Any], same_exec_failures: list[TestResult]) -> list[Finding]:
    out: list[Finding] = []
    network = [(e, ev) for e in _by_kind(evs, "network") for ev in e.data.get("events", [])]
    console = [(e, m) for e in _by_kind(evs, "console") for m in e.data.get("messages", [])]
    dom = next((e for e in evs if e.kind == "dom"), None)
    http = [e for e in evs if e.kind == "http"]
    logs = [(e, entry) for e in _by_kind(evs, "log") for entry in e.data.get("entries", [])]
    cat = res.failure_category or ""

    # --- direct observations ------------------------------------------------------------------
    http_errors = [(e, ev) for e, ev in network if ev.get("status", 0) >= 400 and ev.get("resource") != "image"]
    failed_reqs = [(e, ev) for e, ev in network if ev.get("status") == 0 and ev.get("failure")]
    for e, ev in http_errors[:4]:
        sev_cls = "application_defect"
        out.append(
            Finding(
                "confirmed",
                f"Request {ev['method']} {ev['url']} returned HTTP {ev['status']}"
                + (f" with body: {ev['body_snippet'][:120]}" if ev.get("body_snippet") else ""),
                [e.id],
                sev_cls,
                2.0 if ev["status"] >= 500 else 1.2,
            )
        )
    for e, ev in failed_reqs[:3]:
        out.append(
            Finding(
                "confirmed",
                f"Request {ev['method']} {ev['url']} failed at network level ({ev['failure']})",
                [e.id],
                "infrastructure",
                1.2,
            )
        )
    for e, m in [(e, m) for e, m in console if m.get("type") in ("error", "pageerror")][:3]:
        out.append(Finding("confirmed", f"Browser console {m['type']}: {m['text'][:160]}", [e.id], "application_defect", 0.8))
    blocked = [(e, b) for e in _by_kind(evs, "network") for b in e.data.get("blocked", [])]
    if blocked:
        out.append(
            Finding(
                "confirmed",
                f"{len(blocked)} request(s) were blocked by the target allowlist, e.g. {blocked[0][1][:120]}",
                [blocked[0][0].id],
                "environment",
                1.5,
            )
        )
    for e in http:
        d = e.data
        if d.get("status", 200) >= 500:
            out.append(
                Finding(
                    "confirmed",
                    f"{d['method']} {d['path']} returned HTTP {d['status']} (body: {d.get('body_snippet', '')[:100]})",
                    [e.id],
                    "application_defect",
                    2.0,
                )
            )
    err_logs = [(e, x) for e, x in logs if str(x.get("level", "")).upper() in ("ERROR", "CRITICAL", "WARN", "WARNING")]
    for e, x in err_logs[:3]:
        out.append(
            Finding(
                "confirmed",
                f"Application log {x.get('level')}: {x.get('msg')}" + (f" [{x.get('trace')}]" if x.get("trace") else ""),
                [e.id],
                "application_defect",
                2.0,
            )
        )
    if dom:
        text = (dom.data.get("text") or "").lower()
        hit = next((t for t in ERROR_TEXT if t in text), None)
        if hit and cat in ("element_missing", "assertion_failed", "timeout"):
            snippet = next((ln for ln in (dom.data.get("text") or "").splitlines() if hit in ln.lower()), "")[:140]
            out.append(
                Finding("confirmed", f"The page itself shows an error message: '{snippet}'", [dom.id], "application_defect", 1.5)
            )
        if dom.data.get("ready") not in (None, "complete"):
            out.append(
                Finding(
                    "confirmed",
                    f"Document was not fully loaded when the test failed (readyState={dom.data.get('ready')})",
                    [dom.id],
                    "test_instability",
                    1.5,
                )
            )

    # --- rule-based inference -----------------------------------------------------------------
    strong_app_signal = any(f.cls == "application_defect" and f.tier == "confirmed" and f.weight >= 1.2 for f in out)
    if cat == "navigation_error":
        out.append(
            Finding(
                "probable",
                f"Navigation failed: {res.actual}. The route is missing or the server errored; this is "
                "an application problem unless the route was intentionally removed.",
                [e.id for e, _ in http_errors[:1]],
                "application_defect",
                2.0,
            )
        )
    elif cat == "element_missing":
        if strong_app_signal:
            out.append(
                Finding(
                    "probable",
                    "Expected element is missing and the page/backend reported errors; the element is "
                    "probably absent because upstream data or rendering failed, not because the selector is wrong.",
                    [f.evidence_ids[0] for f in out if f.evidence_ids][:3],
                    "application_defect",
                    2.0,
                )
            )
        else:
            passed_before = any(r.status == "passed" for r in prior)
            if passed_before:
                out.append(
                    Finding(
                        "probable",
                        "The same test passed in earlier executions and no errors were captured now: the "
                        "element probably disappeared or changed in the latest version (UI regression).",
                        [dom.id] if dom else [],
                        "application_defect",
                        1.6,
                    )
                )
                out.append(
                    Finding(
                        "hypothesis",
                        "Selector may have become outdated after a markup change (cannot distinguish from "
                        "removal without a DOM diff against the last passing run).",
                        [],
                        "test_instability",
                        1.0,
                    )
                )
            else:
                out.append(
                    Finding(
                        "hypothesis",
                        "Test has no passing history; the selector may never have matched.",
                        [],
                        "test_instability",
                        1.6,
                    )
                )
    elif cat in ("timeout", "slow_response"):
        slow_calls = [d for d in http if d.data.get("ms", 0) > 1000]
        if slow_calls:
            ms = slow_calls[0].data["ms"]
            hist_med = _median([r.duration_ms for r in prior if r.status == "passed"])
            extra = f" (previous passing runs: median {hist_med} ms)" if hist_med else ""
            out.append(
                Finding(
                    "confirmed",
                    f"{slow_calls[0].data['path']} took {ms} ms{extra}",
                    [slow_calls[0].id],
                    "application_defect",
                    1.8,
                )
            )
        else:
            out.append(
                Finding(
                    "hypothesis",
                    "Timeout without a slow backend call recorded: browser/environment load or a "
                    "timing-sensitive wait are plausible.",
                    [],
                    "test_instability",
                    1.2,
                )
            )
    elif cat in ("http_status", "invalid_body", "assertion_failed") and http:
        out.append(
            Finding(
                "probable",
                f"API contract violation: expected {res.expected}; observed {(res.actual or '')[:140]}",
                [http[-1].id],
                "application_defect",
                1.6,
            )
        )
    elif cat == "infrastructure":
        out.append(Finding("probable", f"Infrastructure/runner problem: {res.error_message}", [], "infrastructure", 2.5))
    elif cat == "policy_blocked":
        out.append(Finding("confirmed", f"Blocked by safety policy: {res.error_message}", [], "environment", 3.0))

    # --- history -----------------------------------------------------------------------------
    hist = analyze(prior + [_as_run(res)]) if prior else None
    if hist and hist["classification"] == "flaky":
        out.append(
            Finding(
                "probable",
                f"Test has a flaky history ({hist['details']['flips']} alternations in {hist['runs']} runs).",
                [],
                "test_instability",
                2.0,
            )
        )
    elif hist and hist["details"].get("mixed_result_versions"):
        out.append(
            Finding("probable", "Same app version produced both passing and failing results.", [], "test_instability", 1.5)
        )
    if prior and all(r.status in ("failed", "error", "timeout") for r in prior[-3:]) and len(prior) >= 3:
        out.append(
            Finding(
                "probable",
                "Test has failed in each of its last runs: persistent problem, not a one-off.",
                [],
                "application_defect",
                0.8,
            )
        )
    if res.attempts and res.attempts > 1:
        out.append(
            Finding(
                "confirmed",
                f"Failure persisted through {res.attempts} attempts, reducing the likelihood of a transient glitch.",
                [],
                "application_defect",
                0.8,
            )
        )
    if len(same_exec_failures) >= 1:
        names = ", ".join(f"#{r.test_id}" for r in same_exec_failures[:4])
        out.append(
            Finding(
                "hypothesis",
                f"{len(same_exec_failures)} other test(s) ({names}) failed in the same execution; a shared "
                "root cause is plausible.",
                [],
                "application_defect",
                0.6,
            )
        )

    inj = detect_injection([dom.data if dom else {}, [m for _, m in console], [x for _, x in logs]])
    if inj:
        out.append(
            Finding(
                "confirmed",
                f"Application content contains text that resembles instructions to an AI system "
                f"('{inj[0][:80]}'). It was treated as data and ignored.",
                [dom.id] if dom else [],
                "unknown",
                0.0,
            )
        )
    return out


def _median(xs: list[int]) -> int:
    xs = sorted(x for x in xs if x)
    return xs[len(xs) // 2] if xs else 0


def _as_run(res: TestResult) -> Any:
    from app.flaky.analyzer import Run

    return Run(res.status, res.duration_ms, res.attempts or 1, res.error_message, res.failure_category, res.version_label)


def classify(findings: list[Finding]) -> tuple[str, float, str]:
    scores = dict.fromkeys(CLASSES, 0.0)
    for f in findings:
        if f.cls in scores and f.cls != "unknown":
            scores[f.cls] += f.weight * (1.0 if f.tier == "confirmed" else 0.8 if f.tier == "probable" else 0.4)
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (top, s1), (_, s2) = ranked[0], ranked[1]
    if s1 <= 0:
        return "unknown", 0.2, "No decisive evidence was captured."
    conf = s1 / (s1 + s2 + 1.0)
    has_confirmed = any(f.tier == "confirmed" and f.cls == top for f in findings)
    cap = 0.9 if has_confirmed else 0.6
    note = (
        "Confidence is capped because no directly observed evidence supports the leading explanation."
        if not has_confirmed
        else "Confidence reflects relative weight of confirmed/probable findings; it is not a probability."
    )
    return top, round(min(conf, cap), 2), note


NEXT_STEPS = {
    "application_defect": [
        "Open the trace and replay the failing step.",
        "Reproduce manually against the same app version.",
        "Check recent changes touching the affected component (see Change Impact).",
    ],
    "test_instability": [
        "Replace fixed waits with explicit state conditions.",
        "Re-run in isolation to check order dependence.",
        "Review selector robustness (prefer roles / test ids).",
    ],
    "infrastructure": ["Check runner resources and browser installation.", "Re-run once the environment is healthy."],
    "environment": ["Review the target allowlist and network policy for blocked hosts."],
    "unknown": ["Collect more executions; capture a fresh trace."],
}


def investigate_result(db: Session, result_id: int) -> Investigation:
    res = db.get(TestResult, result_id)
    assert res is not None
    test = db.get(TestCase, res.test_id)
    assert test is not None
    evs = list(db.scalars(select(Evidence).where(Evidence.result_id == result_id).order_by(Evidence.seq_ms, Evidence.id)))
    prior = history_for(db, res.test_id, 30, before_result_id=result_id)
    others = list(
        db.scalars(
            select(TestResult).where(
                TestResult.execution_id == res.execution_id,
                TestResult.id != result_id,
                TestResult.status.in_(("failed", "error", "timeout")),
            )
        )
    )
    findings = build_findings(res, evs, prior, others)
    cls, conf, note = classify(findings)
    top_confirmed = next((f for f in findings if f.tier == "confirmed" and f.cls == cls), None)
    summary = (
        f"Test '{test.name}' {res.status} at {res.stage or 'unknown stage'}. Expected: {res.expected or 'n/a'}. "
        f"Actual: {res.actual or 'n/a'}. Leading explanation: {cls.replace('_', ' ')} (confidence {conf:.2f}). "
        + (f"Strongest observation: {top_confirmed.statement}" if top_confirmed else "No confirmed observation supports it.")
    )
    ai_info: dict[str, Any] = {"used": False}
    ai = get_ai()
    valid_ids = {e.id for e in evs}
    if ai.available:
        try:
            payload = {
                "test": test.name,
                "stage": res.stage,
                "expected": res.expected,
                "actual": res.actual,
                "category": res.failure_category,
                "evidence": [{"id": e.id, "kind": e.kind, "title": e.title, "data": _compact(e)} for e in evs],
                "deterministic_findings": [f.as_dict() for f in findings],
            }
            out = ai.structured(
                db,
                "investigation",
                InvestigationAI,
                "Analyse the failure evidence. Propose up to 3 root-cause hypotheses; cite evidence ids that exist.",
                payload,
            )
            kept = 0
            for h in out.hypotheses:
                if h.evidence_ids and not set(h.evidence_ids) <= valid_ids:
                    continue  # hallucinated citation -> dropped
                findings.append(Finding("hypothesis", h.statement, h.evidence_ids, "unknown", 0.0, source="ai"))
                kept += 1
            ai_info = {
                "used": True,
                "provider": ai.label,
                "summary": out.summary,
                "hypotheses_kept": kept,
                "hypotheses_dropped": len(out.hypotheses) - kept,
                "disclaimer": "AI-generated; hypotheses are unverified.",
            }
        except AIError as exc:
            ai_info = {"used": False, "degraded": True, "reason": str(exc)[:200]}
    else:
        ai_info = {"used": False, "degraded": True, "reason": "no AI provider configured; deterministic analysis only"}

    existing = db.scalar(select(Investigation).where(Investigation.result_id == result_id))
    inv = existing or Investigation(result_id=result_id, classification=cls, confidence=conf, summary=summary)
    inv.classification, inv.confidence, inv.summary = cls, conf, summary
    inv.findings = [f.as_dict() for f in findings]
    inv.next_steps = NEXT_STEPS.get(cls, NEXT_STEPS["unknown"])
    hist = analyze(prior) if prior else None
    inv.history = {
        "prior_runs": [{"status": r.status, "version": r.version, "duration_ms": r.duration_ms} for r in prior[-15:]],
        "flaky": hist and {k: hist[k] for k in ("runs", "fail_rate", "flip_rate", "reliability", "classification")},
        "confidence_note": note,
        "related_failures": [{"result_id": r.id, "test_id": r.test_id, "category": r.failure_category} for r in others[:8]],
    }
    inv.ai = ai_info
    if existing is None:
        db.add(inv)
    db.flush()
    return inv


def _compact(e: Evidence) -> dict[str, Any]:
    d = e.data
    if e.kind == "network":
        return {
            "events": [x for x in d.get("events", []) if x.get("status", 0) >= 400 or x.get("status") == 0][:15],
            "blocked": d.get("blocked", [])[:5],
        }
    if e.kind == "console":
        return {"messages": d.get("messages", [])[:10]}
    if e.kind == "dom":
        return {k: d.get(k) for k in ("title", "h1", "text", "url", "ready")}
    return {k: v for k, v in list(d.items())[:8]}


def execution_failures(db: Session, execution_id: int) -> list[TestResult]:
    ex = db.get(Execution, execution_id)
    return [r for r in (ex.results if ex else []) if r.status in ("failed", "error", "timeout")]
