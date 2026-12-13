"""Optional: obtain a diff from a LOCAL git repository under an allowed root. No shell, strict ref syntax."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

REF = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/\-]{0,99}$")


class GitSourceError(ValueError):
    pass


def git_diff(repo: str, base: str, head: str, allowed_roots: list[Path]) -> str:
    repo_path = Path(repo).resolve()
    if not any(repo_path == r.resolve() or r.resolve() in repo_path.parents for r in allowed_roots):
        raise GitSourceError("repository path is outside the configured repo roots")
    if not (repo_path / ".git").exists():
        raise GitSourceError("not a git repository")
    for ref in (base, head):
        if not REF.match(ref) or ".." in ref:
            raise GitSourceError(f"invalid ref: {ref!r}")
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(repo_path),
            "-c",
            "core.fsmonitor=false",
            "diff",
            "--no-color",
            "--no-ext-diff",
            "--no-textconv",
            f"{base}...{head}",
            "--",
        ],
        capture_output=True,
        timeout=20,
        check=False,
        env={"PATH": __import__("os").environ.get("PATH", ""), "GIT_CONFIG_NOSYSTEM": "1"},
    )
    if proc.returncode != 0:
        raise GitSourceError("git diff failed: " + proc.stderr.decode("utf-8", "replace")[:200])
    return proc.stdout.decode("utf-8", "replace")
