"""Exploratory testing, accessibility scans and visual regression."""

from __future__ import annotations

import time
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api_utils import get_or_404, to_dict
from app.core.config import get_settings
from app.db import get_db
from app.execution.orchestrator import get_manager
from app.explore import runner as explore_runner
from app.models import (
    A11yScan,
    Application,
    ApplicationVersion,
    ExplorationFinding,
    ExplorationRun,
    ExplorationStep,
    Project,
    VisualBaseline,
    VisualComparison,
)
from app.quality import a11y, visual
from app.security.auth import Principal, require
from app.security.targets import TargetNotAllowed
from app.services.audit import audit
from app.services.limits import effective_limits
from app.services.targets import load_policy

router = APIRouter()
ENG = Depends(require("engineer"))
VIEW = Depends(require("viewer"))
PATH = r"^/[A-Za-z0-9_\-./~%?=&]*$"


class ExploreIn(BaseModel):
    max_pages: int | None = Field(default=None, ge=1, le=100)
    max_actions: int | None = Field(default=None, ge=1, le=500)
    max_seconds: int | None = Field(default=None, ge=10, le=900)


class PathIn(BaseModel):
    path: str = Field(default="/", pattern=PATH, max_length=300)
    viewport: str = Field(default="1280x800", pattern=r"^\d{3,4}x\d{3,4}$")


def _app_url(db: Session, aid: int, path: str) -> tuple[Application, str]:
    app = get_or_404(db, Application, aid)
    return app, app.base_url.rstrip("/") + path


def _label(db: Session, aid: int) -> str:
    v = db.scalar(
        select(ApplicationVersion).where(ApplicationVersion.application_id == aid).order_by(ApplicationVersion.id.desc())
    )
    return v.label if v else ""


