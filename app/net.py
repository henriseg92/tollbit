"""Outbound HTTP with SSRF protection.

Every request the platform makes on behalf of a user (publisher tool proxy,
`url.fetch`) goes through `safe_request`, which:
  - only allows http/https,
  - resolves the host and refuses anything that is not a public address
    (loopback, private, link-local / cloud metadata, Docker networks...),
  - follows redirects manually, re-checking every hop,
  - caps the response body size.
"""
import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import httpx

MAX_REDIRECTS = 5
MAX_BODY_BYTES = 2 * 1024 * 1024  # 2 MiB


class BlockedURL(Exception):
    """Raised when a URL points to a non-public destination."""


def is_public_host(host):
    """True only if every address `host` resolves to is globally routable."""
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except (socket.gaierror, UnicodeError):
        return False
    if not infos:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0].split("%", 1)[0])
        if getattr(ip, "ipv4_mapped", None):
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast:
            return False
    return True


def check_url(url):
    """Validate scheme + host of `url`; raises BlockedURL when not allowed."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise BlockedURL("invalid url (only absolute http/https urls are allowed)")
    if not is_public_host(parsed.hostname):
        raise BlockedURL("destination not allowed (private/internal host blocked)")
    return parsed


def safe_request(method, url, *, headers=None, content=None, timeout=15,
                 follow_redirects=False, max_bytes=MAX_BODY_BYTES):
    """Perform an HTTP request to a public destination only.

    Returns (response, body_bytes, final_url). The body is truncated to
    `max_bytes`. Raises BlockedURL or httpx errors.
    """
    current = url
    with httpx.Client(timeout=timeout, follow_redirects=False) as client:
        for _ in range(MAX_REDIRECTS + 1):
            check_url(current)
            with client.stream(method, current, headers=headers, content=content) as resp:
                if follow_redirects and resp.is_redirect and resp.headers.get("location"):
                    current = urljoin(current, resp.headers["location"])
                    # a redirect turns the request into a plain GET
                    method, content = "GET", None
                    continue
                chunks, size = [], 0
                for chunk in resp.iter_bytes():
                    chunks.append(chunk)
                    size += len(chunk)
                    if size >= max_bytes:
                        break
                return resp, b"".join(chunks)[:max_bytes], current
    raise BlockedURL("too many redirects")
