"""Transparent, configurable change-impact scoring.

score(component) = 100 * sum_i( w_i * f_i )   with weights normalised to sum 1 and every factor f_i in [0,1].
Every factor is returned with its value, weight, point contribution and a human-readable reason.
This engine is deterministic; AI only adds an optional narrative interpretation elsewhere.
"""

from __future__ import annotations

import fnmatch
import math
from dataclasses import dataclass, field
from typing import Any

from app.risk.diffparse import FileChange

DEFAULT_WEIGHTS = {"change_magnitude": 0.25, "sensitivity": 0.20, "criticality": 0.25, "history": 0.15, "dependency": 0.15}
DEFAULT_THRESHOLD = 25.0
LEVELS = [(70, "critical"), (50, "high"), (30, "medium"), (0, "low")]


@dataclass
class ComponentDef:
    name: str
    file_globs: list[str]
    criticality: int = 3
    depends_on: list[str] = field(default_factory=list)
    routes: list[str] = field(default_factory=list)


@dataclass
class TestDef:
    id: int
    name: str
    components: list[str]
    tags: list[str] = field(default_factory=list)
    enabled: bool = True
    recent_fail_rate: float = 0.0
    recent_runs: int = 0
    flaky: bool = False
    type: str = "browser"


def normalize_weights(w: dict[str, float] | None) -> dict[str, float]:
    merged = {**DEFAULT_WEIGHTS, **(w or {})}
    for k, v in merged.items():
        if k not in DEFAULT_WEIGHTS or not isinstance(v, int | float) or v < 0:
            raise ValueError(f"invalid weight: {k}")
    total = sum(merged.values())
    if total <= 0:
        raise ValueError("weights must sum to a positive number")
    return {k: round(v / total, 4) for k, v in merged.items()}


def level(score: float) -> str:
    return next(name for floor, name in LEVELS if score >= floor)


def match_files(comp: ComponentDef, files: list[FileChange]) -> list[FileChange]:
    return [f for f in files if any(fnmatch.fnmatch(f.path, g) for g in comp.file_globs)]


def assess_components(
    files: list[FileChange], comps: list[ComponentDef], comp_fail_rates: dict[str, tuple[float, int]], weights: dict[str, float]
) -> list[dict[str, Any]]:
    w = normalize_weights(weights)
    by_name = {c.name: c for c in comps}
    dependents: dict[str, list[str]] = {c.name: [] for c in comps}
    for c in comps:
        for d in c.depends_on:
            if d in dependents:
                dependents[d].append(c.name)
    direct: dict[str, list[FileChange]] = {c.name: match_files(c, files) for c in comps}
    direct = {k: v for k, v in direct.items() if v}
    magnitude = {n: 1 - math.exp(-sum(f.lines for f in fs) / 60) for n, fs in direct.items()}

    # propagate impact to dependents (breadth first, decaying 0.6 per hop)
    reach: dict[str, tuple[float, str, int]] = {}
    frontier = [(n, magnitude[n], n, 0) for n in direct]
    while frontier:
        name, mag, origin, hops = frontier.pop(0)
        for dep in dependents.get(name, []):
            val = mag * 0.6
            if dep not in direct and (dep not in reach or reach[dep][0] < val) and val > 0.02:
                reach[dep] = (val, origin, hops + 1)
                frontier.append((dep, val, origin, hops + 1))

    results: list[dict[str, Any]] = []
    for name in list(direct) + [n for n in reach if n not in direct]:
        comp = by_name[name]
        fs = direct.get(name, [])
        factors: list[dict[str, Any]] = []

        def add(key: str, value: float, why: str, factors: list[dict[str, Any]] = factors) -> None:
            value = max(0.0, min(1.0, value))
            factors.append(
                {
                    "factor": key,
                    "value": round(value, 3),
                    "weight": w[key],
                    "points": round(100 * w[key] * value, 1),
                    "explanation": why,
                }
            )

        lines = sum(f.lines for f in fs)
        add(
            "change_magnitude",
            magnitude.get(name, 0.0),
            f"{lines} changed lines across {len(fs)} file(s)" if fs else "no direct file changes",
        )
        cats: dict[str, int] = {}
        for f in fs:
            for k, v in f.sensitive.items():
                cats[k] = cats.get(k, 0) + v
        sens = min(1.0, 0.3 * len(cats) + (0.15 if any(c >= 3 for c in cats.values()) else 0))
        add(
            "sensitivity",
            sens,
            "touches " + ", ".join(sorted(cats)) + " logic" if cats else "no sensitive keywords in changed lines",
        )
        add("criticality", (comp.criticality - 1) / 4, f"declared criticality {comp.criticality}/5")
        fr, runs = comp_fail_rates.get(name, (0.0, 0))
        add(
            "history",
            fr * (min(runs, 10) / 10) ** 0.5 if runs else 0.0,
            f"{round(fr * 100)}% of the last {runs} linked-test results failed"
            if runs
            else "no execution history for linked tests",
        )
        if name in reach:
            val, origin, hops = reach[name]
            add("dependency", val, f"depends (via {hops} hop(s)) on changed component '{origin}'")
        else:
            nd = len(dependents.get(name, []))
            add("dependency", min(1.0, 0.25 * nd), f"{nd} component(s) depend on this one" if nd else "no dependents")
        score = round(sum(f["points"] for f in factors), 1)
        results.append(
            {
                "component": name,
                "score": score,
                "level": level(score),
                "direct": name in direct,
                "files": [f.path for f in fs],
                "factors": factors,
                "routes": comp.routes,
                "reason": _headline(name, name in direct, factors),
            }
        )
    results.sort(key=lambda r: r["score"], reverse=True)
    return results


