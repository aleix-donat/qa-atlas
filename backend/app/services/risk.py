from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.base import AIError
from app.ai.schemas import ChangeInterpretationAI
from app.ai.service import get_ai
from app.flaky.analyzer import MIN_RUNS
from app.models import Component, FlakyMetric, GitChange, Project, RiskAssessment, TestCase, TestResult
from app.risk import engine as risk
from app.risk.diffparse import diff_sha256, parse_diff


def recent_results(db: Session, test_id: int, n: int = 10) -> list[str]:
    rows = db.scalars(
        select(TestResult.status)
        .where(TestResult.test_id == test_id, TestResult.status.in_(("passed", "failed", "error", "timeout")))
        .order_by(TestResult.id.desc())
        .limit(n)
    ).all()
    return list(rows)


def run_assessment(
    db: Session,
    project: Project,
    diff_text: str,
    title: str,
    version_id: int | None,
    source: str = "diff",
    max_tests: int | None = None,
) -> dict[str, Any]:
    files = parse_diff(diff_text)
    change = GitChange(
        project_id=project.id,
        version_id=version_id,
        title=title,
        source=source,
        diff_sha256=diff_sha256(diff_text),
        files=[f.as_dict() for f in files],
    )
    db.add(change)
    comps = [
        risk.ComponentDef(c.name, c.file_globs, c.criticality, c.depends_on, c.routes)
        for c in db.scalars(select(Component).where(Component.project_id == project.id))
    ]
    tests = list(db.scalars(select(TestCase).where(TestCase.project_id == project.id)))
    test_defs: list[risk.TestDef] = []
    comp_hist: dict[str, list[str]] = {}
    for t in tests:
        hist = recent_results(db, t.id)
        fails = sum(1 for s in hist if s != "passed")
        m = db.scalar(select(FlakyMetric).where(FlakyMetric.test_id == t.id))
        test_defs.append(
            risk.TestDef(
                t.id,
                t.name,
                t.components,
                t.tags,
                t.enabled,
                fails / len(hist) if hist else 0.0,
                len(hist),
                bool(m and m.classification == "flaky"),
                t.type,
            )
        )
        for c in t.components:
            comp_hist.setdefault(c, []).extend(hist)
    rates = {c: (sum(1 for s in h if s != "passed") / len(h), len(h)) for c, h in comp_hist.items() if h}
    cfg = project.config or {}
    weights = risk.normalize_weights(cfg.get("risk_weights"))
    results = risk.assess_components(files, comps, rates, weights)
    plan = risk.plan_tests(results, test_defs, float(cfg.get("risk_threshold", risk.DEFAULT_THRESHOLD)), max_tests)
    ai_info: dict[str, Any] = {"used": False, "degraded": True, "reason": "no AI provider configured"}
    ai = get_ai()
    if ai.available:
        try:
            out = ai.structured(
                db,
                "change_interpretation",
                ChangeInterpretationAI,
                "Interpret this change for QA: which behaviours might break? Use only the supplied file metadata.",
                {"title": title, "files": [f.as_dict() for f in files][:40]},
            )
            ai_info = {
                "used": True,
                "provider": ai.label,
                "summary": out.summary,
                "concerns": [c.model_dump() for c in out.behavioural_concerns],
                "disclaimer": "AI interpretation; the numeric scores are deterministic and unaffected by it.",
            }
            change.ai_interpretation = ai_info
        except AIError as exc:
            ai_info = {"used": False, "degraded": True, "reason": str(exc)[:160]}
    assessment = RiskAssessment(project_id=project.id, change_id=0, weights=weights, components=results, plan=plan, ai=ai_info)
    db.flush()
    assessment.change_id = change.id
    db.add(assessment)
    db.flush()
    return {
        "change": {"id": change.id, "title": title, "files": change.files, "version_id": version_id},
        "assessment_id": assessment.id,
        "weights": weights,
        "components": results,
        "plan": plan,
        "ai": ai_info,
        "min_runs_for_flaky": MIN_RUNS,
    }
