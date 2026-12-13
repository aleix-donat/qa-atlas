"""Static safety validation for AI-generated test code drafts.

Generated code is NEVER executed. It is shown to reviewers as a draft. What actually runs is the
declarative step spec (see execution.dsl). This check exists so reviewers are warned about unsafe
drafts and so drafts that cannot parse are rejected before review.
"""

from __future__ import annotations

import ast
from typing import Any

ALLOWED_IMPORTS = {"playwright.sync_api", "re", "pytest", "httpx"}
FORBIDDEN_CALLS = {
    "eval",
    "exec",
    "compile",
    "open",
    "__import__",
    "getattr",
    "setattr",
    "delattr",
    "globals",
    "locals",
    "vars",
    "input",
    "breakpoint",
}
FORBIDDEN_NAMES = {"os", "sys", "subprocess", "socket", "shutil", "ctypes", "pathlib", "importlib"}


def check_python_draft(code: str, allowed_hosts: set[str] | None = None) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return {
            "ok": False,
            "syntax_ok": False,
            "issues": [{"severity": "error", "message": f"syntax error line {exc.lineno}: {exc.msg}"}],
        }
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name not in ALLOWED_IMPORTS:
                    issues.append({"severity": "error", "message": f"import not allowed: {a.name}"})
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "") not in ALLOWED_IMPORTS or node.level:
                issues.append({"severity": "error", "message": f"import not allowed: {node.module}"})
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
            issues.append({"severity": "error", "message": f"call not allowed: {node.func.id}()"})
        elif isinstance(node, ast.Name) and node.id in FORBIDDEN_NAMES:
            issues.append({"severity": "error", "message": f"name not allowed: {node.id}"})
        elif isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            issues.append({"severity": "error", "message": f"dunder attribute access: {node.attr}"})
        elif isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value.startswith(("http://", "https://")):
            from urllib.parse import urlsplit

            host = urlsplit(node.value).hostname or ""
            if allowed_hosts is not None and host not in allowed_hosts:
                issues.append({"severity": "error", "message": f"url host not on allowlist: {host}"})
    has_assert = any(
        (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr.startswith("to_"))
        or isinstance(n, ast.Assert)
        for n in ast.walk(tree)
    )
    if not has_assert:
        issues.append({"severity": "warning", "message": "draft contains no assertions"})
    return {"ok": not any(i["severity"] == "error" for i in issues), "syntax_ok": True, "issues": issues}