@router.post("/applications/{aid}/explorations", status_code=202)
def start_exploration(
    aid: int, body: ExploreIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    app = get_or_404(db, Application, aid)
    cap = effective_limits(db)  # requests can lower limits but never exceed the system limits
    limits = {
        "max_pages": min(body.max_pages or cap["explore_max_pages"], cap["explore_max_pages"]),
        "max_actions": min(body.max_actions or cap["explore_max_actions"], cap["explore_max_actions"]),
        "max_seconds": min(body.max_seconds or cap["explore_max_seconds"], cap["explore_max_seconds"]),
    }
    policy = {
        "synthetic_target": app.is_synthetic,
        "forms": "submitted with synthetic data" if app.is_synthetic else "never submitted",
        "buttons": "all non-destructive" if app.is_synthetic else "read-only labels only (search, filter, next...)",
        "external_links": "never followed",
        "destructive_controls": "always skipped",
        "network": "every request checked against the allowlist",
    }
    run = ExplorationRun(application_id=aid, status="queued", limits=limits, policy=policy, stats={})
    db.add(run)
    db.flush()
    audit(db, who.actor, "exploration.start", f"application:{aid}", limits=limits)
    db.commit()
    explore_runner.submit(run.id)
    return {"id": run.id, "limits": limits, "policy": policy}


@router.get("/applications/{aid}/explorations")
def list_explorations(aid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> list[dict[str, Any]]:
    return [
        to_dict(r)
        for r in db.scalars(
            select(ExplorationRun).where(ExplorationRun.application_id == aid).order_by(ExplorationRun.id.desc()).limit(20)
        )
    ]


@router.get("/explorations/{rid}")
def get_exploration(rid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    run = get_or_404(db, ExplorationRun, rid)
    steps = db.scalars(select(ExplorationStep).where(ExplorationStep.run_id == rid).order_by(ExplorationStep.seq)).all()
    finds = db.scalars(select(ExplorationFinding).where(ExplorationFinding.run_id == rid).order_by(ExplorationFinding.id)).all()
    pages = sorted({s.url for s in steps if s.action == "navigate" and s.outcome == "ok"})
    return {**to_dict(run), "steps": [to_dict(s) for s in steps], "findings": [to_dict(f) for f in finds], "pages": pages}


@router.post("/explorations/{rid}/cancel")
def cancel_exploration(rid: int, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, bool]:
    run = get_or_404(db, ExplorationRun, rid)
    if run.status not in ("queued", "running"):
        raise HTTPException(409, f"exploration already {run.status}")
    run.cancel_requested = True
    db.commit()
    audit(db, who.actor, "exploration.cancel", f"exploration:{rid}")
    explore_runner.cancel(rid)
    return {"cancel_requested": True}


@router.post("/applications/{aid}/a11y-scans", status_code=201)
def run_a11y(aid: int, body: PathIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    _, url = _app_url(db, aid, body.path)
    cfg = get_settings()
    shot = cfg.artifacts_dir / f"a11y_{aid}" / f"{int(time.time())}.png"
    policy = load_policy(db)
    label = _label(db, aid)
    db.commit()
    try:
        with get_manager().browser_slots:
            res = a11y.scan(url, policy, shot, cfg.headless, cfg.browser_no_sandbox)
    except TargetNotAllowed as exc:
        raise HTTPException(400, f"target not allowed: {exc.reason}") from exc
    row = A11yScan(
        application_id=aid,
        version_label=label,
        url=url,
        violations=res["violations"],
        keyboard=res["keyboard"],
        counts=res["counts"],
        screenshot=f"a11y_{aid}/{shot.name}",
    )
    db.add(row)
    db.flush()
    audit(db, who.actor, "a11y.scan", f"application:{aid}", path=body.path, violations=len(res["violations"]))
    return to_dict(row)


@router.get("/applications/{aid}/a11y-scans")
def list_a11y(aid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> list[dict[str, Any]]:
    return [
        to_dict(s)
        for s in db.scalars(select(A11yScan).where(A11yScan.application_id == aid).order_by(A11yScan.id.desc()).limit(30))
    ]


def _vp(v: str) -> tuple[int, int]:
    w, h = v.split("x")
    return max(320, min(int(w), 2560)), max(320, min(int(h), 2000))


@router.post("/applications/{aid}/visual/baselines", status_code=201)
def set_baseline(aid: int, body: PathIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    _, url = _app_url(db, aid, body.path)
    cfg = get_settings()
    rel = f"visual_{aid}/baseline_{abs(hash((body.path, body.viewport))) % 10**8}_{int(time.time())}.png"
    policy = load_policy(db)
    label = _label(db, aid)
    db.commit()
    try:
        with get_manager().browser_slots:
            layout = visual.capture(
                url, cfg.artifacts_dir / rel, _vp(body.viewport), cfg.headless, cfg.browser_no_sandbox, policy
            )
    except TargetNotAllowed as exc:
        raise HTTPException(400, f"target not allowed: {exc.reason}") from exc
    row = db.scalar(
        select(VisualBaseline).where(
            VisualBaseline.application_id == aid, VisualBaseline.route == body.path, VisualBaseline.viewport == body.viewport
        )
    )
    if row is None:
        row = VisualBaseline(application_id=aid, route=body.path, viewport=body.viewport, path=rel)
        db.add(row)
    row.path, row.layout, row.version_label, row.approved_by = rel, layout, label, who.actor
    db.flush()
    audit(db, who.actor, "visual.baseline", f"application:{aid}", route=body.path)  # baseline approval is human-attributed
    return to_dict(row, {"layout"})


@router.post("/applications/{aid}/visual/compare", status_code=201)
def compare(aid: int, body: PathIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    app, url = _app_url(db, aid, body.path)
    base = db.scalar(
        select(VisualBaseline).where(
            VisualBaseline.application_id == aid, VisualBaseline.route == body.path, VisualBaseline.viewport == body.viewport
        )
    )
    if base is None:
        raise HTTPException(404, "no approved baseline for this route/viewport; create one first")
    project = db.get(Project, app.project_id)
    thresholds = ((project.config if project else {}) or {}).get("visual")
    cfg = get_settings()
    stamp = int(time.time() * 1000)
    cur_rel, diff_rel = f"visual_{aid}/current_{stamp}.png", f"visual_{aid}/diff_{stamp}.png"
    policy = load_policy(db)
    label = _label(db, aid)
    db.commit()
    try:
        with get_manager().browser_slots:
            layout = visual.capture(
                url, cfg.artifacts_dir / cur_rel, _vp(body.viewport), cfg.headless, cfg.browser_no_sandbox, policy
            )
    except TargetNotAllowed as exc:
        raise HTTPException(400, f"target not allowed: {exc.reason}") from exc
    metrics = visual.compare(
        cfg.artifacts_dir / base.path, cfg.artifacts_dir / cur_rel, cfg.artifacts_dir / diff_rel, base.layout, layout, thresholds
    )
    row = VisualComparison(
        application_id=aid,
        baseline_id=base.id,
        route=body.path,
        version_label=label,
        current_path=cur_rel,
        diff_path=diff_rel,
        metrics=metrics,
        verdict=metrics["verdict"],
    )
    db.add(row)
    db.flush()
    audit(db, who.actor, "visual.compare", f"application:{aid}", route=body.path, verdict=row.verdict)
    return {**to_dict(row), "baseline_path": base.path, "baseline_version": base.version_label}


@router.get("/applications/{aid}/visual")
def visual_overview(aid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    bl = db.scalars(select(VisualBaseline).where(VisualBaseline.application_id == aid).order_by(VisualBaseline.id)).all()
    cmp_ = db.scalars(
        select(VisualComparison).where(VisualComparison.application_id == aid).order_by(VisualComparison.id.desc()).limit(30)
    ).all()
    bmap = {b.id: b for b in bl}
    return {
        "baselines": [to_dict(b, {"layout"}) for b in bl],
        "comparisons": [
            {**to_dict(c), "baseline_path": bmap[c.baseline_id].path if c.baseline_id in bmap else None} for c in cmp_
        ],
    }
