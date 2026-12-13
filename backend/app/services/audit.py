from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import correlation_id
from app.models import AuditEvent
from app.security.redact import redact_text


def audit(db: Session, actor: str, action: str, subject: str = "", **detail: Any) -> None:
    safe = {k: (redact_text(v, 500) if isinstance(v, str) else v) for k, v in detail.items()}
    db.add(AuditEvent(actor=actor, action=action, subject=subject[:120], detail=safe, correlation_id=correlation_id.get()))
