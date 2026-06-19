"""
SSRF guard for outbound fetches (SECURITY H11).

link_reader / browser tools took an arbitrary URL with no validation and
followed redirects, so the agent could be steered into hitting cloud metadata
(169.254.169.254), loopback (the unauthenticated dashboard itself), or other
internal services. This module validates a URL's resolved IP(s) against
private / loopback / link-local / reserved ranges, and provides a redirect-safe
fetch that re-validates every hop.
"""
from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

_BLOCKED_PORTS = {0}
_METADATA_IPS = {"169.254.169.254", "fd00:ec2::254", "100.100.100.200"}


def _ip_is_blocked(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    if ip_str in _METADATA_IPS:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
        or ip.is_unspecified
    )


def is_safe_url(url: str) -> tuple[bool, str]:
    """Return (ok, reason). Rejects non-http(s) schemes and private/internal IPs."""
    try:
        p = urlparse(url)
    except Exception:
        return False, "unparseable URL"
    if p.scheme not in ("http", "https"):
        return False, f"scheme '{p.scheme}' not allowed (only http/https)"
    host = p.hostname
    if not host:
        return False, "no host"
    if p.port in _BLOCKED_PORTS:
        return False, "blocked port"
    try:
        infos = socket.getaddrinfo(host, p.port or (443 if p.scheme == "https" else 80))
    except Exception as e:
        return False, f"DNS resolution failed: {e}"
    for info in infos:
        ip_str = info[4][0]
        if _ip_is_blocked(ip_str):
            return False, f"resolves to blocked/internal address {ip_str}"
    return True, "ok"


def safe_get(url: str, *, headers: dict | None = None, timeout: int = 15, max_redirects: int = 5):
    """Redirect-safe httpx GET: validates the URL and every redirect hop.

    Returns an httpx.Response. Raises ValueError if any hop is unsafe.
    """
    import httpx

    current = url
    seen = 0
    while True:
        ok, reason = is_safe_url(current)
        if not ok:
            raise ValueError(f"blocked URL ({reason}): {current}")
        resp = httpx.get(
            current,
            follow_redirects=False,
            timeout=timeout,
            headers=headers or {"User-Agent": "Mozilla/5.0 (compatible; KovoBot/1.0)"},
        )
        if resp.is_redirect and resp.has_redirect_location:
            seen += 1
            if seen > max_redirects:
                raise ValueError("too many redirects")
            current = str(resp.next_request.url) if resp.next_request else resp.headers.get("location", "")
            continue
        return resp
