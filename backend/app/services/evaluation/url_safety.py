import ipaddress
import socket
from urllib.parse import urlparse

import httpx


class UnsafeUrlError(ValueError):
    pass


def _validate_ip(ip_str: str) -> None:
    ip = ipaddress.ip_address(ip_str)
    if (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    ):
        raise UnsafeUrlError(f"Blocked non-public IP address: {ip_str}")


def validate_remote_url(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise UnsafeUrlError("Only http and https URLs are allowed")
    if not parsed.hostname:
        raise UnsafeUrlError("URL must include a hostname")
    try:
        addr_info = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise UnsafeUrlError(f"DNS resolution failed for {parsed.hostname}") from exc
    for entry in addr_info:
        ip_str = entry[4][0]
        _validate_ip(ip_str)
    return url


async def download_remote_file(url: str, *, max_bytes: int, timeout: float) -> tuple[bytes, str]:
    validate_remote_url(url)
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=False) as client:
        resp = await client.get(url)
        if resp.is_redirect:
            loc = resp.headers.get("location", "")
            validate_remote_url(loc)
            resp = await client.get(loc)
        resp.raise_for_status()
        content = resp.content
        if len(content) > max_bytes:
            raise UnsafeUrlError(f"Remote file exceeds max allowed size of {max_bytes} bytes")
        ctype = resp.headers.get("content-type", "application/octet-stream").split(";")[0].strip()
        return content, ctype
