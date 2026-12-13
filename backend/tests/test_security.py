from __future__ import annotations

import pytest

from app.security.codecheck import check_python_draft
from app.security.redact import redact_headers, redact_text
from app.security.targets import AllowedEntry, TargetNotAllowed, TargetPolicy


def policy(entries: list[AllowedEntry], mapping: dict[str, list[str]] | None = None) -> TargetPolicy:
    mapping = mapping or {}
    return TargetPolicy(entries, resolver=lambda h: mapping.get(h, ["93.184.216.34"]))


@pytest.mark.parametrize(
    "url,reason",
    [
        ("ftp://example.com/x", "scheme"),
        ("file:///etc/passwd", "scheme"),
        ("javascript:alert(1)", "scheme"),
        ("http://user:pw@example.com/", "credentials"),
        ("http://evil.com/", "allowlist"),
        ("http://example.com:8080/", "allowlist"),
        ("http:///nohost", "host"),
    ],
)
def test_rejects_bad_urls(url: str, reason: str) -> None:
    with pytest.raises(TargetNotAllowed) as e:
        policy([AllowedEntry("example.com", 80)]).check(url)
    assert reason in e.value.reason


def test_metadata_blocked_even_if_allowlisted() -> None:
    p = policy(
        [
            AllowedEntry("169.254.169.254", None, True),
            AllowedEntry("metadata.google.internal", None, True),
            AllowedEntry("sneaky.example", None, True),
        ],
        {"sneaky.example": ["169.254.169.254"]},
    )
    for u in ("http://169.254.169.254/latest/meta-data", "http://metadata.google.internal/", "http://sneaky.example/"):
        with pytest.raises(TargetNotAllowed, match="metadata"):
            p.check(u)


def test_private_ip_blocked_unless_explicit() -> None:
    entries = [AllowedEntry("intranet.example", None, False)]
    with pytest.raises(TargetNotAllowed, match="private"):
        policy(entries, {"intranet.example": ["10.0.0.5"]}).check("http://intranet.example/")
    ok = policy([AllowedEntry("intranet.example", None, True)], {"intranet.example": ["10.0.0.5"]})
    assert ok.is_allowed("http://intranet.example/")


def test_dns_rebinding_style_mixed_answers_blocked() -> None:
    p = policy([AllowedEntry("mixed.example")], {"mixed.example": ["93.184.216.34", "127.0.0.1"]})
    with pytest.raises(TargetNotAllowed, match="private"):
        p.check("http://mixed.example/")


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "0.0.0.0", "[::ffff:127.0.0.1]", "192.168.1.1"])
def test_loopback_variants_blocked_when_allowlisted_without_private(host: str) -> None:
    bare = host.strip("[]")
    p = policy([AllowedEntry(bare)])
    with pytest.raises(TargetNotAllowed):
        p.check(f"http://{host}/")


def test_default_port_matching() -> None:
    p = policy([AllowedEntry("example.com", 443)])
    assert p.is_allowed("https://example.com/a")
    assert not p.is_allowed("http://example.com/a")


def test_redaction() -> None:
    assert "sk-ant-abcdefgh12345" not in redact_text("key sk-ant-abcdefgh12345 leaked")
    assert "hunter22" not in redact_text('{"password": "hunter22"}')
    assert "[REDACTED]" in redact_text("Authorization: Bearer abc.def.ghi")
    assert redact_headers({"Authorization": "x", "Accept": "y"}) == {"Authorization": "[REDACTED]", "Accept": "y"}
    assert "truncated" in redact_text("a" * 5000)


@pytest.mark.parametrize(
    "code",
    [
        "import os\nos.system('x')",
        "import subprocess",
        "eval('1')",
        "open('/etc/passwd')",
        "x = ().__class__",
        "from playwright.sync_api import Page\nPage.__subclasses__",
    ],
)
def test_codecheck_rejects_dangerous(code: str) -> None:
    assert check_python_draft(code)["ok"] is False


def test_codecheck_syntax_and_ok_and_url_allowlist() -> None:
    assert check_python_draft("def x(:")["syntax_ok"] is False
    good = "from playwright.sync_api import expect\ndef t(page):\n    expect(page).to_have_title('x')\n"
    assert check_python_draft(good)["ok"] is True
    bad = check_python_draft(
        "def t(page):\n    page.goto('http://evil.example/x')\n    assert True", allowed_hosts={"shop.local"}
    )
    assert not bad["ok"]


def test_placeholder_tokens_are_rejected(monkeypatch):
    from app.core.config import reset_settings_cache
    from app.security.auth import authenticate

    monkeypatch.setenv("QA_ATLAS_TOKENS", "admin:CHANGE_ME_ADMIN_TOKEN")
    reset_settings_cache()
    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        authenticate("Bearer CHANGE_ME_ADMIN_TOKEN")
    reset_settings_cache()
