"""Change impact, risk, flaky analytics and the executive overview."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_utils import Page, get_or_404, paginate, to_dict
from app.core.config import get_settings
from app.db import get_db
from app.flaky.analyzer import recompute_for_tests
from app.models import (
    A11yScan,
    Application,
    ChangeRequest,
    Execution,
    FlakyMetric,
    GitChange,
    HumanReview,
    Investigation,
    Project,
    RiskAssessment,
    TestCase,
    TestResult,
)
from app.risk.diffparse import DiffTooLarge
from app.risk.gitsource import GitSourceError, git_diff
from app.security.auth import Principal, require
from app.services.audit import audit
from app.services.risk import run_assessment

router = APIRouter()
ENG = Depends(require("engineer"))
VIEW = Depends(require("viewer"))


class ChangeIn(BaseModel):
    title: str = Field(min_length=2, max_length=200)
    diff: str | None = Field(default=None, max_length=1_000_000)
    repo_path: str | None = None
    base: str | None = None
    head: str | None = None
    version_id: int | None = None
    max_tests: int | None = Field(default=None, ge=1, le=500)


@router.post("/projects/{pid}/changes", status_code=201)
def analyze_change(
    pid: int, body: ChangeIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    project = get_or_404(db, Project, pid)
    source = "diff"
    if body.diff:
        diff = body.diff
    elif body.repo_path and body.base and body.head:
        roots = [Path(p) for p in get_settings().repo_roots.split(",") if p] or []
        try:
            diff = git_diff(body.repo_path, body.base, body.head, roots)
        except GitSourceError as exc:
            raise HTTPException(400, str(exc)) from exc
        source = "git"
    else:
        raise HTTPException(422, "provide either 'diff' or repo_path+base+head")
    try:
        out = run_assessment(db, project, diff, body.title, body.version_id, source, body.max_tests)
    except DiffTooLarge as exc:
        raise HTTPException(413, str(exc)) from exc
    if not out["change"]["files"]:
        raise HTTPException(422, "no file changes found in diff")
    audit(db, who.actor, "change.analyze", f"project:{pid}", files=len(out["change"]["files"]), source=source)
    return out


@router.get("/projects/{pid}/changes")
def list_changes(
    pid: int, db: Session = Depends(get_db, scope="function"), pg: Page = Depends(), _: Principal = VIEW
) -> dict[str, Any]:
    def conv(c: GitChange) -> dict[str, Any]:
        a = db.scalar(select(RiskAssessment).where(RiskAssessment.change_id == c.id).order_by(RiskAssessment.id.desc()))
        d = to_dict(c)
        d["assessment_id"] = a.id if a else None
        d["max_risk"] = max((x["score"] for x in a.components), default=0) if a else None
        return d

    return paginate(db, select(GitChange).where(GitChange.project_id == pid).order_by(GitChange.id.desc()), pg, conv)


@router.get("/assessments/{aid}")
def get_assessment(aid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    a = get_or_404(db, RiskAssessment, aid)
    c = db.get(GitChange, a.change_id)
    return {**to_dict(a), "change": to_dict(c) if c else None}


@router.get("/projects/{pid}/flaky")
def flaky_view(pid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    rows = db.execute(
        select(FlakyMetric, TestCase)
        .join(TestCase, TestCase.id == FlakyMetric.test_id)
        .where(TestCase.project_id == pid)
        .order_by(FlakyMetric.reliability)
    ).all()
    items = [{**to_dict(m), "test_name": t.name, "test_type": t.type, "components": t.components} for m, t in rows]
    counts: dict[str, int] = {}
    for i in items:
        counts[i["classification"]] = counts.get(i["classification"], 0) + 1
    return {"items": items, "counts": counts, "min_runs": 5}


@router.post("/projects/{pid}/flaky/recompute")
def flaky_recompute(pid: int, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, int]:
    ids = list(db.scalars(select(TestCase.id).where(TestCase.project_id == pid)))
    recompute_for_tests(db, ids)
    audit(db, who.actor, "flaky.recompute", f"project:{pid}", tests=len(ids))
    return {"tests": len(ids)}


@router.get("/projects/{pid}/overview")
def overview(pid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    get_or_404(db, Project, pid)
    tests = list(db.scalars(select(TestCase).where(TestCase.project_id == pid)))
    latest: dict[int, TestResult] = {}
    for t in tests:
        r = db.scalar(
            select(TestResult)
            .where(TestResult.test_id == t.id, TestResult.status.in_(("passed", "failed", "error", "timeout")))
            .order_by(TestResult.id.desc())
        )
        if r:
            latest[t.id] = r
    pass_rate = 100 * sum(1 for r in latest.values() if r.status == "passed") / len(latest) if latest else None
    metrics = list(
        db.scalars(select(FlakyMetric).join(TestCase, TestCase.id == FlakyMetric.test_id).where(TestCase.project_id == pid))
    )
    avg_rel = sum(m.reliability for m in metrics) / len(metrics) if metrics else None
    scan = db.scalar(
        select(A11yScan)
        .join(Application, Application.id == A11yScan.application_id)
        .where(Application.project_id == pid)
        .order_by(A11yScan.id.desc())
        .limit(1)
    )
    a11y = None
    if scan:
        c = scan.counts
        a11y = max(0, 100 - (10 * c.get("critical", 0) + 6 * c.get("serious", 0) + 3 * c.get("moderate", 0) + c.get("minor", 0)))
    parts = {"pass_rate": pass_rate, "reliability": avg_rel, "accessibility": a11y}
    weights = {"pass_rate": 0.6, "reliability": 0.25, "accessibility": 0.15}
    avail = {k: v for k, v in parts.items() if v is not None}
    score = round(sum(v * weights[k] for k, v in avail.items()) / sum(weights[k] for k in avail), 1) if avail else None
    execs = list(db.scalars(select(Execution).where(Execution.project_id == pid).order_by(Execution.id.desc()).limit(20)))
    history = [
        {
            "id": e.id,
            "status": e.status,
            "trigger": e.trigger,
            "counts": e.summary.get("counts", {}),
            "total": e.summary.get("total", 0),
            "at": (e.finished_at or e.created_at).isoformat(),
        }
        for e in reversed(execs)
    ]
    last_assessment = db.scalar(select(RiskAssessment).where(RiskAssessment.project_id == pid).order_by(RiskAssessment.id.desc()))
    dist: dict[str, int] = {"critical": 0, "high": 0, "medium": 0, "low": 0}
    for comp in last_assessment.components if last_assessment else []:
        dist[comp["level"]] += 1
    crit = []
    for tid, r in latest.items():
        if r.status != "passed":
            inv = db.scalar(select(Investigation).where(Investigation.result_id == r.id))
            crit.append(
                {
                    "test_id": tid,
                    "test": next(t.name for t in tests if t.id == tid),
                    "result_id": r.id,
                    "status": r.status,
                    "category": r.failure_category,
                    "classification": inv.classification if inv else None,
                    "confidence": inv.confidence if inv else None,
                }
            )
    rel_counts: dict[str, int] = {}
    for m in metrics:
        rel_counts[m.classification] = rel_counts.get(m.classification, 0) + 1
    changes = [
        {"id": c.id, "title": c.title, "files": len(c.files), "at": c.created_at.isoformat()}
        for c in db.scalars(select(GitChange).where(GitChange.project_id == pid).order_by(GitChange.id.desc()).limit(5))
    ]
    actions: list[dict[str, str]] = []
    unreviewed = [
        c
        for c in crit
        if not db.scalar(
            select(HumanReview).where(HumanReview.subject_type == "result", HumanReview.subject_id == c["result_id"])
        )
    ]
    for cf in unreviewed[:3]:
        actions.append({"kind": "review_failure", "text": f"Review failure: {cf['test']}", "ref": f"result:{cf['result_id']}"})
    for m in metrics:
        if m.classification == "flaky":
            actions.append(
                {
                    "kind": "stabilize",
                    "text": f"Investigate flaky test #{m.test_id} (reliability {m.reliability})",
                    "ref": f"test:{m.test_id}",
                }
            )
    if last_assessment and not db.scalar(select(Execution).where(Execution.assessment_id == last_assessment.id)):
        actions.append(
            {
                "kind": "run_plan",
                "text": "Latest change-impact plan has not been executed",
                "ref": f"assessment:{last_assessment.id}",
            }
        )
    if scan is None:
        actions.append({"kind": "a11y", "text": "No accessibility scan has been run yet", "ref": ""})
    pending = db.scalars(select(ChangeRequest).where(ChangeRequest.status == "pending")).all()
    if pending:
        actions.append(
            {"kind": "approve", "text": f"{len(pending)} configuration change request(s) await admin approval", "ref": ""}
        )
    return {
        "quality_score": score,
        "score_parts": parts,
        "score_weights": weights,
        "tests_with_results": len(latest),
        "tests_total": len(tests),
        "execution_history": history,
        "risk_distribution": dist,
        "critical_failures": crit[:8],
        "reliability_counts": rel_counts,
        "recent_changes": changes,
        "recommended_actions": actions[:8],
        "seed_data_present": bool(
            db.scalar(select(Execution.id).where(Execution.project_id == pid, Execution.trigger == "seed").limit(1))
        ),
    }


@router.get("/projects/{pid}/failures")
def failures(
    pid: int, db: Session = Depends(get_db, scope="function"), pg: Page = Depends(), _: Principal = VIEW
) -> dict[str, Any]:
    q = (
        select(TestResult)
        .join(Execution, Execution.id == TestResult.execution_id)
        .where(Execution.project_id == pid, TestResult.status.in_(("failed", "error", "timeout")), Execution.trigger != "seed")
        .order_by(TestResult.id.desc())
    )

    def conv(r: TestResult) -> dict[str, Any]:
        t = db.get(TestCase, r.test_id)
        inv = db.scalar(select(Investigation).where(Investigation.result_id == r.id))
        rv = db.scalar(
            select(HumanReview)
            .where(HumanReview.subject_type == "result", HumanReview.subject_id == r.id)
            .order_by(HumanReview.id.desc())
        )
        return {
            "result_id": r.id,
            "execution_id": r.execution_id,
            "test_id": r.test_id,
            "test_name": t.name if t else "?",
            "status": r.status,
            "category": r.failure_category,
            "stage": r.stage,
            "error": r.error_message,
            "version": r.version_label,
            "classification": inv.classification if inv else None,
            "confidence": inv.confidence if inv else None,
            "review": rv.decision if rv else None,
            "at": r.finished_at.isoformat() if r.finished_at else None,
        }

    return paginate(db, q, pg, conv)
