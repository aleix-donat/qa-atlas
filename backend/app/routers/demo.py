"""Demo helpers: seed data, defect switches, simulated code changes. Synthetic targets only."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_utils import get_or_404, to_dict
from app.db import get_db
from app.models import Application, ApplicationVersion, Project
from app.security.auth import Principal, require
from app.services.audit import audit
from app.services.demo import DEMO_PROJECT, SCENARIOS, control, reset_demo_project, seed_demo
from app.services.risk import run_assessment

router = APIRouter(prefix="/demo")
ENG = Depends(require("engineer"))
ADMIN = Depends(require("admin"))
VIEW = Depends(require("viewer"))


class DefectIn(BaseModel):
    on: bool


def _demo_app(db: Session) -> Application:
    p = db.scalar(select(Project).where(Project.name == DEMO_PROJECT))
    app = db.scalar(select(Application).where(Application.project_id == p.id)) if p else None
    if app is None:
        raise HTTPException(404, "demo project not seeded; POST /demo/seed first")
    return app


@router.post("/seed", status_code=201)
def seed(db: Session = Depends(get_db, scope="function"), who: Principal = ADMIN) -> dict[str, Any]:
    p = seed_demo(db)
    audit(db, who.actor, "demo.seed", f"project:{p.id}")
    return {"project_id": p.id}


@router.post("/reset")
def reset(db: Session = Depends(get_db, scope="function"), who: Principal = ADMIN) -> dict[str, Any]:
    """Reset Atlas demo data AND the demo app (defects off, data cleared)."""
    p = reset_demo_project(db)
    app = db.scalar(select(Application).where(Application.project_id == p.id))
    app_reset = "skipped"
    if app:
        try:
            control(db, app, "POST", "/reset")
            app_reset = "ok"
        except (ConnectionError, PermissionError) as exc:
            app_reset = str(exc)
    audit(db, who.actor, "demo.reset", f"project:{p.id}", app_reset=app_reset)
    return {"project_id": p.id, "application_reset": app_reset}


@router.get("/defects")
def defects(db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    app = _demo_app(db)
    try:
        return {"reachable": True, "defects": control(db, app, "GET", "/defects")}
    except (ConnectionError, PermissionError) as exc:
        return {"reachable": False, "error": str(exc), "defects": {}}


@router.post("/defects/{name}")
def set_defect(
    name: str, body: DefectIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    app = _demo_app(db)
    try:
        out = control(db, app, "POST", f"/defects/{name}", {"on": body.on})
    except ConnectionError as exc:
        raise HTTPException(502, str(exc)) from exc
    audit(db, who.actor, "demo.defect", f"application:{app.id}", defect=name, on=body.on)
    return out


@router.get("/scenarios")
def scenarios(_: Principal = VIEW) -> list[dict[str, Any]]:
    return [
        {"id": k, **{x: v[x] for x in ("title", "description", "defects", "version")}, "diff": v["diff"]}
        for k, v in SCENARIOS.items()
    ]


@router.post("/scenarios/{sid}/apply", status_code=201)
def apply_scenario(sid: str, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    sc = SCENARIOS.get(sid)
    if sc is None:
        raise HTTPException(404, "unknown scenario")
    app = _demo_app(db)
    project = get_or_404(db, Project, app.project_id)
    try:
        control(db, app, "POST", "/reset")  # start from a clean state, then switch on this scenario's defects
        for d in sc["defects"]:
            control(db, app, "POST", f"/defects/{d}", {"on": True})
    except ConnectionError as exc:
        raise HTTPException(502, str(exc)) from exc
    label = f"{sc['version']}-{sid}"
    v = db.scalar(
        select(ApplicationVersion).where(ApplicationVersion.application_id == app.id, ApplicationVersion.label == label)
    )
    if v is None:
        v = ApplicationVersion(application_id=app.id, label=label, git_ref="demo", notes=f"Simulated change: {sc['title']}")
        db.add(v)
        db.flush()
    out = run_assessment(db, project, sc["diff"], sc["title"], v.id, "diff")
    audit(db, who.actor, "demo.scenario", f"application:{app.id}", scenario=sid, defects=sc["defects"])
    return {"version": to_dict(v), "scenario": sid, "applied_defects": sc["defects"], "assessment": out}
