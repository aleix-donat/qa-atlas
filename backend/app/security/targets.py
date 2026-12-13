"""Target allowlist and SSRF defence.

Every URL that QA Atlas (or a browser it controls) may contact passes through TargetPolicy.
Rules, in order:
  1. scheme must be http/https, no embedded credentials;
  2. host[:port] must match an explicit allowlist entry;
  3. cloud metadata endpoints are blocked unconditionally, even if allowlisted;
  4. every resolved IP must be public unless the entry is explicitly marked allow_private
     (only used for the local demo environment).
Known limitation: DNS rebinding between check and connect is mitigated for browsers by
re-checking every request, but not eliminated (see SECURITY.md).
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

METADATA_HOSTS = {"metadata.google.internal", "metadata", "instance-data"}
METADATA_IPS = {
    ipaddress.ip_address("169.254.169.254"),
    ipaddress.ip_address("fd00:ec2::254"),
    ipaddress.ip_address("100.100.100.200"),
}


class TargetNotAllowed(Exception):
    def __init__(self, reason: str, url: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        self.url = url


@dataclass(frozen=True)
class AllowedEntry:
    host: str
    port: int | None = None
    allow_private: bool = False


Resolver = Callable[[str], list[str]]


def default_resolver(host: str) -> list[str]:
    try:
        return sorted({str(info[4][0]) for info in socket.getaddrinfo(host, None)})
    except socket.gaierror as exc:
        raise TargetNotAllowed(f"cannot resolve host: {host}") from exc


def _default_port(scheme: str) -> int:
    return 443 if scheme == "https" else 80


class TargetPolicy:
    def __init__(self, entries: list[AllowedEntry], resolver: Resolver = default_resolver) -> None:
        self.entries = entries
        self.resolver = resolver

    def check(self, url: str) -> str:
        """Return the normalized URL or raise TargetNotAllowed."""
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError as exc:
            raise TargetNotAllowed("malformed url", url) from exc
        if parts.scheme not in ("http", "https"):
            raise TargetNotAllowed(f"scheme not allowed: {parts.scheme or 'none'}", url)
        if parts.username or parts.password:
            raise TargetNotAllowed("credentials in url are not allowed", url)
        host = (parts.hostname or "").lower().rstrip(".")
        if not host:
            raise TargetNotAllowed("missing host", url)
        if host in METADATA_HOSTS:
            raise TargetNotAllowed("cloud metadata endpoints are always blocked", url)
        eff_port = port or _default_port(parts.scheme)
        entry = next((e for e in self.entries if e.host.lower() == host and (e.port is None or e.port == eff_port)), None)
        if entry is None:
            raise TargetNotAllowed(f"host not on allowlist: {host}:{eff_port}", url)
        ips = [host] if _is_ip(host) else self.resolver(host)
        for raw in ips:
            ip = ipaddress.ip_address(raw)
            if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            if ip in METADATA_IPS:
                raise TargetNotAllowed("cloud metadata endpoints are always blocked", url)
            if _is_private(ip) and not entry.allow_private:
                raise TargetNotAllowed(f"private/internal address blocked: {ip}", url)
        return parts.geturl()

    def is_allowed(self, url: str) -> bool:
        try:
            self.check(url)
            return True
        except TargetNotAllowed:
            return False


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def _is_private(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified
