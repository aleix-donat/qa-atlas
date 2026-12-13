from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AllowedTarget
from app.security.targets import AllowedEntry, TargetPolicy


def bootstrap_allowlist(db: Session) -> None:
    """Seed the local-demo allowlist from environment. Only runs for entries not already present."""
    cfg = get_settings()
    for raw in filter(None, (x.strip() for x in cfg.bootstrap_targets.split(","))):
        host, _, port = raw.partition(":")
        exists = db.scalar(
            select(AllowedTarget).where(AllowedTarget.host == host, AllowedTarget.port == (int(port) if port else None))
        )
        if not exists:
            db.add(
                AllowedTarget(
                    host=host, port=int(port) if port else None, allow_private=cfg.bootstrap_allow_private, created_by="bootstrap"
                )
            )


def load_policy(db: Session) -> TargetPolicy:
    rows = db.scalars(select(AllowedTarget)).all()
    return TargetPolicy([AllowedEntry(r.host, r.port, r.allow_private) for r in rows])
