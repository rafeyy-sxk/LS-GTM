from __future__ import annotations

from typing import Callable

DNSLookup = Callable[[str], list[str]]
MXLookup = Callable[[str], list[str]]


def lookup_txt(name: str) -> list[str]:
    """Resolve TXT records with dnspython. Missing resolver data returns []."""
    clean = name.strip().rstrip(".")
    if not clean:
        return []
    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        return []
    try:
        answers = dns.resolver.resolve(clean, "TXT", lifetime=5)
    except (
        dns.resolver.NXDOMAIN,
        dns.resolver.NoAnswer,
        dns.resolver.NoNameservers,
        dns.exception.Timeout,
        dns.exception.DNSException,
    ):
        return []
    records: list[str] = []
    for answer in answers:
        parts = getattr(answer, "strings", None)
        if parts:
            records.append(b"".join(parts).decode("utf-8", errors="replace"))
        else:
            records.append(str(answer).strip('"'))
    return records


def lookup_mx(domain: str) -> list[str]:
    clean = domain.strip().rstrip(".").lower()
    if not clean:
        return []
    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        return []
    try:
        answers = dns.resolver.resolve(clean, "MX", lifetime=5)
    except (
        dns.resolver.NXDOMAIN,
        dns.resolver.NoAnswer,
        dns.resolver.NoNameservers,
        dns.exception.Timeout,
        dns.exception.DNSException,
    ):
        return []
    hosts: list[str] = []
    for answer in answers:
        exchange = str(getattr(answer, "exchange", "")).rstrip(".").lower()
        if exchange:
            hosts.append(exchange)
    return hosts


def lookup_a(name: str) -> list[str]:
    clean = name.strip().rstrip(".")
    if not clean:
        return []
    try:
        import dns.exception
        import dns.resolver
    except ImportError:
        return []
    try:
        answers = dns.resolver.resolve(clean, "A", lifetime=5)
    except (
        dns.resolver.NXDOMAIN,
        dns.resolver.NoAnswer,
        dns.resolver.NoNameservers,
        dns.exception.Timeout,
        dns.exception.DNSException,
    ):
        return []
    return [str(answer) for answer in answers]


def reverse_ipv4(ip: str) -> str:
    parts = ip.split(".")
    if len(parts) != 4:
        return ""
    return ".".join(reversed(parts))
