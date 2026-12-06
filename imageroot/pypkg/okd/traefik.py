"""Traefik route payload builders, dynamic wildcard config, and hostname validation."""

from __future__ import annotations

import ipaddress
import os
import re
from pathlib import Path
from typing import Any

from okd.config import dump_yaml, write_text_atomic

try:
    import pwd as _pwd
except ImportError:  # pragma: no cover - Windows
    _pwd = None  # type: ignore[assignment]

_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")
_INSTANCE_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]*$")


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
    if not cleaned or not _INSTANCE_RE.match(cleaned):
        raise ValueError(f"Invalid module_id: {module_id!r}")
    return cleaned


def _normalize_traefik_instance(traefik_instance: str) -> str:
    cleaned = traefik_instance.strip()
    if cleaned.startswith("module/"):
        cleaned = cleaned[len("module/") :]
    if not cleaned or not _INSTANCE_RE.match(cleaned):
        raise ValueError(f"Invalid traefik_instance: {traefik_instance!r}")
    return cleaned


def route_instance_names(module_id: str) -> list[str]:
    """Return the NS8 Traefik ``set-route`` instance identifiers owned by this module."""
    mid = _validate_module_id(module_id)
    return [f"{mid}-console", f"{mid}-dex"]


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
    lets_encrypt: bool = False,
    http2https: bool = True,
) -> dict[str, object]:
    """Build the NS8 Traefik ``set-route`` payload for Dex OIDC under ``/dex``.

    ``lets_encrypt`` is always forced to ``False`` because the console route
    owns the ACME certificate for ``host``.
    """
    mid = _validate_module_id(module_id)
    normalized_host = _normalize_host(host)
    port = _validate_port(dex_port)
    _ = lets_encrypt

    return {
        "instance": f"{mid}-dex",
        "url": f"http://127.0.0.1:{port}",
        "host": normalized_host,
        "path": "/dex",
        "strip_prefix": False,
        "lets_encrypt": False,
        "http2https": bool(http2https),
    }


def build_apps_dynamic_config(
    module_id: str,
    apps_domain: str,
    ingress_http_port: int,
    http2https: bool,
) -> str:
    """Build a Traefik v3 dynamic YAML config for ``*.<apps_domain>``.

    NS8 Traefik's ``set-route`` action only supports literal FQDNs and paths,
    so the wildcard apps router is provisioned as a managed dynamic YAML file
    under ``/home/<traefik_instance>/.config/state/configs/<module_id>-apps.yml``.
    """
    mid = _validate_module_id(module_id)
    normalized_domain = _normalize_host(apps_domain)
    port = _validate_port(ingress_http_port)
    escaped_domain = normalized_domain.replace(".", r"\.")
    rule = f"HostRegexp(`^.+\\.{escaped_domain}$`)"
    service_name = f"{mid}-apps"

    http_router: dict[str, Any] = {
        "entryPoints": ["http"],
        "rule": rule,
        "service": service_name,
    }
    if http2https:
        http_router["middlewares"] = ["http2https-redirectscheme"]

    https_router: dict[str, Any] = {
        "entryPoints": ["https"],
        "rule": rule,
        "service": service_name,
        "tls": {},
    }

    doc: dict[str, Any] = {
        "http": {
            "routers": {
                f"{mid}-apps-http": http_router,
                f"{mid}-apps-https": https_router,
            },
            "services": {
                service_name: {
                    "loadBalancer": {
                        "servers": [
                            {"url": f"http://127.0.0.1:{port}"},
                        ],
                    },
                },
            },
        },
    }
    return dump_yaml(doc)


def _apps_config_path(traefik_instance: str, module_id: str, base_dir: Path) -> Path:
    inst = _normalize_traefik_instance(traefik_instance)
    mid = _validate_module_id(module_id)
    return Path(base_dir) / inst / ".config" / "state" / "configs" / f"{mid}-apps.yml"


def write_apps_dynamic_config(
    traefik_instance: str,
    module_id: str,
    apps_domain: str,
    ingress_http_port: int,
    http2https: bool,
    base_dir: Path = Path("/home"),
) -> Path:
    """Atomically write the Traefik v3 wildcard apps dynamic YAML config."""
    inst = _normalize_traefik_instance(traefik_instance)
    target = _apps_config_path(inst, module_id, base_dir)
    content = build_apps_dynamic_config(
        module_id=module_id,
        apps_domain=apps_domain,
        ingress_http_port=ingress_http_port,
        http2https=http2https,
    )
    write_text_atomic(target, content, mode=0o644)

    if _pwd is not None and hasattr(os, "chown"):
        try:
            pw = _pwd.getpwnam(inst)
            os.chown(target, pw.pw_uid, pw.pw_gid)
        except (KeyError, PermissionError, OSError):
            pass

    return target


def remove_apps_dynamic_config(
    traefik_instance: str,
    module_id: str,
    base_dir: Path = Path("/home"),
) -> bool:
    """Remove the managed Traefik v3 wildcard apps YAML file if present."""
    target = _apps_config_path(traefik_instance, module_id, base_dir)
    if target.exists():
        target.unlink()
        return True
    return False
