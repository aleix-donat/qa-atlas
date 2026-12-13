"""Effective execution limits = environment defaults overlaid with admin-approved runtime overrides."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import RuntimeSetting

LIMIT_BOUNDS: dict[str, tuple[int, int]] = {
    "test_timeout_seconds": (5, 300),
    "execution_timeout_seconds": (30, 3600),
    "max_retries": (0, 3),
    "explore_max_pages": (1, 100),
    "explore_max_actions": (1, 500),
    "explore_max_seconds": (10, 900),
    "artifact_retention_days": (1, 365),
}


def effective_limits(db: Session) -> dict[str, Any]:
    cfg = get_settings()
    out: dict[str, Any] = {k: getattr(cfg, k) for k in LIMIT_BOUNDS}
    row = db.get(RuntimeSetting, "limits")
    if row:
        out.update({k: v for k, v in row.value.items() if k in LIMIT_BOUNDS})
    return out


def validate_limits(payload: dict[str, Any]) -> dict[str, int]:
    clean: dict[str, int] = {}
    for k, v in payload.items():
        if k not in LIMIT_BOUNDS:
            raise ValueError(f"unknown limit: {k}")
        lo, hi = LIMIT_BOUNDS[k]
        if not isinstance(v, int) or isinstance(v, bool) or not lo <= v <= hi:
            raise ValueError(f"{k} must be an integer in [{lo}, {hi}]")
        clean[k] = v
    return clean
