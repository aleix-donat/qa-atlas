"""Execution orchestration: bounded concurrency, hard timeouts, cancellation, evidence persistence.

Browser tests run in a child process per test (see worker.py). The orchestrator owns the process
and kills its whole tree on timeout or cancellation, so no browser can outlive its test.
Nothing here runs on the FastAPI event loop; executions run on a bounded thread pool.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import execution_id as exec_ctx
from app.db import session_scope
from app.execution.api_runner import run_api_test
from app.execution.dsl import ApiSpec, BrowserSpec, is_destructive, validate_spec
from app.models import Application, ApplicationVersion, Evidence, Execution, TestCase, TestResult, utcnow
from app.services.limits import effective_limits
from app.services.targets import load_policy

log = logging.getLogger("qa_atlas.exec")
BACKEND_DIR = Path(__file__).resolve().parents[2]
TERMINAL = {"passed", "failed", "error", "timeout", "cancelled", "skipped"}


def kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """Terminate a child process and all its descendants (browser processes included)."""
    if proc.poll() is not None:
        return
    try:
        if sys.platform == "win32":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=15, check=False)
        else:
            pgid = os.getpgid(proc.pid)
            # Never signal our own process group: only a child that leads its own session/group.
            if pgid != os.getpgid(0):
                os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, subprocess.TimeoutExpired, PermissionError):
        pass
    try:
        proc.kill()
    except OSError:
        pass
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        log.error("child process did not exit after kill", extra={"ctx": {"pid": proc.pid}})


class ExecutionManager:
    def __init__(self) -> None:
        cfg = get_settings()
        self.pool = ThreadPoolExecutor(max_workers=cfg.max_concurrent_executions, thread_name_prefix="exec")
        self.browser_slots = threading.BoundedSemaphore(cfg.max_concurrent_browsers)
        self.cancel_events: dict[int, threading.Event] = {}
        self.procs: dict[int, set[subprocess.Popen[bytes]]] = {}
        self.lock = threading.Lock()
        self.futures: dict[int, Any] = {}

    # ------------------------------------------------------------------ public
    def submit(self, execution_id: int) -> None:
        with self.lock:
            self.cancel_events[execution_id] = threading.Event()
            self.procs[execution_id] = set()
        self.futures[execution_id] = self.pool.submit(self._run_execution, execution_id)

    def cancel(self, execution_id: int) -> bool:
        with self.lock:
            ev = self.cancel_events.get(execution_id)
            procs = list(self.procs.get(execution_id, ()))
        if ev is None:
            return False
        ev.set()
        for p in procs:
            kill_tree(p)
        return True

    def wait(self, execution_id: int, timeout: float = 120) -> None:
        fut = self.futures.get(execution_id)
        if fut is not None:
            fut.result(timeout=timeout)

    def active_children(self) -> int:
        with self.lock:
            return sum(1 for s in self.procs.values() for p in s if p.poll() is None)

    def shutdown(self) -> None:
        for eid in list(self.cancel_events):
            self.cancel(eid)
        self.pool.shutdown(wait=True, cancel_futures=True)

    # ---------------------------------------------------------------- internals
    def _emit(self, execution_id: int, level: str, msg: str) -> None:
        with session_scope() as db:
            ex = db.get(Execution, execution_id)
            if ex is not None:
                ex.event_log = [*ex.event_log[-299:], {"ts": time.time(), "level": level, "msg": msg}]
        log.info(msg, extra={"ctx": {"execution": execution_id}})

    def _run_execution(self, execution_id: int) -> None:
        from app.flaky.analyzer import recompute_for_tests
        from app.investigation.engine import investigate_result

        exec_ctx.set(str(execution_id))
        cancel = self.cancel_events[execution_id]
        t0 = time.monotonic()
        try:
            with session_scope() as db:
                ex = db.get(Execution, execution_id)
                if ex is None:
                    return
                if ex.cancel_requested:
                    cancel.set()
                ex.status = "running"
                ex.started_at = utcnow()
                result_ids = [r.id for r in sorted(ex.results, key=lambda r: r.id)]
                limits = effective_limits(db)
            self._emit(execution_id, "info", f"execution started with {len(result_ids)} tests")
            deadline = t0 + limits["execution_timeout_seconds"]
            cfg = get_settings()
            with ThreadPoolExecutor(max_workers=cfg.max_concurrent_browsers, thread_name_prefix="test") as inner:
                futs = [inner.submit(self._run_test, execution_id, rid, cancel, deadline, limits) for rid in result_ids]
                for f in futs:
                    f.result()
            final = "cancelled" if cancel.is_set() else None
        except Exception:
            log.exception("execution crashed")
            final = "error"
            self._emit(execution_id, "error", "execution crashed; see server logs")
        # post-processing: investigations + flaky metrics (deterministic, AI optional)
        failed_ids: list[int] = []
        test_ids: list[int] = []
        with session_scope() as db:
            ex = db.get(Execution, execution_id)
            assert ex is not None
            for r in ex.results:
                test_ids.append(r.test_id)
                if r.status in ("failed", "error", "timeout"):
                    failed_ids.append(r.id)
        for rid in failed_ids:
            try:
                with session_scope() as db:
                    investigate_result(db, rid)
            except Exception:
                log.exception("investigation failed", extra={"ctx": {"result": rid}})
        try:
            with session_scope() as db:
                recompute_for_tests(db, test_ids)
        except Exception:
            log.exception("flaky recompute failed")
        with session_scope() as db:
            ex = db.get(Execution, execution_id)
            assert ex is not None
            counts: dict[str, int] = {}
            for r in ex.results:
                counts[r.status] = counts.get(r.status, 0) + 1
            ex.summary = {
                "counts": counts,
                "total": len(ex.results),
                "duration_ms": int((time.monotonic() - t0) * 1000),
                "active_children_at_end": self.active_children(),
            }
            ex.finished_at = utcnow()
            bad = counts.get("failed", 0) + counts.get("error", 0) + counts.get("timeout", 0)
            ex.status = final or ("failed" if bad else "passed")
            status = ex.status
        self._emit(execution_id, "info", f"execution finished: {status}")
        with self.lock:
            self.procs.pop(execution_id, None)
            self.cancel_events.pop(execution_id, None)

    def _run_test(
        self, execution_id: int, result_id: int, cancel: threading.Event, deadline: float, limits: dict[str, Any]
    ) -> None:
        with session_scope() as db:
            res = db.get(TestResult, result_id)
            assert res is not None
            test = db.get(TestCase, res.test_id)
            assert test is not None
            if cancel.is_set() or time.monotonic() > deadline:
                res.status = "cancelled" if cancel.is_set() else "skipped"
                res.error_message = "execution cancelled" if cancel.is_set() else "execution deadline reached"
                return
            res.status = "running"
            res.started_at = utcnow()
            app_row = db.get(Application, test.application_id)
            assert app_row is not None
            policy = load_policy(db)
            allowed = [{"host": e.host, "port": e.port, "allow_private": e.allow_private} for e in policy.entries]
            base_url, synthetic = app_row.base_url, app_row.is_synthetic
            log_url = app_row.log_url
            name, ttype, spec_raw = test.name, test.type, test.spec
            ex = db.get(Execution, execution_id)
            ver = db.get(ApplicationVersion, ex.version_id) if ex and ex.version_id else None
            res.version_label = ver.label if ver else None
        self._emit(execution_id, "info", f"running: {name}")
        t_wall = time.time()
        outcome: dict[str, Any]
        attempts = 0
        max_attempts = 1 + limits["max_retries"]
        history: list[str] = []
        try:
            spec = validate_spec(ttype, spec_raw)
            reasons = [] if synthetic else is_destructive(ttype, spec)
            if reasons:
                outcome = {
                    "status": "skipped",
                    "error": "blocked by safety policy: " + "; ".join(reasons[:3]),
                    "category": "policy_blocked",
                    "stage": "pre-flight",
                    "expected": None,
                    "actual": None,
                    "evidence": [],
                    "duration_ms": 0,
                }
            else:
                while True:
                    attempts += 1
                    outcome = self._execute(
                        execution_id,
                        result_id,
                        attempts,
                        ttype,
                        spec,
                        base_url,
                        allowed,
                        policy,
                        limits["test_timeout_seconds"],
                        cancel,
                    )
                    history.append(outcome["status"])
                    if (
                        outcome["status"] == "passed"
                        or cancel.is_set()
                        or attempts >= max_attempts
                        or outcome["status"] == "skipped"
                        or outcome.get("category") == "policy_blocked"
                    ):
                        break
        except Exception as exc:
            log.exception("test run crashed")
            outcome = {
                "status": "error",
                "error": f"{type(exc).__name__}: {str(exc)[:200]}",
                "category": "infrastructure",
                "stage": "orchestrator",
                "expected": None,
                "actual": None,
                "evidence": [],
                "duration_ms": 0,
            }
        if outcome["status"] != "passed" and not cancel.is_set():
            outcome["evidence"].extend(_collect_app_logs(log_url, t_wall - 1, policy))
        if outcome["status"] == "passed" and attempts > 1:
            outcome["category"] = "recovered_on_retry"
        with session_scope() as db:
            res = db.get(TestResult, result_id)
            assert res is not None
            res.status = outcome["status"] if not (cancel.is_set() and outcome["status"] != "passed") else "cancelled"
            res.attempts = attempts
            res.duration_ms = outcome.get("duration_ms", 0)
            res.stage, res.error_message = outcome.get("stage"), outcome.get("error")
            res.expected, res.actual = outcome.get("expected"), outcome.get("actual")
            res.failure_category = outcome.get("category")
            res.finished_at = utcnow()
            retention = timedelta(days=limits["artifact_retention_days"])
            for ev in outcome.get("evidence", []):
                db.add(
                    Evidence(
                        result_id=result_id,
                        execution_id=execution_id,
                        kind=ev["kind"],
                        title=ev["title"][:200],
                        data={**ev.get("data", {}), "attempt_history": history} if ev["kind"] == "dom" else ev.get("data", {}),
                        path=ev.get("path_rel"),
                        seq_ms=ev.get("seq_ms", 0),
                        expires_at=utcnow() + retention,
                    )
                )
        self._emit(
            execution_id,
            "info" if outcome["status"] == "passed" else "warn",
            f"{outcome['status']}: {name}" + (f" ({outcome.get('error')})" if outcome.get("error") else ""),
        )

    def _execute(
        self,
        execution_id: int,
        result_id: int,
        attempt: int,
        ttype: str,
        spec: BrowserSpec | ApiSpec,
        base_url: str,
        allowed: list[dict[str, Any]],
        policy: Any,
        timeout_s: int,
        cancel: threading.Event,
    ) -> dict[str, Any]:
        if ttype == "api":
            assert isinstance(spec, ApiSpec)
            t0 = time.monotonic()
            out = run_api_test(spec, base_url, policy, min(timeout_s, 20), cancel)
            out["duration_ms"] = int((time.monotonic() - t0) * 1000)
            return out
        rel = f"exec_{execution_id}/res_{result_id}/attempt_{attempt}"
        out_dir = get_settings().artifacts_dir / rel
        out_dir.mkdir(parents=True, exist_ok=True)
        job = {
            "spec": spec.model_dump(),
            "base_url": base_url,
            "allowed": allowed,
            "out_dir": str(out_dir),
            "timeout_s": timeout_s,
            "headless": get_settings().headless,
            "no_sandbox": get_settings().browser_no_sandbox,
        }
        with self.browser_slots:  # global cap on simultaneous browsers
            if cancel.is_set():
                return {"status": "cancelled", "error": "cancelled before start", "evidence": [], "duration_ms": 0}
            with tempfile.TemporaryFile() as out_f:
                kwargs: dict[str, Any] = {}
                if sys.platform != "win32":
                    kwargs["start_new_session"] = True
                proc = subprocess.Popen(
                    [sys.executable, "-m", "app.execution.worker"],
                    stdin=subprocess.PIPE,
                    stdout=out_f,
                    stderr=subprocess.DEVNULL,
                    cwd=str(BACKEND_DIR),
                    **kwargs,
                )
                with self.lock:
                    self.procs.setdefault(execution_id, set()).add(proc)
                started = time.monotonic()
                hard_limit = timeout_s + 20
                try:
                    assert proc.stdin is not None
                    proc.stdin.write(json.dumps(job).encode())
                    proc.stdin.close()
                    while proc.poll() is None:
                        if cancel.is_set():
                            kill_tree(proc)
                            return {
                                "status": "cancelled",
                                "error": "cancelled by user",
                                "category": "cancelled",
                                "stage": "running",
                                "evidence": [],
                                "duration_ms": int((time.monotonic() - started) * 1000),
                            }
                        if time.monotonic() - started > hard_limit:
                            kill_tree(proc)
                            return {
                                "status": "timeout",
                                "error": f"worker exceeded hard limit of {hard_limit}s and was killed",
                                "category": "timeout",
                                "stage": "running",
                                "expected": "test completes in time",
                                "actual": "browser process killed",
                                "evidence": [],
                                "duration_ms": int((time.monotonic() - started) * 1000),
                            }
                        time.sleep(0.1)
                finally:
                    kill_tree(proc)  # no-op if already exited; guarantees no leaked browser
                    with self.lock:
                        self.procs.get(execution_id, set()).discard(proc)
                out_f.seek(0)
                raw = out_f.read().decode("utf-8", "replace")
        marker = raw.rfind("RESULT:")
        if marker < 0:
            return {
                "status": "error",
                "error": "worker produced no result",
                "category": "infrastructure",
                "stage": "worker",
                "evidence": [],
                "duration_ms": 0,
            }
        outcome: dict[str, Any] = json.loads(raw[marker + 7 :].strip())
        for ev in outcome.get("evidence", []):
            if ev.get("path"):
                ev["path_rel"] = f"{rel}/{ev['path']}"
        return outcome


def _collect_app_logs(log_url: str | None, since: float, policy: Any) -> list[dict[str, Any]]:
    if not log_url:
        return []
    try:
        policy.check(log_url)
        r = httpx.get(log_url, params={"since": since}, timeout=5, follow_redirects=False)
        entries = r.json() if r.status_code == 200 else []
    except Exception:
        return [{"kind": "timing", "title": "application logs unavailable", "data": {}, "seq_ms": 0}]
    if not entries:
        return []
    from app.security.redact import redact_text

    safe = [{k: (redact_text(v, 300) if isinstance(v, str) else v) for k, v in e.items()} for e in entries[:60]]
    return [{"kind": "log", "title": f"{len(safe)} application log entries", "data": {"entries": safe}, "seq_ms": 0}]


_manager: ExecutionManager | None = None


def get_manager() -> ExecutionManager:
    global _manager
    if _manager is None:
        _manager = ExecutionManager()
    return _manager


def reset_manager() -> None:
    global _manager
    if _manager is not None:
        _manager.shutdown()
    _manager = None


def recover_interrupted(db: Session) -> int:
    """After a restart, executions that were mid-flight cannot be resumed: mark them honestly."""
    rows = db.scalars(select(Execution).where(Execution.status.in_(("queued", "running")))).all()
    for ex in rows:
        ex.status = "error"
        ex.finished_at = utcnow()
        ex.summary = {**ex.summary, "note": "interrupted by server restart"}
        for r in ex.results:
            if r.status in ("queued", "running"):
                r.status, r.error_message = "error", "interrupted by server restart"
    return len(rows)
