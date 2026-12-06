"""Systemd unit renderer and service lifecycle helpers for ns8-okd."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from string import Template

from okd import DEFAULT_IMAGES
from okd.config import read_secrets, write_text_atomic

_SYSTEMD_TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates" / "systemd"
_NONROOT_UID = 1001
_NONROOT_GID = 1001


def _is_truthy(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return False
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _chown_safe(path: Path, uid: int = _NONROOT_UID, gid: int = _NONROOT_GID) -> None:
    """Apply ``os.chown`` on POSIX root hosts; no-op on Windows or non-root tests."""
    if hasattr(os, "chown"):
        try:
            os.chown(path, uid, gid)
        except (PermissionError, OSError):
            pass


def _chmod_safe(path: Path, mode: int) -> None:
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _resolve_images(env: dict[str, str]) -> dict[str, str]:
    return {
        "K3S_IMAGE": env.get("K3S_IMAGE") or env.get("IMAGE_K3S") or DEFAULT_IMAGES["k3s"],
        "ORIGIN_CONSOLE_IMAGE": (
            env.get("ORIGIN_CONSOLE_IMAGE")
            or env.get("IMAGE_CONSOLE")
            or DEFAULT_IMAGES["console"]
        ),
        "DEX_IMAGE": env.get("DEX_IMAGE") or env.get("IMAGE_DEX") or DEFAULT_IMAGES["dex"],
        "NFS_GANESHA_IMAGE": (
            env.get("NFS_GANESHA_IMAGE")
            or env.get("IMAGE_NFS_GANESHA")
            or DEFAULT_IMAGES["nfs"]
        ),
    }


def _render_template(template_name: str, mapping: dict[str, str]) -> str:
    tmpl_path = _SYSTEMD_TEMPLATES_DIR / template_name
    raw = tmpl_path.read_text(encoding="utf-8")
    rendered = Template(raw).safe_substitute(mapping)
    return rendered.replace("\r\n", "\n").replace("\r", "\n")


def _copy_if_different(src: Path, dst: Path) -> None:
    if src.resolve() != dst.resolve():
        shutil.copyfile(src, dst)


def _prepare_oidc_ca(
    state_path: Path,
    oidc_ca_source: str,
) -> tuple[str, str, str]:
    """Copy an explicit OIDC CA bundle for console & k3s when provided and present.

    Removes stale ``oidc-ca.crt`` files when ``oidc_ca_source`` is empty.
    Returns ``(k3s_ca_mount, console_ca_mount, console_ca_flag)``.
    """
    console_ca = state_path / "console" / "oidc-ca.crt"
    k3s_ca = state_path / "k3s" / "oidc-ca.crt"

    if not oidc_ca_source:
        for stale in (console_ca, k3s_ca):
            if stale.exists():
                stale.unlink()
        return "", "", ""
    src = Path(oidc_ca_source)
    if not src.is_file():
        return "", "", ""

    console_ca.parent.mkdir(parents=True, exist_ok=True)
    _copy_if_different(src, console_ca)
    _chmod_safe(console_ca, 0o644)
    _chown_safe(console_ca)

    k3s_ca.parent.mkdir(parents=True, exist_ok=True)
    _copy_if_different(src, k3s_ca)
    _chmod_safe(k3s_ca, 0o644)

    state_posix = state_path.as_posix()
    k3s_mount = f"-v {state_posix}/k3s/oidc-ca.crt:/etc/rancher/k3s/oidc-ca.crt:ro \\\n    "
    console_mount = (
        f"-v {state_posix}/console/oidc-ca.crt:/etc/console/oidc-ca.crt:ro,z \\\n    "
    )
    console_flag = " \\\n    --user-auth-oidc-ca-file=/etc/console/oidc-ca.crt"
    return k3s_mount, console_mount, console_flag


def render_unit_files(
    module_id: str,
    role: str,
    state_dir: Path,
    env: dict[str, str],
    systemd_dir: Path = Path("/etc/systemd/system"),
) -> list[Path]:
    """Render systemd service units for ``module_id`` (``server`` or ``agent``).

    - Always uses ``--pull=missing`` so service restarts never block on registry pulls.
    - Binds Console and Dex strictly to ``127.0.0.1`` via ``--network=host``.
    - Binds optional NFS-Ganesha to ``WG_IP`` via ``Bind_addr`` with ``--network=host``.
    - Prepares UID 1001 ownership for Dex data/config and Console OIDC secret.
    - Ensures pure LF (``\\n``) line endings.
    """
    mid = module_id.strip()
    if not mid:
        raise ValueError("module_id must not be empty")

    role_clean = role.strip().lower()
    if role_clean not in {"server", "agent"}:
        raise ValueError(f"Unsupported role {role!r}; expected 'server' or 'agent'")

    state_path = Path(state_dir)
    target_dir = Path(systemd_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    # Ensure host bind-mount dirs exist for k3s kubelet & CNI persistence
    (state_path / "kubelet").mkdir(parents=True, exist_ok=True)
    (state_path / "cni").mkdir(parents=True, exist_ok=True)

    images = _resolve_images(env)
    nfs_enabled = _is_truthy(env.get("OKD_NFS_ENABLED", env.get("NFS_ENABLED", "false")))

    k3s_ca_mount = ""
    console_ca_mount = ""
    console_ca_flag = ""

    if role_clean == "server":
        # Prepare UID 1001 directories & permissions for Dex
        dex_dir = state_path / "dex"
        dex_data_dir = dex_dir / "data"
        dex_data_dir.mkdir(parents=True, exist_ok=True)
        _chmod_safe(dex_dir, 0o750)
        _chown_safe(dex_dir)
        _chmod_safe(dex_data_dir, 0o700)
        _chown_safe(dex_data_dir)
        for child in dex_data_dir.iterdir():
            _chown_safe(child)
        dex_cfg_file = dex_dir / "config.yaml"
        if dex_cfg_file.is_file():
            _chmod_safe(dex_cfg_file, 0o600)
            _chown_safe(dex_cfg_file)

        # Prepare UID 1001 Console secret directory & OIDC client secret file
        console_dir = state_path / "console"
        console_dir.mkdir(parents=True, exist_ok=True)
        _chmod_safe(console_dir, 0o700)
        _chown_safe(console_dir)

        disk_secrets = read_secrets(state_path)
        dex_secret = env.get("DEX_CLIENT_SECRET") or disk_secrets.get("DEX_CLIENT_SECRET")
        if dex_secret:
            secret_file = console_dir / "oidc-client-secret"
            write_text_atomic(secret_file, dex_secret.strip(), mode=0o600)
            _chown_safe(secret_file)

        oidc_ca_source = str(env.get("OKD_OIDC_CA_FILE", "")).strip()
        k3s_ca_mount, console_ca_mount, console_ca_flag = _prepare_oidc_ca(
            state_path, oidc_ca_source
        )

    mapping: dict[str, str] = {
        "MODULE_ID": mid,
        "STATE_DIR": state_path.as_posix(),
        "OKD_HOST": str(env.get("OKD_HOST", "")).strip(),
        "WG_IP": str(env.get("WG_IP") or env.get("OKD_WG_IP") or "127.0.0.1").strip(),
        "TCP_PORT_CONSOLE": str(env.get("TCP_PORT_CONSOLE", "")).strip(),
        "TCP_PORT_DEX": str(env.get("TCP_PORT_DEX", "")).strip(),
        "TCP_PORT_INGRESS_HTTP": str(env.get("TCP_PORT_INGRESS_HTTP", "")).strip(),
        "TCP_PORT_NFS": str(env.get("TCP_PORT_NFS", "")).strip(),
        "K3S_OIDC_CA_MOUNT": k3s_ca_mount,
        "CONSOLE_OIDC_CA_MOUNT": console_ca_mount,
        "CONSOLE_OIDC_CA_FLAG": console_ca_flag,
        **images,
    }

    written: list[Path] = []

    if role_clean == "server":
        units_to_render: list[tuple[str, str]] = [
            ("k3s-server.service.tmpl", f"{mid}-k3s.service"),
            ("dex.service.tmpl", f"{mid}-dex.service"),
            ("console.service.tmpl", f"{mid}-console.service"),
        ]
        if nfs_enabled:
            units_to_render.append(("nfs.service.tmpl", f"{mid}-nfs.service"))
        else:
            stale_nfs = target_dir / f"{mid}-nfs.service"
            if stale_nfs.exists():
                stale_nfs.unlink()

        for tmpl_name, unit_name in units_to_render:
            unit_path = target_dir / unit_name
            write_text_atomic(unit_path, _render_template(tmpl_name, mapping), mode=0o644)
            written.append(unit_path)
    else:
        k3s_unit = target_dir / f"{mid}-k3s.service"
        write_text_atomic(
            k3s_unit,
            _render_template("k3s-agent.service.tmpl", mapping),
            mode=0o644,
        )
        written.append(k3s_unit)

        for suffix in ("dex", "console", "nfs"):
            stale = target_dir / f"{mid}-{suffix}.service"
            if stale.exists():
                stale.unlink()

    return written


def _run_systemctl(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["systemctl", *args],
        capture_output=True,
        text=True,
        check=check,
    )


def enable_and_restart_services(
    module_id: str,
    role: str,
    nfs_enabled: bool = False,
) -> None:
    """Reload systemd, enable, and restart all active units for ``module_id``."""
    mid = module_id.strip()
    if not mid:
        raise ValueError("module_id must not be empty")

    role_clean = role.strip().lower()
    if role_clean not in {"server", "agent"}:
        raise ValueError(f"Unsupported role {role!r}; expected 'server' or 'agent'")

    _run_systemctl("daemon-reload", check=True)

    if role_clean == "server":
        services = [f"{mid}-k3s.service", f"{mid}-dex.service", f"{mid}-console.service"]
        if nfs_enabled:
            services.append(f"{mid}-nfs.service")
        else:
            _run_systemctl("disable", "--now", f"{mid}-nfs.service", check=False)
    else:
        services = [f"{mid}-k3s.service"]

    for svc in services:
        _run_systemctl("enable", svc, check=True)
        _run_systemctl("restart", svc, check=True)


def stop_and_remove_services(
    module_id: str,
    systemd_dir: Path = Path("/etc/systemd/system"),
) -> list[str]:
    """Stop, disable, and delete all systemd unit files belonging to ``module_id``."""
    mid = module_id.strip()
    if not mid:
        raise ValueError("module_id must not be empty")

    target_dir = Path(systemd_dir)
    removed: list[str] = []

    for suffix in ("console", "dex", "nfs", "k3s"):
        unit_name = f"{mid}-{suffix}.service"
        unit_path = target_dir / unit_name
        _run_systemctl("disable", "--now", unit_name, check=False)
        if unit_path.exists():
            unit_path.unlink()
            removed.append(unit_name)

    _run_systemctl("daemon-reload", check=False)
    return removed
