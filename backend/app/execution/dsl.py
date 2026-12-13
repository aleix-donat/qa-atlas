"""Declarative test DSL. Tests are DATA (validated steps), never executable code.

This is the central safety decision for test generation: AI may propose steps, but only steps that
validate against this schema can ever run, and the runner interprets them with fixed semantics.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator

SAFE_PATH = re.compile(r"^/[A-Za-z0-9_\-./~%?=&:,@+]*$")
BAD_SELECTOR = re.compile(r"(?i)(javascript:|<script|\bevaluate\b|data:text/html)")
DESTRUCTIVE_WORDS = re.compile(r"(?i)\b(delete|remove|destroy|drop|purge|pay now|wire|transfer|unsubscribe|deactivate)\b")


def _check_selector(v: str) -> str:
    if not v or len(v) > 200 or BAD_SELECTOR.search(v):
        raise ValueError("selector is empty, too long or unsafe")
    return v


class _Step(BaseModel):
    model_config = {"extra": "forbid"}


class _SelStep(_Step):
    selector: str

    @field_validator("selector")
    @classmethod
    def _sel(cls, v: str) -> str:
        return _check_selector(v)


class Goto(_Step):
    action: Literal["goto"]
    path: str

    @field_validator("path")
    @classmethod
    def _p(cls, v: str) -> str:
        if not SAFE_PATH.match(v) or len(v) > 300 or "//" in v:
            raise ValueError("path must be a relative path starting with '/'")
        return v


class Click(_SelStep):
    action: Literal["click"]


class Fill(_SelStep):
    action: Literal["fill"]
    selector: str
    value: str = Field(max_length=500)


class Press(_SelStep):
    action: Literal["press"]
    selector: str
    key: str = Field(max_length=20)


class ExpectVisible(_SelStep):
    action: Literal["expect_visible"]


class ExpectHidden(_SelStep):
    action: Literal["expect_hidden"]


class ExpectText(_SelStep):
    action: Literal["expect_text"]
    selector: str
    text: str = Field(max_length=300)


class ExpectUrl(_Step):
    action: Literal["expect_url"]
    contains: str = Field(max_length=200)


class WaitMs(_Step):
    action: Literal["wait_ms"]
    ms: int = Field(ge=0, le=3000)


BrowserStep = Annotated[
    Goto | Click | Fill | Press | ExpectVisible | ExpectHidden | ExpectText | ExpectUrl | WaitMs, Field(discriminator="action")
]


class BrowserSpec(BaseModel):
    model_config = {"extra": "forbid"}
    steps: list[BrowserStep] = Field(min_length=1, max_length=40)


class JsonCheck(BaseModel):
    model_config = {"extra": "forbid"}
    path: str = Field(max_length=100, pattern=r"^[A-Za-z0-9_.\-\[\]]+$")
    equals: Any = None
    exists: bool | None = None
    type: Literal["string", "number", "boolean", "array", "object"] | None = None
    gt: float | None = None
    min_len: int | None = None


class ApiRequest(BaseModel):
    model_config = {"extra": "forbid"}
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD"] = "GET"
    path: str
    json_body: dict[str, Any] | None = Field(default=None, alias="json")
    expect_status: int | list[int] = 200
    expect_json: list[JsonCheck] = Field(default_factory=list)
    max_ms: int | None = Field(default=None, ge=50, le=60000)

    @field_validator("path")
    @classmethod
    def _p(cls, v: str) -> str:
        if not SAFE_PATH.match(v) or len(v) > 300 or "//" in v:
            raise ValueError("path must be a relative path starting with '/'")
        return v


class ApiSpec(BaseModel):
    model_config = {"extra": "forbid"}
    steps: list[ApiRequest] = Field(min_length=1, max_length=15)


def validate_spec(test_type: str, spec: dict[str, Any]) -> BrowserSpec | ApiSpec:
    if test_type == "browser":
        return BrowserSpec.model_validate(spec)
    if test_type == "api":
        return ApiSpec.model_validate(spec)
    raise ValueError(f"unknown test type: {test_type}")


def is_destructive(test_type: str, spec: BrowserSpec | ApiSpec) -> list[str]:
    """Reasons a spec would be destructive against a non-synthetic target."""
    reasons: list[str] = []
    for i, s in enumerate(spec.steps, 1):
        if isinstance(s, ApiRequest) and s.method in ("PUT", "PATCH", "DELETE"):
            reasons.append(f"step {i}: {s.method} {s.path} mutates remote state")
        elif isinstance(s, ApiRequest) and s.method == "POST":
            reasons.append(f"step {i}: POST {s.path} may create or change records")
        elif isinstance(s, Click) and DESTRUCTIVE_WORDS.search(s.selector):
            reasons.append(f"step {i}: click on potentially destructive control '{s.selector}'")
        elif isinstance(s, Fill | Press):
            reasons.append(f"step {i}: {s.action} enters data into the target")
    return reasons
