import ipaddress
import socket
from urllib.parse import urlparse

from app.core.config import get_settings
from app.core.errors import AppError

BLOCKED_NETWORKS = [
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
]

METADATA_HOSTS = {"169.254.169.254", "metadata.google.internal"}


def _is_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return any(ip in network for network in BLOCKED_NETWORKS) or ip.is_multicast or ip.is_reserved


def validate_endpoint_url(url: str, *, allow_private_override: bool | None = None) -> None:
    settings = get_settings()
    parsed = urlparse(url)
    if parsed.scheme not in {"https", "http"}:
        raise AppError("invalid_endpoint", "Endpoint URL must use http or https", 400)
    if settings.environment != "development" and parsed.scheme != "https":
        raise AppError("tls_required", "Endpoints must use TLS outside development", 400)
    host = (parsed.hostname or "").lower()
    if not host or host in METADATA_HOSTS:
        raise AppError("ssrf_blocked", "Endpoint host is not allowed", 400)
    if parsed.username or parsed.password:
        raise AppError("invalid_endpoint", "Credentials in the URL are not allowed", 400)
    allow_private = (
        settings.allow_private_allowlisted_hosts if allow_private_override is None else allow_private_override
    )
    allowlisted = host in settings.allowed_hosts
    if not allowlisted:
        raise AppError(
            "host_not_allowlisted",
            "Endpoint host is not on the team allowlist",
            400,
            {"host": host},
        )
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
    except socket.gaierror as exc:
        raise AppError("dns_failed", "Endpoint host could not be resolved", 400) from exc
    for info in infos:
        raw_ip = info[4][0]
        try:
            ip = ipaddress.ip_address(raw_ip)
        except ValueError:
            continue
        if _is_blocked(ip) and not (allow_private and allowlisted and str(ip) not in METADATA_HOSTS):
            raise AppError("ssrf_blocked", "Endpoint resolves to a blocked address", 400)
        if str(ip) in METADATA_HOSTS or ip in ipaddress.ip_network("169.254.169.254/32"):
            raise AppError("ssrf_blocked", "Metadata addresses are blocked", 400)
