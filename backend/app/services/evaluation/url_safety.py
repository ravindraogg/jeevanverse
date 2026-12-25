import ipaddress
import socket
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx


class UnsafeUrlError(ValueError):
    pass


_ALLOWED_REMOTE_TYPES = {"application/pdf", "image/jpeg", "image/png"}
_GENERIC_REMOTE_TYPES = {"application/octet-stream", "binary/octet-stream"}
_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def _validate_ip(ip_str: str) -> None:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError as exc:
        raise UnsafeUrlError("Invalid IP address in DNS resolution") from exc
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    if (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or (isinstance(ip, ipaddress.IPv4Address) and ip in _CGNAT)
    ):
        raise UnsafeUrlError("Blocked non-public IP address")


def _parse_url(url: str) -> tuple[str, str, int, str]:
    raw = (url or "").strip()
    if not raw or len(raw) > 2048:
        raise UnsafeUrlError("URL is empty or too long")
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError as exc:
        raise UnsafeUrlError("Malformed URL") from exc
    if parsed.scheme.lower() not in {"http", "https"}:
        raise UnsafeUrlError("Only http and https URLs are allowed")
    if parsed.username is not None or parsed.password is not None:
        raise UnsafeUrlError("URLs with embedded credentials are not allowed")
    hostname = parsed.hostname
    if not hostname:
        raise UnsafeUrlError("URL must include a hostname")
    effective_port = port or (443 if parsed.scheme.lower() == "https" else 80)
    if effective_port < 1 or effective_port > 65535:
        raise UnsafeUrlError("URL port is invalid")
    return parsed.scheme.lower(), hostname, effective_port, raw


def _resolve_public_ips(hostname: str, port: int) -> list[str]:
    try:
        addr_info = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise UnsafeUrlError(f"DNS resolution failed for {hostname}") from exc
    ips: list[str] = []
    for entry in addr_info:
        ip_str = entry[4][0]
        _validate_ip(ip_str)
        if ip_str not in ips:
            ips.append(ip_str)
    if not ips:
        raise UnsafeUrlError(f"DNS resolution returned no addresses for {hostname}")
    return ips


def validate_remote_url(url: str) -> str:
    _, hostname, port, raw = _parse_url(url)
    _resolve_public_ips(hostname, port)
    return raw


def _pinned_url(scheme: str, ip: str, port: int, parsed) -> str:
    ip_host = f"[{ip}]" if ":" in ip else ip
    default_port = 443 if scheme == "https" else 80
    netloc = ip_host if port == default_port else f"{ip_host}:{port}"
    return urlunsplit((scheme, netloc, parsed.path or "/", parsed.query, ""))


async def download_remote_file(
    url: str,
    *,
    max_bytes: int,
    timeout: float,
    max_redirects: int = 5,
    transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[bytes, str]:
    """Download a remote claim file with SSRF/DNS-rebinding/size protections.

    DNS is resolved once per hop and the connection is pinned to the validated
    public IP while preserving the original Host header and TLS SNI hostname.
    """
    current_url = validate_remote_url(url)
    timeouts = httpx.Timeout(
        timeout,
        connect=min(5.0, timeout),
        read=timeout,
        write=timeout,
        pool=min(5.0, timeout),
    )
    try:
        async with httpx.AsyncClient(
            timeout=timeouts,
            follow_redirects=False,
            transport=transport,
        ) as client:
            for hop in range(max_redirects + 1):
                scheme, hostname, port, _ = _parse_url(current_url)
                ips = _resolve_public_ips(hostname, port)
                parsed = urlsplit(current_url)
                pinned = _pinned_url(scheme, ips[0], port, parsed)
                host_header = hostname if parsed.port is None else f"{hostname}:{parsed.port}"
                headers = {
                    "Host": host_header,
                    "User-Agent": "JeevanVerse-Eval/1.0",
                    "Accept": "application/pdf,image/jpeg,image/png,application/octet-stream",
                }
                extensions = {"sni_hostname": hostname} if scheme == "https" else {}
                async with client.stream(
                    "GET",
                    pinned,
                    headers=headers,
                    extensions=extensions,
                ) as resp:
                    if resp.status_code in {301, 302, 303, 307, 308}:
                        if hop >= max_redirects:
                            raise UnsafeUrlError("Remote URL exceeded maximum redirects")
                        location = resp.headers.get("location")
                        if not location:
                            raise UnsafeUrlError("Redirect response is missing Location")
                        next_url = urljoin(current_url, location)
                        next_scheme = urlsplit(next_url).scheme.lower()
                        if scheme == "https" and next_scheme == "http":
                            raise UnsafeUrlError("HTTPS to HTTP redirect downgrade is not allowed")
                        validate_remote_url(next_url)
                        current_url = next_url
                        continue
                    if resp.status_code < 200 or resp.status_code >= 300:
                        raise UnsafeUrlError(f"Remote server returned HTTP {resp.status_code}")
                    raw_ctype = resp.headers.get("content-type", "")
                    ctype = raw_ctype.split(";")[0].strip().lower()
                    if ctype and ctype not in _ALLOWED_REMOTE_TYPES and ctype not in _GENERIC_REMOTE_TYPES:
                        raise UnsafeUrlError("Remote content type is not an accepted document type")
                    cl = resp.headers.get("content-length")
                    if cl:
                        try:
                            if int(cl) > max_bytes:
                                raise UnsafeUrlError("Remote file exceeds maximum allowed size")
                        except ValueError:
                            pass
                    chunks: list[bytes] = []
                    total = 0
                    async for chunk in resp.aiter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise UnsafeUrlError("Remote file exceeds maximum allowed size")
                        chunks.append(chunk)
                    data = b"".join(chunks)
                    if not data:
                        raise UnsafeUrlError("Remote file is empty")
                    return data, ctype or "application/octet-stream"
    except UnsafeUrlError:
        raise
    except httpx.TimeoutException as exc:
        raise UnsafeUrlError("Remote file download timed out") from exc
    except httpx.HTTPError as exc:
        raise UnsafeUrlError("Remote file download failed") from exc
    raise UnsafeUrlError("Remote URL exceeded maximum redirects")
