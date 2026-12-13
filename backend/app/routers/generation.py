"""AI-assisted test generation with validation and mandatory human approval."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.service import detect_injection, get_ai
from app.api_utils import Page, get_or_404, paginate, to_dict
from app.db import get_db
from app.execution.dsl import is_destructive, validate_spec
from app.execution.orchestrator import get_manager
from app.generation.generator import generate
from app.models import Application, HumanReview, Route, TestCase, TestProposal
from app.security.auth import Principal, require
from app.services.audit import audit
from app.services.executions import create_execution

router = APIRouter()
ENG = Depends(require("engineer"))
VIEW = Depends(require("viewer"))


class GenerateIn(BaseModel):
    application_id: int
    requirement: str = Field(min_length=10, max_length=4000)
    use_ai: bool = True


class ProposalReviewIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    comment: str = Field(default="", max_length=2000)
    components: list[str] = Field(default_factory=list, max_length=10)
    run_after_approval: bool = False


@router.post("/projects/{pid}/proposals", status_code=201)
def create_proposals(
    pid: int, body: GenerateIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    app = get_or_404(db, Application, body.application_id)
    if app.project_id != pid:
        raise HTTPException(422, "application does not belong to project")
    routes = [
        r.path
        for r in db.scalars(select(Route).where(Route.application_id == app.id, Route.kind == "api", Route.method == "GET"))
    ]
    host = urlsplit(app.base_url).hostname or ""
    notes = (
        ["requirement text resembles instructions to an AI and was treated as data"] if detect_injection(body.requirement) else []
    )
    items, meta = generate(db, get_ai(), body.requirement, routes, {host}, app.is_synthetic, body.use_ai)
    rows = []
    for p in items:
        row = TestProposal(
            project_id=pid,
            application_id=app.id,
            requirement=body.requirement,
            title=p["title"][:200],
            type=p["type"],
            preconditions=p.get("preconditions", []),
            expected=p.get("expected", []),
            test_data=p.get("test_data", {}),
            spec=p["spec"],
            code_draft=p["code_draft"],
            validation=p["validation"],
            status=p["status"],
            origin=p["origin"],
        )
        db.add(row)
        rows.append(row)
    db.flush()
    audit(db, who.actor, "proposal.generate", f"application:{app.id}", count=len(rows), origin=meta["origin"])
    return {"items": [to_dict(r) for r in rows], "meta": {**meta, "notes": notes}}


@router.get("/projects/{pid}/proposals")
def list_proposals(
    pid: int,
    status: str | None = None,
    db: Session = Depends(get_db, scope="function"),
    pg: Page = Depends(),
    _: Principal = VIEW,
) -> dict[str, Any]:
    q = select(TestProposal).where(TestProposal.project_id == pid).order_by(TestProposal.id.desc())
    if status:
        q = q.where(TestProposal.status == status)
    return paginate(db, q, pg)


@router.post("/proposals/{prid}/review")
def review_proposal(
    prid: int, body: ProposalReviewIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    p = get_or_404(db, TestProposal, prid)
    if p.status not in ("draft",):
        raise HTTPException(409, f"proposal is {p.status}; only validated drafts can be reviewed")
    db.add(
        HumanReview(subject_type="proposal", subject_id=prid, decision=body.decision, comment=body.comment, reviewer=who.actor)
    )
    if body.decision == "reject":
        p.status = "rejected"
        audit(db, who.actor, "proposal.reject", f"proposal:{prid}")
        return to_dict(p)
    app = get_or_404(db, Application, p.application_id)
    spec = validate_spec(p.type, p.spec)  # re-validate at approval time; never trust stored state
    if is_destructive(p.type, spec) and not app.is_synthetic:
        raise HTTPException(422, "proposal contains state-changing steps and the target is not synthetic")
    name = (
        p.title
        if not db.scalar(select(TestCase).where(TestCase.project_id == p.project_id, TestCase.name == p.title))
        else f"{p.title} (#{p.id})"
    )
    t = TestCase(
        project_id=p.project_id,
        application_id=p.application_id,
        name=name,
        type=p.type,
        spec=p.spec,
        components=body.components,
        tags=["generated"],
        origin="generated",
    )
    db.add(t)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "test name collision") from exc
    p.status, p.created_test_id = "approved", t.id
    audit(db, who.actor, "proposal.approve", f"proposal:{prid}", test_id=t.id)
    out = {**to_dict(p), "test_id": t.id}
    if body.run_after_approval:
        if not app.is_synthetic:
            raise HTTPException(422, "automatic run after approval is limited to synthetic applications")
        ex = create_execution(db, p.project_id, p.application_id, [t.id], None, None, None, "manual")
        audit(db, who.actor, "execution.start", f"execution:{ex.id}", reason="run after proposal approval")
        db.commit()
        get_manager().submit(ex.id)
        out["execution_id"] = ex.id
    return out
