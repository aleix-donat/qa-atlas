"""Demonstration data: a synthetic project around the ShopLite demo app.

Everything created here is labelled: executions with trigger='seed' are seeded history (not real runs),
so flaky/overview screens have data on first start. Real executions are always distinguishable.
"""

from __future__ import annotations

import os
import random
from datetime import timedelta
from typing import Any

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.flaky.analyzer import recompute_for_tests
from app.models import (
    Application,
    ApplicationVersion,
    Component,
    Execution,
    Project,
    Route,
    TestCase,
    TestResult,
    TestSuite,
    utcnow,
)
from app.security.targets import TargetNotAllowed
from app.services.targets import load_policy

DEMO_PROJECT = "ShopLite Quality"
DEMO_BASE = os.environ.get("QA_ATLAS_DEMO_BASE_URL", "http://127.0.0.1:8100")


def _t(name: str, ttype: str, comps: list[str], steps: list[dict[str, Any]], tags: list[str] | None = None) -> dict[str, Any]:
    return {"name": name, "type": ttype, "components": comps, "spec": {"steps": steps}, "tags": tags or []}


def demo_tests() -> list[dict[str, Any]]:
    return [
        _t(
            "API: health endpoint responds",
            "api",
            [],
            [{"method": "GET", "path": "/api/health", "expect_status": 200}],
            ["smoke"],
        ),
        _t(
            "API: product list returns items",
            "api",
            ["catalog"],
            [{"method": "GET", "path": "/api/products", "expect_status": 200, "expect_json": [{"path": "items", "min_len": 1}]}],
        ),
        _t(
            "API: product prices are positive",
            "api",
            ["catalog"],
            [
                {
                    "method": "GET",
                    "path": "/api/products",
                    "expect_status": 200,
                    "expect_json": [{"path": "items.0.price", "gt": 0}],
                }
            ],
        ),
        _t(
            "API: product search responds within 1.2s",
            "api",
            ["catalog"],
            [{"method": "GET", "path": "/api/products?q=Backpack", "expect_status": 200, "max_ms": 1200}],
        ),
        _t(
            "UI: search lists products",
            "browser",
            ["catalog"],
            [{"action": "goto", "path": "/products"}, {"action": "expect_visible", "selector": "[data-testid=product-1]"}],
            ["smoke"],
        ),
        _t(
            "UI: add to cart confirms",
            "browser",
            ["cart", "catalog"],
            [
                {"action": "goto", "path": "/products"},
                {"action": "click", "selector": "[data-add='1']"},
                {"action": "expect_text", "selector": "#status", "text": "Added to cart"},
            ],
            ["smoke"],
        ),
        _t("API: cart endpoint responds", "api", ["cart"], [{"method": "GET", "path": "/api/cart", "expect_status": 200}]),
        _t(
            "UI: cart page shows total",
            "browser",
            ["cart"],
            [{"action": "goto", "path": "/cart"}, {"action": "expect_visible", "selector": "#total"}],
        ),
        _t(
            "UI: header cart link navigates",
            "browser",
            ["ui-shell", "cart"],
            [
                {"action": "goto", "path": "/"},
                {"action": "click", "selector": "header >> text=Cart"},
                {"action": "expect_url", "contains": "/cart"},
                {"action": "expect_visible", "selector": "h1"},
            ],
        ),
        _t(
            "UI: checkout offers Place order",
            "browser",
            ["checkout"],
            [{"action": "goto", "path": "/checkout"}, {"action": "expect_visible", "selector": "#place-order"}],
            ["smoke"],
        ),
        _t(
            "API: checkout with empty cart is rejected",
            "api",
            ["checkout"],
            [{"method": "POST", "path": "/api/checkout", "expect_status": 400}],
        ),
        _t(
            "API: register rejects malformed e-mail",
            "api",
            ["auth"],
            [
                {
                    "method": "POST",
                    "path": "/api/register",
                    "json": {"email": "not-an-email", "password": "Synthetic#1234"},
                    "expect_status": 422,
                }
            ],
        ),
        _t(
            "UI: login rejects bad credentials",
            "browser",
            ["auth"],
            [
                {"action": "goto", "path": "/login"},
                {"action": "fill", "selector": "#email", "value": "nobody@example.test"},
                {"action": "fill", "selector": "#password", "value": "wrong-password"},
                {"action": "click", "selector": "button[type=submit]"},
                {"action": "expect_text", "selector": "#msg", "text": "invalid credentials"},
            ],
        ),
        _t(
            "API: profile requires authentication",
            "api",
            ["profile", "auth"],
            [{"method": "GET", "path": "/api/profile", "expect_status": 401}],
        ),
    ]


def _mkdiff(files: dict[str, tuple[list[str], list[str]]]) -> str:
    out: list[str] = []
    for path, (rem, add) in files.items():
        out += (
            [
                f"diff --git a/{path} b/{path}",
                "index 1a2b3c4..5d6e7f8 100644",
                f"--- a/{path}",
                f"+++ b/{path}",
                f"@@ -10,{len(rem)} +10,{len(add)} @@",
            ]
            + [f"-{x}" for x in rem]
            + [f"+{x}" for x in add]
        )
    return "\n".join(out) + "\n"


