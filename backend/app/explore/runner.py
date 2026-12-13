"""Runs an ExplorationRun in a background thread and persists steps/findings/routes."""

from __future__ import annotations

import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import select

from app.core.config import get_settings
from app.db import session_scope
from app.execution.orchestrator import get_manager
from app.explore.engine import ExploreCallbacks, ExploreLimits, explore
from app.models import Application, ExplorationFinding, ExplorationRun, ExplorationStep, Route, utcnow
from app.security.targets import TargetNotAllowed
from app.services.targets import load_policy

log = logging.getLogger("qa_atlas.explore")
_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="explore")
_cancel: dict[int, threading.Event] = {}


def submit(run_id: int) -> None:
    _cancel[run_id] = threading.Event()
    _pool.submit(_run, run_id)


def cancel(run_id: int) -> bool:
    ev = _cancel.get(run_id)
    if ev:
        ev.set()
    return ev is not None


def _run(run_id: int) -> None:
    cfg = get_settings()
    ev = _cancel[run_id]
    try:
        with session_scope() as db:
            run = db.get(ExplorationRun, run_id)
            assert run is not None
            app = db.get(Application, run.application_id)
            assert app is not None
            run.status = "running"
            policy = load_policy(db)
            base, synthetic, app_id = app.base_url, app.is_synthetic, app.id
            critical = [r.path for r in db.scalars(select(Route).where(Route.application_id == app.id, Route.critical.is_(True)))]
            limits = ExploreLimits(**run.limits)
            shot_dir = cfg.artifacts_dir / f"explore_{run_id}"
        shot_dir.mkdir(parents=True, exist_ok=True)
        seq = [0]

        def step(action: str, target: str, url: str, state: str, outcome: str, detail: dict[str, Any]) -> None:
            seq[0] += 1
            with session_scope() as db:
                db.add(
                    ExplorationStep(
                        run_id=run_id,
                        seq=seq[0],
                        action=action,
                        target=target[:300],
                        url=url[:500],
                        state_hash=state,
                        outcome=outcome[:30],
                        detail=detail,
                    )
                )

        def finding(kind: str, sev: str, url: str, detail: dict[str, Any], shot: str | None) -> None:
            rel = None
            if shot:
                rel = (
                    str(shot).replace("\\", "/").split("/artifacts/")[-1]
                    if "/artifacts/" in str(shot).replace("\\", "/")
                    else None
                )
                if rel is None:
                    rel = f"explore_{run_id}/{shot.replace(chr(92), '/').split('/')[-1]}"
            with session_scope() as db:
                db.add(ExplorationFinding(run_id=run_id, kind=kind, severity=sev, url=url[:500], detail=detail, screenshot=rel))

        def route(path: str) -> None:
            with session_scope() as db:
                if not db.scalar(
                    select(Route).where(
                        Route.application_id == app_id, Route.kind == "page", Route.method == "GET", Route.path == path
                    )
                ):
                    db.add(Route(application_id=app_id, kind="page", method="GET", path=path, source="exploration"))

        def cancelled() -> bool:
            with session_scope() as db:
                r = db.get(ExplorationRun, run_id)
                return bool(r and r.cancel_requested)

        cb = ExploreCallbacks(step, finding, route, str(shot_dir), cancelled)
        with get_manager().browser_slots:
            stats = explore(base, policy, synthetic, limits, cb, critical, cfg.headless, cfg.browser_no_sandbox, ev)
        with session_scope() as db:
            run = db.get(ExplorationRun, run_id)
            assert run is not None
            run.stats, run.status, run.finished_at = (
                stats,
                "cancelled" if ev.is_set() or stats["stopped_by"] == "cancelled" else "completed",
                utcnow(),
            )
    except TargetNotAllowed as exc:
        _fail(run_id, f"target not allowed: {exc.reason}")
    except Exception as exc:
        log.exception("exploration crashed")
        _fail(run_id, f"{type(exc).__name__}: {str(exc)[:200]}")
    finally:
        _cancel.pop(run_id, None)


def _fail(run_id: int, msg: str) -> None:
    with session_scope() as db:
        run = db.get(ExplorationRun, run_id)
        if run:
            run.status, run.finished_at, run.stats = "error", utcnow(), {**run.stats, "error": msg}
