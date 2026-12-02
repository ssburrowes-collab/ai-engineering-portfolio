"""SSRF-safe HTTP fetcher and HTML-to-text cleaner."""

from __future__ import annotations

import html
import ipaddress
import re
import socket
from urllib.parse import urljoin, urlparse

import httpx

MAX_FETCH_BYTES = 500 * 1024
MAX_CONTENT_CHARS = 4000
MAX_REDIRECTS = 5
DEFAULT_TIMEOUT_S = 8.0

_SCRIPT_STYLE_RE = re.compile(r"<(script|style|noscript)[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


class SSRFError(ValueError):
    """Raised when a URL fails SSRF safety checks."""


class FetchError(RuntimeError):
    """Raised when fetching a remote URL fails."""


def _is_unsafe_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_safe_url(url: str, *, resolve_dns: bool = True) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise SSRFError(f"Unsupported URL scheme: {parsed.scheme!r}")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise SSRFError("URL is missing a hostname.")
    if (
        host in ("localhost", "localhost.localdomain")
        or host.endswith(".localhost")
        or host.endswith(".local")
        or host.endswith(".internal")
    ):
        raise SSRFError(f"Blocked local hostname: {host}")

    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        ip_obj = None
    if ip_obj is not None:
        if _is_unsafe_ip(host):
            raise SSRFError(f"Blocked non-public IP address: {host}")
        return url.strip()

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        except socket.gaierror as exc:
            raise SSRFError(f"DNS resolution failed for {host}: {exc}") from exc
        for info in infos:
            addr = info[4][0]
            if _is_unsafe_ip(addr):
                raise SSRFError(f"Hostname {host} resolved to blocked IP {addr}")

    return url.strip()


def html_to_text(raw_html: str) -> str:
    cleaned = _SCRIPT_STYLE_RE.sub(" ", raw_html)
    cleaned = _TAG_RE.sub(" ", cleaned)
    cleaned = html.unescape(cleaned)
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    return re.sub(r"\s+([.,!?;:])", r"\1", cleaned)


def fetch_url_text(
    url: str,
    *,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    max_bytes: int = MAX_FETCH_BYTES,
    max_chars: int = MAX_CONTENT_CHARS,
    resolve_dns: bool = True,
    transport: httpx.BaseTransport | None = None,
) -> str:
    current_url = validate_safe_url(url, resolve_dns=resolve_dns)
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        )
    }
    try:
        with httpx.Client(
            timeout=timeout_s,
            follow_redirects=False,
            transport=transport,
        ) as client:
            for _ in range(MAX_REDIRECTS + 1):
                with client.stream("GET", current_url, headers=headers) as resp:
                    if resp.status_code in (301, 302, 303, 307, 308):
                        location = resp.headers.get("location")
                        if not location:
                            raise FetchError(f"Redirect without Location header from {current_url}")
                        next_url = urljoin(current_url, location)
                        current_url = validate_safe_url(next_url, resolve_dns=resolve_dns)
                        continue
                    resp.raise_for_status()
                    chunks: list[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            chunks.append(chunk[: max(0, max_bytes - (total - len(chunk)))])
                            break
                        chunks.append(chunk)
                    raw = b"".join(chunks).decode("utf-8", errors="ignore")
                    return html_to_text(raw)[:max_chars]
            raise FetchError(f"Too many redirects fetching {url}")
    except SSRFError:
        raise
    except FetchError:
        raise
    except Exception as exc:
        raise FetchError(f"Failed to fetch {current_url}: {exc}") from exc