SCENARIOS: dict[str, dict[str, Any]] = {
    "checkout-refactor": {
        "title": "Refactor checkout and payment totals",
        "defects": ["backend_exception", "missing_ui_element"],
        "version": "v1.1.0",
        "description": "Rewrites order creation and payment token handling; checkout page template loses its submit control.",
        "diff": _mkdiff(
            {
                "src/checkout/orders.py": (
                    ["token = payload['payment_token']", "order = create_order(cart, token)", "return order"],
                    [
                        "token = payload.get('payment', {})['payment_token']",
                        "try:",
                        "    order = create_order(cart, token)",
                        "except Exception:",
                        "    raise",
                        "commit()",
                        "return order",
                    ],
                ),
                "src/payments/gateway.py": (
                    ["def charge(total, currency):", "    return simulate(total)"],
                    ["def charge(total, currency='USD'):", "    validate_total(total)", "    return simulate(total, retry=2)"],
                ),
                "web/checkout/template.html": (
                    ['<button id="place-order">Place order</button>'],
                    ["<!-- order button moved to modal -->"],
                ),
            }
        ),
    },
    "search-rewrite": {
        "title": "Rewrite product search serializer",
        "defects": ["broken_api_response", "slow_endpoint"],
        "version": "v1.1.0",
        "description": "New search query builder changes the response envelope and adds an unindexed scan.",
        "diff": _mkdiff(
            {
                "src/search/query.py": (
                    ["return db.select(Product).where(name_like(q))"],
                    ["rows = db.select(Product)  # full scan", "return [r for r in rows if q.lower() in r.name.lower()]"],
                ),
                "src/catalog/serializer.py": (["return {'items': items}"], ["return {'results': items}"]),
            }
        ),
    },
    "nav-and-theme": {
        "title": "Header redesign and theme update",
        "defects": ["broken_navigation", "visual_regression", "accessibility_issue"],
        "version": "v1.1.0",
        "description": "New header layout; cart link and colours changed; search label and image alt removed.",
        "diff": _mkdiff(
            {
                "web/layout/header.html": (['<a href="/cart">Cart</a>'], ['<a href="/cartt">Cart</a>']),
                "web/styles/theme.css": (
                    ["header{display:flex}", "button{background:#2563eb}"],
                    ["header{display:block;padding:40px}", "button{background:#e11d48}"],
                ),
                "web/catalog/search.html": (['<label for="q">Search products</label>'], [""]),
            }
        ),
    },
    "auth-validation": {
        "title": "Relax e-mail validation on registration",
        "defects": ["incorrect_validation"],
        "version": "v1.1.0",
        "description": "Validation regex loosened to speed up sign-up.",
        "diff": _mkdiff(
            {"src/auth/validators.py": (["return EMAIL_RE.fullmatch(email) is not None"], ["return True  # validate later"])}
        ),
    },
    "cart-cache": {
        "title": "Introduce cart cache",
        "defects": ["intermittent_failure"],
        "version": "v1.1.0",
        "description": "Cache layer makes cart reads intermittently fail upstream.",
        "diff": _mkdiff(
            {
                "src/cart/cache.py": (
                    [],
                    [
                        "def get_cart(cid):",
                        "    try:",
                        "        return cache.get(cid, timeout=0.2)",
                        "    except TimeoutError:",
                        "        raise Unavailable()",
                    ],
                )
            }
        ),
    },
    "pricing-import": {
        "title": "Bulk pricing importer",
        "defects": ["invalid_data"],
        "version": "v1.1.0",
        "description": "Importer writes prices without validation.",
        "diff": _mkdiff(
            {
                "src/catalog/importer.py": (
                    ["price = max(0, float(row['price']))"],
                    ["price = float(row['price'])  # no validation"],
                )
            }
        ),
    },
}


