"""Token authentication with role separation (viewer < engineer < admin).

User roles gate API actions. System-level execution limits live in settings/RuntimeSetting and
cannot be overridden by any role without an approved ChangeRequest.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request

from app.core.config import get_settings

ROLE_RANK = {"viewer": 1, "engineer": 2, "admin": 3}


@dataclass(frozen=True)
class Principal:
    role: str
    actor: str  # stable pseudonym, never the token itself

    def at_least(self, role: str) -> bool:
        return ROLE_RANK[self.role] >= ROLE_RANK[role]


def _parse_tokens() -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for part in get_settings().tokens.split(","):
        if ":" not in part:
            continue
        role, token = part.strip().split(":", 1)
        if role in ROLE_RANK and len(token) >= 8 and not token.startswith("CHANGE_ME"):  # refuse placeholders
            out.append((role, token))
    return out


def authenticate(header: str | None) -> Principal:
    if not header or not header.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    presented = header[7:].strip()
    match: Principal | None = None
    for role, token in _parse_tokens():  # constant-time compare against every token
        if hmac.compare_digest(presented.encode(), token.encode()):
            fp = hashlib.sha256(token.encode()).hexdigest()[:6]
            match = Principal(role=role, actor=f"{role}:{fp}")
    if match is None:
        raise HTTPException(401, "invalid token")
    return match


def current_principal(request: Request) -> Principal:
    p = authenticate(request.headers.get("authorization"))
    request.state.principal = p
    return p


def require(role: str):  # type: ignore[no-untyped-def]
    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if not p.at_least(role):
            raise HTTPException(403, f"requires role {role}")
        return p

    return dep
