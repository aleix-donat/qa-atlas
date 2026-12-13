"""Projects, applications, versions, routes, components, tests and suites."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api_utils import Page, get_or_404, paginate, to_dict
from app.db import get_db
from app.execution.dsl import validate_spec
from app.models import Application, ApplicationVersion, Component, FlakyMetric, Project, Route, TestCase, TestResult, TestSuite
from app.risk.engine import normalize_weights
from app.security.auth import Principal, require
from app.security.targets import TargetNotAllowed
from app.services.audit import audit
from app.services.targets import load_policy

router = APIRouter()
ENG = Depends(require("engineer"))
VIEW = Depends(require("viewer"))


class ProjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=2000)


class ProjectConfigIn(BaseModel):
    risk_weights: dict[str, float] | None = None
    risk_threshold: float | None = Field(default=None, ge=0, le=100)
    visual: dict[str, float] | None = None


class ApplicationIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    base_url: str = Field(max_length=500)
    environment: str = Field(default="local", max_length=40)
    is_synthetic: bool = False
    log_url: str | None = Field(default=None, max_length=500)
    control_url: str | None = Field(default=None, max_length=500)


class VersionIn(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    git_ref: str = Field(default="", max_length=80)
    notes: str = Field(default="", max_length=2000)


class RouteIn(BaseModel):
    kind: str = Field(pattern="^(page|api)$")
    method: str = Field(default="GET", pattern="^(GET|POST|PUT|PATCH|DELETE)$")
    path: str = Field(pattern=r"^/[A-Za-z0-9_\-./{}~%]*$", max_length=300)
    critical: bool = False


class ComponentIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    file_globs: list[str] = Field(default_factory=list, max_length=30)
    routes: list[str] = Field(default_factory=list, max_length=30)
    criticality: int = Field(default=3, ge=1, le=5)
    depends_on: list[str] = Field(default_factory=list, max_length=30)


class TestIn(BaseModel):
    __test__ = False
    application_id: int
    name: str = Field(min_length=2, max_length=200)
    type: str = Field(pattern="^(browser|api)$")
    spec: dict[str, Any]
    components: list[str] = Field(default_factory=list, max_length=20)
    tags: list[str] = Field(default_factory=list, max_length=10)


class SuiteIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    description: str = Field(default="", max_length=1000)
    test_ids: list[int] = Field(default_factory=list, max_length=500)


@router.get("/projects")
def list_projects(db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> list[dict[str, Any]]:
    return [to_dict(p) for p in db.scalars(select(Project).order_by(Project.id))]


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    p = Project(name=body.name, description=body.description, config={})
    db.add(p)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "project name already exists") from exc
    audit(db, who.actor, "project.create", f"project:{p.id}", name=p.name)
    return to_dict(p)


@router.get("/projects/{pid}")
def get_project(pid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    p = get_or_404(db, Project, pid)
    return {**to_dict(p), "effective_weights": normalize_weights((p.config or {}).get("risk_weights"))}


@router.patch("/projects/{pid}/config")
def update_config(
    pid: int, body: ProjectConfigIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    p = get_or_404(db, Project, pid)
    cfg = dict(p.config or {})
    if body.risk_weights is not None:
        try:
            normalize_weights(body.risk_weights)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        cfg["risk_weights"] = body.risk_weights
    if body.risk_threshold is not None:
        cfg["risk_threshold"] = body.risk_threshold
    if body.visual is not None:
        cfg["visual"] = body.visual
    p.config = cfg
    audit(db, who.actor, "project.config", f"project:{pid}", changed=sorted(body.model_dump(exclude_none=True)))
    return to_dict(p)


@router.get("/projects/{pid}/applications")
def list_apps(pid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> list[dict[str, Any]]:
    out = []
    for a in db.scalars(select(Application).where(Application.project_id == pid).order_by(Application.id)):
        d = to_dict(a)
        d["versions"] = [
            to_dict(v)
            for v in db.scalars(
                select(ApplicationVersion).where(ApplicationVersion.application_id == a.id).order_by(ApplicationVersion.id.desc())
            )
        ]
        d["routes"] = [
            to_dict(r) for r in db.scalars(select(Route).where(Route.application_id == a.id).order_by(Route.kind, Route.path))
        ]
        out.append(d)
    return out


@router.post("/projects/{pid}/applications", status_code=201)
def create_app(
    pid: int, body: ApplicationIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    get_or_404(db, Project, pid)
    policy = load_policy(db)
    try:  # registering an app never widens the allowlist: the target must already be allowed
        policy.check(body.base_url)
        for u in (body.log_url, body.control_url):
            if u:
                policy.check(u)
    except TargetNotAllowed as exc:
        raise HTTPException(
            400, f"target not allowed: {exc.reason}. Request an allowlist change (needs admin approval)."
        ) from exc
    a = Application(project_id=pid, **body.model_dump())
    db.add(a)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "application name already exists in project") from exc
    audit(db, who.actor, "application.create", f"application:{a.id}", base_url=a.base_url, synthetic=a.is_synthetic)
    return to_dict(a)


@router.post("/applications/{aid}/versions", status_code=201)
def create_version(
    aid: int, body: VersionIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    get_or_404(db, Application, aid)
    v = ApplicationVersion(application_id=aid, **body.model_dump())
    db.add(v)
    db.flush()
    audit(db, who.actor, "version.create", f"application:{aid}", label=v.label)
    return to_dict(v)


@router.post("/applications/{aid}/routes", status_code=201)
def add_route(aid: int, body: RouteIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    get_or_404(db, Application, aid)
    r = Route(application_id=aid, source="manual", **body.model_dump())
    db.add(r)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "route already registered") from exc
    audit(db, who.actor, "route.create", f"application:{aid}", path=r.path)
    return to_dict(r)


@router.get("/projects/{pid}/components")
def list_components(pid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> list[dict[str, Any]]:
    return [to_dict(c) for c in db.scalars(select(Component).where(Component.project_id == pid).order_by(Component.name))]


@router.post("/projects/{pid}/components", status_code=201)
def create_component(
    pid: int, body: ComponentIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    get_or_404(db, Project, pid)
    c = Component(project_id=pid, **body.model_dump())
    db.add(c)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "component already exists") from exc
    audit(db, who.actor, "component.create", f"component:{c.id}", name=c.name)
    return to_dict(c)


def _test_row(db: Session, t: TestCase) -> dict[str, Any]:
    d = to_dict(t)
    last = db.scalars(select(TestResult).where(TestResult.test_id == t.id).order_by(TestResult.id.desc()).limit(10)).all()
    d["recent"] = [r.status for r in reversed(last)]
    d["last_status"] = last[0].status if last else None
    d["last_duration_ms"] = last[0].duration_ms if last else None
    m = db.scalar(select(FlakyMetric).where(FlakyMetric.test_id == t.id))
    d["reliability"] = m.reliability if m else None
    d["reliability_class"] = m.classification if m else None
    return d


@router.get("/projects/{pid}/tests")
def list_tests(
    pid: int,
    type: str | None = None,
    q: str | None = None,
    component: str | None = None,
    db: Session = Depends(get_db, scope="function"),
    pg: Page = Depends(),
    _: Principal = VIEW,
) -> dict[str, Any]:
    stmt = select(TestCase).where(TestCase.project_id == pid).order_by(TestCase.id)
    if type:
        stmt = stmt.where(TestCase.type == type)
    if q:
        stmt = stmt.where(TestCase.name.ilike(f"%{q}%"))
    res = paginate(db, stmt, pg, lambda t: _test_row(db, t))
    if component:
        res["items"] = [i for i in res["items"] if component in i["components"]]
    return res


@router.post("/projects/{pid}/tests", status_code=201)
def create_test(pid: int, body: TestIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    get_or_404(db, Project, pid)
    app = get_or_404(db, Application, body.application_id)
    if app.project_id != pid:
        raise HTTPException(422, "application does not belong to project")
    try:
        validate_spec(body.type, body.spec)
    except ValueError as exc:
        raise HTTPException(422, f"invalid test spec: {str(exc)[:400]}") from exc
    t = TestCase(project_id=pid, origin="manual", **body.model_dump())
    db.add(t)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "test name already exists") from exc
    audit(db, who.actor, "test.create", f"test:{t.id}", name=t.name)
    return to_dict(t)


@router.get("/tests/{tid}")
def get_test(tid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    t = get_or_404(db, TestCase, tid)
    d = _test_row(db, t)
    rows = db.scalars(select(TestResult).where(TestResult.test_id == tid).order_by(TestResult.id.desc()).limit(40)).all()
    d["history"] = [
        {
            "result_id": r.id,
            "execution_id": r.execution_id,
            "status": r.status,
            "duration_ms": r.duration_ms,
            "version": r.version_label,
            "attempts": r.attempts,
            "category": r.failure_category,
            "at": r.started_at.isoformat() if r.started_at else None,
        }
        for r in rows
    ]
    m = db.scalar(select(FlakyMetric).where(FlakyMetric.test_id == tid))
    d["flaky"] = to_dict(m) if m else None
    return d


@router.patch("/tests/{tid}/enabled")
def set_enabled(tid: int, enabled: bool, db: Session = Depends(get_db, scope="function"), who: Principal = ENG) -> dict[str, Any]:
    t = get_or_404(db, TestCase, tid)
    t.enabled = enabled
    audit(db, who.actor, "test.enabled", f"test:{tid}", enabled=enabled)
    return to_dict(t)


@router.get("/projects/{pid}/suites")
def list_suites(pid: int, db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> list[dict[str, Any]]:
    return [to_dict(s) for s in db.scalars(select(TestSuite).where(TestSuite.project_id == pid).order_by(TestSuite.id))]


@router.post("/projects/{pid}/suites", status_code=201)
def create_suite(
    pid: int, body: SuiteIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    get_or_404(db, Project, pid)
    found = (
        db.scalar(select(func.count()).select_from(TestCase).where(TestCase.project_id == pid, TestCase.id.in_(body.test_ids)))
        or 0
    )
    if found != len(set(body.test_ids)):
        raise HTTPException(422, "some test ids do not exist in this project")
    s = TestSuite(project_id=pid, **body.model_dump())
    db.add(s)
    try:
        db.flush()
    except IntegrityError as exc:
        raise HTTPException(409, "suite name already exists") from exc
    audit(db, who.actor, "suite.create", f"suite:{s.id}", name=s.name)
    return to_dict(s)