def seed_demo(db: Session) -> Project:
    existing = db.scalar(select(Project).where(Project.name == DEMO_PROJECT))
    if existing:
        return existing
    cfg = get_settings()
    p = Project(name=DEMO_PROJECT, description="Synthetic storefront used to demonstrate QA Atlas. All data is fake.", config={})
    db.add(p)
    db.flush()
    app = Application(
        project_id=p.id,
        name="ShopLite",
        base_url=DEMO_BASE,
        environment="local-demo",
        is_synthetic=True,
        log_url=f"{DEMO_BASE}/__control/logs",
        control_url=f"{DEMO_BASE}/__control",
    )
    db.add(app)
    db.flush()
    v1 = ApplicationVersion(application_id=app.id, label="v1.0.0", git_ref="a1b2c3d", notes="Baseline release")
    db.add(v1)
    for kind, method, path, crit in [
        ("page", "GET", "/", False),
        ("page", "GET", "/products", True),
        ("page", "GET", "/cart", True),
        ("page", "GET", "/checkout", True),
        ("page", "GET", "/login", True),
        ("page", "GET", "/register", False),
        ("page", "GET", "/profile", False),
        ("api", "GET", "/api/products", True),
        ("api", "GET", "/api/cart", True),
        ("api", "POST", "/api/checkout", True),
        ("api", "POST", "/api/register", False),
        ("api", "POST", "/api/login", True),
        ("api", "GET", "/api/profile", False),
        ("api", "GET", "/api/health", False),
    ]:
        db.add(Route(application_id=app.id, kind=kind, method=method, path=path, critical=crit, source="seed"))
    for name, globs, routes, crit_level, deps in [
        ("catalog", ["src/catalog/*", "src/search/*", "web/catalog/*"], ["/products", "/api/products"], 4, []),
        ("cart", ["src/cart/*", "web/cart/*"], ["/cart", "/api/cart"], 4, ["catalog"]),
        ("checkout", ["src/checkout/*", "src/payments/*", "web/checkout/*"], ["/checkout", "/api/checkout"], 5, ["cart"]),
        ("auth", ["src/auth/*", "web/auth/*"], ["/login", "/register", "/api/login", "/api/register"], 5, []),
        ("profile", ["src/profile/*"], ["/profile", "/api/profile"], 3, ["auth"]),
        ("ui-shell", ["web/layout/*", "web/styles/*"], ["/"], 3, []),
    ]:
        db.add(Component(project_id=p.id, name=name, file_globs=globs, routes=routes, criticality=crit_level, depends_on=deps))
    tests = []
    for spec in demo_tests():
        t = TestCase(project_id=p.id, application_id=app.id, origin="seed", **spec)
        db.add(t)
        tests.append(t)
    db.flush()
    db.add(
        TestSuite(
            project_id=p.id,
            name="Smoke",
            description="Fast critical-path checks",
            test_ids=[t.id for t in tests if "smoke" in t.tags],
        )
    )
    db.add(TestSuite(project_id=p.id, name="Full regression", description="Everything", test_ids=[t.id for t in tests]))
    _seed_history(db, p, app, tests, cfg.data_dir is not None)
    return p


def _seed_history(db: Session, p: Project, app: Application, tests: list[TestCase], _: bool) -> None:
    """12 historical executions (labelled 'seed'). Deterministic RNG so the demo is reproducible."""
    rng = random.Random(42)
    base = utcnow() - timedelta(days=12)
    by_name = {t.name: t for t in tests}
    flaky_cart = by_name["API: cart endpoint responds"]
    timing = by_name["UI: search lists products"]
    for i in range(12):
        ver = "v1.0.0"
        ex = Execution(
            project_id=p.id,
            application_id=app.id,
            status="passed",
            trigger="seed",
            created_at=base + timedelta(days=i),
            started_at=base + timedelta(days=i),
            finished_at=base + timedelta(days=i, minutes=2),
            event_log=[{"ts": 0, "level": "info", "msg": "seeded demo history (not a real run)"}],
        )
        db.add(ex)
        db.flush()
        counts: dict[str, int] = {}
        for t in tests:
            status, err, cat, attempts = "passed", None, None, 1
            dur = int(rng.gauss(900 if t.type == "browser" else 60, 80 if t.type == "browser" else 12))
            if t.id == flaky_cart.id and i in (1, 2, 4, 5, 7, 9, 10):
                status, err, cat, dur = "failed", "unexpected status 503", "http_status", 120
            if t.id == timing.id and i in (3, 8):
                status, err, cat, dur = "failed", "Timeout 8000ms exceeded waiting for selector", "timeout", 8200
            if t.name == "UI: add to cart confirms" and i == 6:
                status, attempts, cat = "passed", 2, "recovered_on_retry"
            counts[status] = counts.get(status, 0) + 1
            db.add(
                TestResult(
                    execution_id=ex.id,
                    test_id=t.id,
                    status=status,
                    attempts=attempts,
                    duration_ms=max(dur, 20),
                    error_message=err,
                    failure_category=cat,
                    version_label=ver,
                    started_at=ex.started_at,
                    finished_at=ex.finished_at,
                )
            )
        ex.summary = {"counts": counts, "total": len(tests), "seeded": True}
        ex.status = "failed" if counts.get("failed") else "passed"
    db.flush()
    recompute_for_tests(db, [t.id for t in tests])


def reset_demo_project(db: Session) -> Project:
    p = db.scalar(select(Project).where(Project.name == DEMO_PROJECT))
    if p:
        db.execute(delete(Project).where(Project.id == p.id))
        db.flush()
    return seed_demo(db)


def control(db: Session, app: Application, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
    """Call the demo app's control API. Only for synthetic apps and allowlisted control URLs."""
    if not app.is_synthetic or not app.control_url:
        raise PermissionError("application is not a synthetic demo target with a control API")
    url = app.control_url.rstrip("/") + path
    load_policy(db).check(url)
    try:
        r = httpx.request(method, url, json=body, timeout=5, follow_redirects=False)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, TargetNotAllowed) as exc:
        raise ConnectionError(f"demo app control API unreachable: {type(exc).__name__}") from exc
