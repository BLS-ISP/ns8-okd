"""Traefik route payload builders and hostname validation for ns8-okd."""

from __future__ import annotations

import ipaddress
import re

_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


def validate_hostname(host: str) -> str | None:
    """Validate an FQDN hostname for NS8 Traefik routing.

    Returns ``None`` if valid, or a machine-readable error code string if invalid:
    - ``"empty"``: blank or whitespace-only input
    - ``"wildcard_not_allowed"``: contains ``*``
    - ``"scheme_not_allowed"``: includes URL scheme or path separator
    - ``"too_long"``: exceeds 253 characters
    - ``"ip_not_allowed"``: raw IPv4/IPv6 literal instead of FQDN
    - ``"invalid_hostname"``: fails RFC 1123 FQDN label rules (requires >= 2 labels)
    """
    if not isinstance(host, str):
        return "invalid_hostname"

    cleaned = host.strip().lower()
    if not cleaned:
        return "empty"

    if "*" in cleaned:
        return "wildcard_not_allowed"

    if "://" in cleaned or "/" in cleaned or ":" in cleaned or " " in cleaned:
        return "scheme_not_allowed"

    # Strip single trailing dot if present for validation check, but reject double dots
    if cleaned.endswith("."):
        cleaned = cleaned[:-1]

    if not cleaned or len(cleaned) > 253:
        return "too_long" if len(cleaned) > 253 else "empty"

    try:
        ipaddress.ip_address(cleaned)
        return "ip_not_allowed"
    except ValueError:
        pass

    labels = cleaned.split(".")
    if len(labels) < 2:
        return "invalid_hostname"

    for label in labels:
        if not _LABEL_RE.match(label):
            return "invalid_hostname"

    # TLD must not be all-numeric (RFC 3696)
    if labels[-1].isdigit():
        return "invalid_hostname"

    return None


def _normalize_host(host: str) -> str:
    cleaned = host.strip().lower().rstrip(".")
    err = validate_hostname(cleaned)
    if err is not None:
        raise ValueError(f"Invalid hostname {host!r}: {err}")
    return cleaned


def _validate_port(port: int) -> int:
    port_int = int(port)
    if not (1 <= port_int <= 65535):
        raise ValueError(f"TCP port out of range: {port}")
    return port_int


def _validate_module_id(module_id: str) -> str:
    cleaned = module_id.strip()
    if not cleaned:
        raise ValueError("module_id must not be empty")
    return cleaned


def route_instance_names(module_id: str) -> list[str]:
    """Return the NS8 Traefik route instance identifiers owned by this module."""
    mid = _validate_module_id(module_id)
    return [f"{mid}-console", f"{mid}-dex", f"{mid}-apps"]


def build_console_route(
    module_id: str,
    host: str,
    console_port: int,
    lets_encrypt: bool,
    http2https: bool,
) -> dict[str, object]:
    """Build the NS8 Traefik ``set-route`` payload for the OKD Web Console."""
    mid = _validate_module_id(module_id)
    normalized_host = _normalize_host(host)
    port = _validate_port(console_port)

    return {
        "instance": f"{mid}-console",
        "url": f"http://127.0.0.1:{port}",
        "host": normalized_host,
        "lets_encrypt": bool(lets_encrypt),
        "http2https": bool(http2https),
    }


def build_dex_route(
    module_id: str,
    host: str,
    dex_port: int,
    lets_encrypt: bool,
    http2https: bool,
) -> dict[str, object]:
    """Build the NS8 Traefik ``set-route`` payload for Dex OIDC under ``/dex``."""
    mid = _validate_module_id(module_id)
    normalized_host = _normalize_host(host)
    port = _validate_port(dex_port)

    return {
        "instance": f"{mid}-dex",
        "url": f"http://127.0.0.1:{port}",
        "host": normalized_host,
        "path": "/dex",
        "strip_prefix": False,
        "lets_encrypt": bool(lets_encrypt),
        "http2https": bool(http2https),
    }


def build_apps_wildcard_route(
    module_id: str,
    apps_domain: str,
    ingress_port: int,
    http2https: bool,
) -> dict[str, object]:
    """Build the NS8 Traefik wildcard route for ``*.<apps_domain>``.

    NS8 Traefik Let's Encrypt (HTTP-01) does not support wildcard certificates,
    so ``lets_encrypt`` is always forced to ``False``.
    """
    mid = _validate_module_id(module_id)
    normalized_domain = _normalize_host(apps_domain)
    port = _validate_port(ingress_port)
    escaped_domain = normalized_domain.replace(".", r"\.")

    return {
        "instance": f"{mid}-apps",
        "url": f"http://127.0.0.1:{port}",
        "rule": f"HostRegexp(`^.+\\.{escaped_domain}$`)",
        "lets_encrypt": False,
        "http2https": bool(http2https),
    }
