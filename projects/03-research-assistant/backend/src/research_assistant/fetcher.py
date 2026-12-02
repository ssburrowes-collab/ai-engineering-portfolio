"""SSRF-safe HTTP fetcher and HTML-to-text cleaner."""

from __future__ import annotations

import html
import ipaddress
import re
import socket
from urllib.parse import urlparse

import httpx

MAX_FETCH_BYTES = 500 * 1024
MAX_CONTENT_CHARS = 4000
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
    return (
        ip.is_private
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
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise SSRFError("URL is missing a hostname.")
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        raise SSRFError(f"Blocked local hostname: {host}")

    try:
        if _is_unsafe_ip(host):
            raise SSRFError(f"Blocked non-public IP address: {host}")
        return url.strip()
    except ValueError:
        pass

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
) -> str:
    safe_url = validate_safe_url(url, resolve_dns=True)
    headers = {"User-Agent": "ResearchAssistantBot/0.1 (+https://github.com/portfolio)"}
    try:
        with httpx.Client(timeout=timeout_s, follow_redirects=True) as client:
            with client.stream("GET", safe_url, headers=headers) as resp:
                resp.raise_for_status()
                validate_safe_url(str(resp.url), resolve_dns=True)
                chunks: list[bytes] = []
                total = 0
                for chunk in resp.iter_bytes():
                    total += len(chunk)
                    if total > max_bytes:
                        chunks.append(chunk[: max(0, max_bytes - (total - len(chunk)))])
                        break
                    chunks.append(chunk)
                raw = b"".join(chunks).decode("utf-8", errors="ignore")
    except SSRFError:
        raise
    except Exception as exc:
        raise FetchError(f"Failed to fetch {safe_url}: {exc}") from exc

    text = html_to_text(raw)
    return text[:max_chars]
