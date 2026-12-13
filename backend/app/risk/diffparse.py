"""Safe unified-diff parser. Pure string processing; never executes or applies anything."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

MAX_DIFF_BYTES = 1_000_000
MAX_FILES = 500
SENSITIVE = {
    "auth": re.compile(r"(?i)\b(password|passwd|token|session|login|jwt|oauth|credential|csrf)\b"),
    "money": re.compile(r"(?i)\b(price|payment|checkout|order|invoice|refund|total|currency|stripe)\b"),
    "data": re.compile(r"(?i)\b(select|insert|update|delete|migration|schema|transaction|commit)\b"),
    "validation": re.compile(r"(?i)\b(validate|validation|sanitize|regex|min_length|required)\b"),
    "error_handling": re.compile(r"(?i)\b(try|except|catch|raise|throw|timeout|retry)\b"),
}


@dataclass
class FileChange:
    path: str
    status: str = "modified"
    added: int = 0
    removed: int = 0
    sensitive: dict[str, int] = field(default_factory=dict)
    flagged: str | None = None

    @property
    def lines(self) -> int:
        return self.added + self.removed

    def as_dict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "status": self.status,
            "added": self.added,
            "removed": self.removed,
            "sensitive": self.sensitive,
            "flagged": self.flagged,
        }


class DiffTooLarge(ValueError):
    pass


def diff_sha256(diff: str) -> str:
    return hashlib.sha256(diff.encode("utf-8", "replace")).hexdigest()


def _safe_path(p: str) -> bool:
    return bool(p) and not p.startswith(("/", "\\")) and ".." not in p.split("/") and "\x00" not in p and len(p) < 300


def parse_diff(diff: str) -> list[FileChange]:
    if len(diff.encode("utf-8", "replace")) > MAX_DIFF_BYTES:
        raise DiffTooLarge("diff exceeds 1 MB limit")
    files: list[FileChange] = []
    cur: FileChange | None = None
    for line in diff.splitlines():
        if line.startswith("diff --git "):
            m = re.match(r"diff --git a/(.+?) b/(.+)$", line)
            if len(files) >= MAX_FILES:
                raise DiffTooLarge(f"more than {MAX_FILES} files")
            path = m.group(2) if m else line[11:]
            cur = FileChange(path=path)
            if not _safe_path(path):
                cur.flagged = "unsafe path ignored"
            files.append(cur)
        elif cur is None:
            continue
        elif line.startswith("new file mode"):
            cur.status = "added"
        elif line.startswith("deleted file mode"):
            cur.status = "deleted"
        elif line.startswith("rename to "):
            cur.status, cur.path = "renamed", line[10:]
        elif line.startswith("Binary files"):
            cur.flagged = "binary file"
        elif line.startswith("+") and not line.startswith("+++"):
            cur.added += 1
            _scan(cur, line[1:])
        elif line.startswith("-") and not line.startswith("---"):
            cur.removed += 1
            _scan(cur, line[1:])
    return [f for f in files if f.flagged != "unsafe path ignored"]


def _scan(fc: FileChange, text: str) -> None:
    for name, pat in SENSITIVE.items():
        if pat.search(text):
            fc.sensitive[name] = fc.sensitive.get(name, 0) + 1
