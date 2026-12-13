"""Settings, audit trail, change requests (allowlist/limits) and AI usage."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.ai.service import get_ai
from app.api_utils import Page, get_or_404, paginate, to_dict
from app.core.config import get_settings
from app.db import get_db
from app.models import AiUsage, AllowedTarget, AuditEvent, ChangeRequest, Evidence, RuntimeSetting, utcnow
from app.security.auth import Principal, require
from app.services.audit import audit
from app.services.limits import effective_limits, validate_limits

router = APIRouter()
ENG = Depends(require("engineer"))
ADMIN = Depends(require("admin"))
VIEW = Depends(require("viewer"))


class ChangeRequestIn(BaseModel):
    kind: str = Field(pattern="^(allowlist|limits)$")
    payload: dict[str, Any]
    reason: str = Field(min_length=5, max_length=1000)


class DecisionIn(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=1000)


@router.get("/me")
def me(who: Principal = VIEW) -> dict[str, str]:
    return {"role": who.role, "actor": who.actor}


@router.get("/settings")
def get_all_settings(db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    cfg = get_settings()
    ai = get_ai()
    return {
        "limits": effective_limits(db),
        "concurrency": {"executions": cfg.max_concurrent_executions, "browsers": cfg.max_concurrent_browsers},
        "targets": [to_dict(t) for t in db.scalars(select(AllowedTarget).order_by(AllowedTarget.id))],
        "ai": {
            "available": ai.available,
            "provider": ai.label,
            "configured_model": cfg.ai_model,
            "timeout_s": cfg.ai_timeout_seconds,
            "max_retries": cfg.ai_max_retries,
            "mode": "live model"
            if ai.available and ai.provider and ai.provider.name == "anthropic"
            else "mock provider (deterministic, not a language model)"
            if ai.available
            else "degraded: deterministic analysis only",
            "api_key_configured": bool(cfg.anthropic_api_key),
        },
        "security": {
            "auth": "bearer tokens with roles viewer/engineer/admin",
            "browser_no_sandbox": cfg.browser_no_sandbox,
            "headless": cfg.headless,
            "private_targets_require_explicit_allow": True,
            "generated_code_executed": False,
            "metadata_endpoints_blocked": True,
        },
        "retention": {"artifact_days": effective_limits(db)["artifact_retention_days"]},
    }


@router.get("/audit")
def list_audit(
    action: str | None = None, db: Session = Depends(get_db, scope="function"), pg: Page = Depends(), _: Principal = ADMIN
) -> dict[str, Any]:
    q = select(AuditEvent).order_by(AuditEvent.id.desc())
    if action:
        q = q.where(AuditEvent.action.like(f"{action}%"))
    return paginate(db, q, pg)


@router.get("/change-requests")
def list_change_requests(db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> list[dict[str, Any]]:
    return [to_dict(c) for c in db.scalars(select(ChangeRequest).order_by(ChangeRequest.id.desc()).limit(50))]


@router.post("/change-requests", status_code=201)
def create_change_request(
    body: ChangeRequestIn, db: Session = Depends(get_db, scope="function"), who: Principal = ENG
) -> dict[str, Any]:
    if body.kind == "limits":
        try:
            body.payload = validate_limits(body.payload)  # type: ignore[assignment]
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
    else:
        host = str(body.payload.get("host", "")).strip().lower()
        port = body.payload.get("port")
        if not host or any(c in host for c in "/@ \\") or (port is not None and not isinstance(port, int)):
            raise HTTPException(422, "allowlist payload needs a bare 'host' and optional integer 'port'")
        body.payload = {"host": host, "port": port, "allow_private": bool(body.payload.get("allow_private", False))}
    cr = ChangeRequest(kind=body.kind, payload=body.payload, requested_by=who.actor, reason=body.reason)
    db.add(cr)
    db.flush()
    audit(db, who.actor, "change_request.create", f"change_request:{cr.id}", kind=cr.kind)
    return to_dict(cr)


@router.post("/change-requests/{cid}/decision")
def decide(cid: int, body: DecisionIn, db: Session = Depends(get_db, scope="function"), who: Principal = ADMIN) -> dict[str, Any]:
    cr = get_or_404(db, ChangeRequest, cid)
    if cr.status != "pending":
        raise HTTPException(409, f"already {cr.status}")
    if cr.requested_by == who.actor:
        raise HTTPException(403, "four-eyes rule: the requester cannot approve their own change")
    cr.status = "approved" if body.approve else "rejected"
    cr.decided_by = who.actor
    if body.approve:
        if cr.kind == "limits":
            row = db.get(RuntimeSetting, "limits")
            merged = {**(row.value if row else {}), **cr.payload}
            if row:
                row.value = merged
            else:
                db.add(RuntimeSetting(key="limits", value=merged))
        else:
            p = cr.payload
            if not db.scalar(select(AllowedTarget).where(AllowedTarget.host == p["host"], AllowedTarget.port == p.get("port"))):
                db.add(AllowedTarget(host=p["host"], port=p.get("port"), allow_private=p["allow_private"], created_by=who.actor))
    audit(db, who.actor, f"change_request.{cr.status}", f"change_request:{cid}", kind=cr.kind, note=body.note)
    return to_dict(cr)


@router.get("/ai/usage")
def ai_usage(db: Session = Depends(get_db, scope="function"), _: Principal = VIEW) -> dict[str, Any]:
    rows = db.execute(
        select(
            AiUsage.purpose,
            AiUsage.provider,
            func.count(),
            func.sum(AiUsage.input_tokens),
            func.sum(AiUsage.output_tokens),
            func.sum(AiUsage.cost_usd),
            func.sum(case((AiUsage.success.is_(True), 1), else_=0)),
        ).group_by(AiUsage.purpose, AiUsage.provider)
    ).all()
    return {
        "by_purpose": [
            {
                "purpose": r[0],
                "provider": r[1],
                "calls": r[2],
                "input_tokens": r[3] or 0,
                "output_tokens": r[4] or 0,
                "cost_usd": round(r[5] or 0, 4),
                "successes": r[6] or 0,
            }
            for r in rows
        ],
        "note": "Costs are estimates from configured per-token prices; mock calls cost 0.",
    }


@router.post("/maintenance/retention")
def run_retention(db: Session = Depends(get_db, scope="function"), who: Principal = ADMIN) -> dict[str, int]:
    removed = purge_expired(db)
    audit(db, who.actor, "retention.run", "", **removed)
    return removed


def purge_expired(db: Session) -> dict[str, int]:
    root = get_settings().artifacts_dir.resolve()
    now = utcnow()
    rows = db.scalars(select(Evidence).where(Evidence.expires_at.is_not(None), Evidence.expires_at < now)).all()
    files = 0
    for ev in rows:
        if ev.path:
            f = (root / ev.path).resolve()
            if root in f.parents and f.is_file():
                f.unlink(missing_ok=True)
                files += 1
        db.delete(ev)
    _ = timedelta
    return {"evidence_rows": len(rows), "files": files}