def _headline(name: str, direct: bool, factors: list[dict[str, Any]]) -> str:
    top = sorted(factors, key=lambda f: f["points"], reverse=True)[:2]
    prefix = "Directly changed" if direct else "Indirectly affected"
    return f"{prefix}; main drivers: " + "; ".join(
        f"{t['factor'].replace('_', ' ')} (+{t['points']}) - {t['explanation']}" for t in top
    )


def plan_tests(
    comp_results: list[dict[str, Any]], tests: list[TestDef], threshold: float = DEFAULT_THRESHOLD, max_tests: int | None = None
) -> dict[str, Any]:
    risk = {c["component"]: c for c in comp_results}
    selected: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for t in tests:
        if not t.enabled:
            excluded.append({"test_id": t.id, "name": t.name, "reason": "test is disabled"})
            continue
        linked = [risk[c] for c in t.components if c in risk]
        base = max((c["score"] for c in linked), default=0.0)
        hist_pts = round(15 * t.recent_fail_rate * min(1.0, t.recent_runs / 5), 1) if t.recent_runs else 0.0
        score = round(min(100.0, base + hist_pts), 1)
        reasons = [f"component '{c['component']}' risk {c['score']} ({c['level']})" for c in linked[:3]]
        if hist_pts:
            reasons.append(f"+{hist_pts} for recent failures of this test")
        smoke = "smoke" in t.tags
        if not t.components:
            excluded.append(
                {
                    "test_id": t.id,
                    "name": t.name,
                    "reason": "no coverage association; cannot estimate impact"
                    + (" (smoke tests are always considered)" if smoke else ""),
                }
            )
            continue
        if score >= threshold or (smoke and linked):
            if smoke and score < threshold:
                reasons.append("smoke test covering an affected area")
            if t.flaky:
                reasons.append("flaky history: failures should be re-run before being trusted")
            selected.append(
                {"test_id": t.id, "name": t.name, "score": score, "reasons": reasons, "flaky": t.flaky, "type": t.type}
            )
        else:
            why = (
                "linked components are not affected by this change"
                if not linked
                else f"best linked risk {score} is below threshold {threshold}"
            )
            excluded.append({"test_id": t.id, "name": t.name, "reason": why})
    selected.sort(key=lambda s: (s["score"], -s["test_id"]), reverse=True)
    if max_tests is not None and len(selected) > max_tests:
        for s in selected[max_tests:]:
            excluded.append(
                {
                    "test_id": s["test_id"],
                    "name": s["name"],
                    "reason": f"over execution budget of {max_tests} tests (score {s['score']})",
                }
            )
        selected = selected[:max_tests]
    for i, s in enumerate(selected, 1):
        s["priority"] = i
    return {
        "selected": selected,
        "excluded": excluded,
        "threshold": threshold,
        "summary": f"{len(selected)} of {len(selected) + len(excluded)} tests selected",
    }
