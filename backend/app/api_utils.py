from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import HTTPException, Query
from sqlalchemy import Select, func, select
from sqlalchemy.inspection import inspect
from sqlalchemy.orm import Session


def to_dict(obj: Any, exclude: set[str] | None = None) -> dict[str, Any]:
    exclude = exclude or set()
    out: dict[str, Any] = {}
    for col in inspect(obj.__class__).columns:
        if col.key in exclude:
            continue
        v = getattr(obj, col.key)
        out[col.key] = v.isoformat() if isinstance(v, datetime) else v
    return out


class Page:
    def __init__(self, page: int = Query(1, ge=1, le=100000), page_size: int = Query(25, ge=1, le=200)) -> None:
        self.page, self.page_size = page, page_size


def paginate(db: Session, q: Select[Any], p: Page, convert: Any = to_dict) -> dict[str, Any]:
    total = db.scalar(select(func.count()).select_from(q.order_by(None).subquery())) or 0
    rows = db.scalars(q.offset((p.page - 1) * p.page_size).limit(p.page_size)).all()
    return {"items": [convert(r) for r in rows], "total": total, "page": p.page, "page_size": p.page_size}


def get_or_404(db: Session, model: type, id_: int, label: str | None = None) -> Any:
    obj = db.get(model, id_)
    if obj is None:
        raise HTTPException(404, f"{label or model.__name__} {id_} not found")
    return obj
