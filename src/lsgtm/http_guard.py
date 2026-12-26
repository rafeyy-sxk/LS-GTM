from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

BLOCKED_HOSTS = {
    "localhost",
    "metadata.google.internal",
    "metadata.google.com",
}


class UnsafeURLError(ValueError):
    pass


def _is_blocked_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return True
    return bool(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
    )


def assert_public_http_url(url: str) -> str:
    parsed = urlsplit(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise UnsafeURLError("Only public HTTP or HTTPS URLs are allowed.")
    if parsed.username or parsed.password:
        raise UnsafeURLError("URLs with credentials are not allowed.")
    host = (parsed.hostname or "").strip().lower()
    if not host or host in BLOCKED_HOSTS or host.endswith(".local"):
        raise UnsafeURLError("That host is not allowed.")
    if host == "169.254.169.254":
        raise UnsafeURLError("That host is not allowed.")
    try:
        ipaddress.ip_address(host)
        if _is_blocked_ip(host):
            raise UnsafeURLError("Private or local addresses are not allowed.")
        return url.strip()
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as error:
        raise UnsafeURLError("The host could not be resolved.") from error
    if not infos:
        raise UnsafeURLError("The host could not be resolved.")
    for info in infos:
        sockaddr = info[4]
        if sockaddr and _is_blocked_ip(str(sockaddr[0])):
            raise UnsafeURLError("The host resolved to a private or local address.")
    return url.strip()


class _SafeRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        assert_public_http_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_public_text(url: str, *, timeout: int = 8, max_bytes: int = 200_000) -> str:
    safe_url = assert_public_http_url(url)
    request = Request(
        safe_url,
        headers={"User-Agent": "LS-GTM/0.2 (+https://github.com/rafeyy-sxk/LS-GTM)", "Accept": "text/html,application/json"},
    )
    opener = build_opener(_SafeRedirectHandler)
    with opener.open(request, timeout=timeout) as response:
        raw = response.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raw = raw[:max_bytes]
    return raw.decode("utf-8", errors="replace")
