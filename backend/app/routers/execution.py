"""Executions, results, evidence, investigations and human review."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_utils import Page, get_or_404, paginate, to_dict
from app.core.config import get_settings
from app.db import get_db
from app.execution.orchestrator import get_manager
from app.investigation.engine import investigate_result
from app.models import Evidence, Execution, HumanReview, Investigation, TestCase, TestResult
from app.security.auth import Principal, require
from app.services.audit import audit
from app.services.executions import create_execution

router = APIRouter()
ENG = Depends(require("engineer"))
VIEW = Depends(require("viewer"))
ALLOWED_FILE_TYPES = {".png": "image/png", ".zip": "application/zip", ".jpg": "image/jpeg"}


class ExecutionIn(BaseModel):
    project_id: int
    application_id: int
    test_ids: list[int] = Field(default_factory=list, max_length=500)
    suite_id: int | None = None
    assessment_id: int | None = None
    version_id: int | None = None
    trigger: str = Field(default="manual", pattern="^(manual|risk_plan)$")


class ReviewIn(BaseModel):
    decision: str = Field(pattern="^(confirm_defect|test_issue|infrastructure|dismiss)$")
    comment: str = Field(default="", max_length=2000)


@router.post("/executions", status_code=202)
def start_execution(body: ExecutionIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    ex = create_execution(
        db,
        body.project_id,
        body.application_id,
        body.test_ids,
        body.suite_id,
        body.assessment_id,
        body.version_id,
        "risk_plan" if body.assessment_id else body.trigger,
    )
    audit(db, who.actor, "execution.start", f"execution:{ex.id}", tests=len(ex.results), trigger=ex.trigger)
    db.commit()  # rows must be visible to the worker thread before it starts
    get_manager().submit(ex.id)
    return {"id": ex.id, "status": ex.status, "tests": len(ex.results)}


@router.get("/projects/{pid}/executions")
def list_executions(
    pid: int,
    status: str | None = None,
    db: Session = Depends(get_db, scope="function"),
    pg: Page = Depends(),
    _: Principal = VIEW,
) -> dict[str, Any]:
    q = select(Execution).where(Execution.project_id == pid).order_by(Execution.id.desc())
    if status:
        q = q.where(Execution.status == status)
    return paginate(db, q, pg, lambda e: to_dict(e, {"event_log"}))


def _result_row(db: Session, r: TestResult, names: dict[int, TestCase]) -> dict[str, Any]:
    d = to_dict(r)
    t = names.get(r.test_id)
    d["test_name"] = t.name if t else "?"
    d["test_type"] = t.type if t else "?"
    return d


@router.get("/executions/{eid}")
def get_execution(eid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    ex = get_or_404(db, Execution, eid)
    tests = {t.id: t for t in db.scalars(select(TestCase).where(TestCase.id.in_([r.test_id for r in ex.results])))}
    shots = {
        e.result_id: e.id for e in db.scalars(select(Evidence).where(Evidence.execution_id == eid, Evidence.kind == "screenshot"))
    }
    results = []
    for r in sorted(ex.results, key=lambda r: r.id):
        row = _result_row(db, r, tests)
        row["screenshot_evidence_id"] = shots.get(r.id)
        results.append(row)
    return {**to_dict(ex), "results": results}


@router.post("/executions/{eid}/cancel")
def cancel_execution(eid: int, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    ex = get_or_404(db, Execution, eid)
    if ex.status not in ("queued", "running"):
        raise HTTPException(409, f"execution is already {ex.status}")
    ex.cancel_requested = True
    db.commit()
    audit(db, who.actor, "execution.cancel", f"execution:{eid}")
    get_manager().cancel(eid)
    return {"id": eid, "cancel_requested": True}


@router.get("/results/{rid}")
def get_result(rid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    r = get_or_404(db, TestResult, rid)
    t = get_or_404(db, TestCase, r.test_id)
    evs = db.scalars(select(Evidence).where(Evidence.result_id == rid).order_by(Evidence.seq_ms, Evidence.id)).all()
    inv = db.scalar(select(Investigation).where(Investigation.result_id == rid))
    reviews = db.scalars(
        select(HumanReview).where(HumanReview.subject_type == "result", HumanReview.subject_id == rid).order_by(HumanReview.id)
    ).all()
    return {
        **_result_row(db, r, {t.id: t}),
        "test": to_dict(t),
        "evidence": [to_dict(e) for e in evs],
        "investigation": to_dict(inv) if inv else None,
        "reviews": [to_dict(x) for x in reviews],
    }


@router.post("/results/{rid}/investigate")
def reinvestigate(rid: int, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    r = get_or_404(db, TestResult, rid)
    if r.status not in ("failed", "error", "timeout"):
        raise HTTPException(409, "only failed results can be investigated")
    inv = investigate_result(db, rid)
    audit(db, who.actor, "investigation.run", f"result:{rid}")
    return to_dict(inv)


@router.post("/results/{rid}/review", status_code=201)
def review_result(
    rid: int, body: ReviewIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    get_or_404(db, TestResult, rid)
    rv = HumanReview(subject_type="result", subject_id=rid, decision=body.decision, comment=body.comment, reviewer=who.actor)
    db.add(rv)
    db.flush()
    audit(db, who.actor, "review.result", f"result:{rid}", decision=body.decision)
    return to_dict(rv)


@router.get("/evidence/{eid}/file")
def evidence_file(eid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> FileResponse:
    ev = get_or_404(db, Evidence, eid)
    return _serve(ev.path)


@router.get("/artifacts")
def artifact(path: str, _: Principal = VIEW) -> FileResponse:
    return _serve(path)


def _serve(rel: str | None) -> FileResponse:
    if not rel:
        raise HTTPException(404, "evidence has no file")
    root = get_settings().artifacts_dir.resolve()
    target = (root / rel).resolve()
    if root != target and root not in target.parents:  # path traversal guard
        raise HTTPException(400, "invalid path")
    ctype = ALLOWED_FILE_TYPES.get(target.suffix.lower())
    if ctype is None or not target.is_file():
        raise HTTPException(404, "file not available (expired or unsupported type)")
    return FileResponse(
        target,
        media_type=ctype or mimetypes.guess_type(str(Path(target)))[0],
        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'"},
    )
