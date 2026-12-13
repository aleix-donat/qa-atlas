from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Application, ApplicationVersion, Execution, RiskAssessment, TestCase, TestResult, TestSuite


def create_execution(
    db: Session,
    project_id: int,
    application_id: int,
    test_ids: list[int] | None,
    suite_id: int | None,
    assessment_id: int | None,
    version_id: int | None,
    trigger: str,
) -> Execution:
    app = db.get(Application, application_id)
    if app is None or app.project_id != project_id:
        raise HTTPException(404, "application not found in project")
    ids: list[int] = list(test_ids or [])
    if suite_id:
        suite = db.get(TestSuite, suite_id)
        if suite is None or suite.project_id != project_id:
            raise HTTPException(404, "suite not found")
        ids += suite.test_ids
    if assessment_id:
        ra = db.get(RiskAssessment, assessment_id)
        if ra is None or ra.project_id != project_id:
            raise HTTPException(404, "assessment not found")
        ids += [s["test_id"] for s in ra.plan["selected"]]
    ordered = list(dict.fromkeys(ids))
    if not ordered:
        raise HTTPException(422, "no tests selected")
    tests = {t.id: t for t in db.scalars(select(TestCase).where(TestCase.id.in_(ordered)))}
    missing = [i for i in ordered if i not in tests]
    if missing:
        raise HTTPException(422, f"unknown test ids: {missing[:5]}")
    wrong = [i for i, t in tests.items() if t.project_id != project_id or t.application_id != application_id]
    if wrong:
        raise HTTPException(422, f"tests do not belong to the selected application: {wrong[:5]}")
    ordered = [i for i in ordered if tests[i].enabled]
    if not ordered:
        raise HTTPException(422, "all selected tests are disabled")
    if version_id is not None:
        v = db.get(ApplicationVersion, version_id)
        if v is None or v.application_id != application_id:
            raise HTTPException(422, "version does not belong to application")
    ex = Execution(
        project_id=project_id,
        application_id=application_id,
        version_id=version_id,
        assessment_id=assessment_id,
        trigger=trigger,
        status="queued",
        event_log=[],
    )
    db.add(ex)
    db.flush()
    for tid in ordered:
        db.add(TestResult(execution_id=ex.id, test_id=tid, status="queued"))
    db.flush()
    return ex
