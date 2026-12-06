"""Systemd unit renderer and service lifecycle helpers for ns8-okd."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path
from string import Template

from okd import DEFAULT_IMAGES
from okd.config import read_secrets, write_text_atomic
from okd.k8s import wait_for_api_ready

_SYSTEMD_TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates" / "systemd"
_NONROOT_UID = 1001
_NONROOT_GID = 1001
PODMAN_VOLUME_SUFFIXES: tuple[str, ...] = (
    "containerd",
    "kubelet",
    "local-path",
    "nfs-data",
)
_SYSTEM_CA_PATHS: tuple[Path, ...] = (
    Path("/etc/pki/tls/certs/ca-bundle.crt"),
    Path("/etc/ssl/certs/ca-certificates.crt"),
    Path("/etc/ssl/cert.pem"),
)


def podman_volume_names(module_id: str) -> list[str]:
    """Return the rootfull NS8 Podman volume names owned by ``module_id``."""
    mid = module_id.strip()
    if not mid:
        raise ValueError("module_id must not be empty")
    return [f"{mid}-{suffix}" for suffix in PODMAN_VOLUME_SUFFIXES]


def ensure_podman_volumes(module_id: str) -> list[str]:
    """Ensure all named Podman volumes for ``module_id`` exist (best-effort)."""
    ensured: list[str] = []
    for vol_name in podman_volume_names(module_id):
        try:
            check = subprocess.run(
                ["podman", "volume", "exists", vol_name],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if check.returncode == 0:
                ensured.append(vol_name)
                continue
            create = subprocess.run(
                ["podman", "volume", "create", vol_name],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if create.returncode == 0:
                ensured.append(vol_name)
        except (subprocess.SubprocessError, OSError):
            return ensured
    return ensured


def get_podman_volume_mountpoint(volume_name: str) -> Path | None:
    """Return the host mountpoint path for a Podman volume, or ``None`` if unavailable."""
    vol = volume_name.strip()
    if not vol:
        return None
    try:
        proc = subprocess.run(
            ["podman", "volume", "inspect", "-f", "{{.Mountpoint}}", vol],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return Path(proc.stdout.strip())
    except (subprocess.SubprocessError, OSError):
        pass
    return None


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


def _ensure_raw_key_file(path: Path, num_bytes: int) -> None:
    """Create a raw binary key file of exact length ``num_bytes`` if missing or wrong size.

    Used for ``origin-console`` 4.17 ``--cookie-encryption-key-file`` (32 bytes)
    and ``--cookie-authentication-key-file`` (64 bytes), which are read verbatim
    via ``os.ReadFile`` with no base64 decoding or trailing newline.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    if not (path.is_file() and path.stat().st_size == num_bytes):
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent)
        )
        tmp_path = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as fh:
                fh.write(os.urandom(num_bytes))
                fh.flush()
                os.fsync(fh.fileno())
            _chmod_safe(tmp_path, 0o600)
            os.replace(tmp_path, path)
        except BaseException:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise
    _chmod_safe(path, 0o600)
    _chown_safe(path)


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


def _build_combined_ca_bundle(
    extra_ca_path: Path,
    system_ca_paths: tuple[Path, ...] = _SYSTEM_CA_PATHS,
) -> str:
    """Combine host system root CAs with an extra Traefik self-signed certificate.

    Allows OIDC clients (origin-console & kube-apiserver) to trust BOTH public
    Let's Encrypt certificates and NS8 Traefik's self-signed fallback certificate
    simultaneously without ``x509`` failures during ACME provisioning.
    """
    extra_text = extra_ca_path.read_text(encoding="utf-8").strip()
    system_text = ""
    for candidate in system_ca_paths:
        if candidate.is_file():
            try:
                system_text = candidate.read_text(encoding="utf-8", errors="ignore").strip()
                if system_text:
                    break
            except OSError:
                continue

    if not system_text:
        return f"{extra_text}\n"
    if extra_text in system_text or system_text in extra_text:
        # Already combined (e.g. re-render pointing at existing combined bundle)
        return f"{extra_text}\n" if len(extra_text) >= len(system_text) else f"{system_text}\n"
    return f"{system_text}\n\n# NS8 Traefik certificate\n{extra_text}\n"


def _prepare_oidc_ca(
    state_path: Path,
    oidc_ca_source: str,
) -> tuple[str, str, str]:
    """Build combined OIDC CA bundles (system roots + Traefik cert) for console & k3s.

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

    bundle = _build_combined_ca_bundle(src)

    console_ca.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(console_ca, bundle, mode=0o644)
    _chown_safe(console_ca)

    k3s_ca.parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(k3s_ca, bundle, mode=0o644)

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

    # Ensure host bind-mount dirs exist for k3s CNI & node password persistence
    (state_path / "cni").mkdir(parents=True, exist_ok=True)
    (state_path / "node-password").mkdir(parents=True, exist_ok=True)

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

        # Prepare UID 1001 Console secret directory, OIDC secret & cookie keys
        console_dir = state_path / "console"
        console_dir.mkdir(parents=True, exist_ok=True)
        _chmod_safe(console_dir, 0o700)
        _chown_safe(console_dir)

        _ensure_raw_key_file(console_dir / "cookie-encryption-key", 32)
        _ensure_raw_key_file(console_dir / "cookie-authentication-key", 64)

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
        # Re-chown all console files so extract-image's chown -cR never locks out UID 1001
        for child in console_dir.iterdir():
            _chown_safe(child)

    mapping: dict[str, str] = {
        "MODULE_ID": mid,
        "STATE_DIR": state_path.as_posix(),
        "OKD_HOST": str(env.get("OKD_HOST", "")).strip(),
        "OKD_BIND_IP": str(env.get("OKD_BIND_IP") or "127.0.0.1").strip(),
        "OKD_TRAEFIK_WG_IP": str(env.get("OKD_TRAEFIK_WG_IP") or "127.0.0.1").strip(),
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


def _dump_service_diagnostics(unit_name: str) -> None:
    """Print systemd status, journalctl tail, and podman container logs to stderr."""
    container_name = (
        unit_name[: -len(".service")] if unit_name.endswith(".service") else unit_name
    )
    diagnostic_cmds = (
        ["systemctl", "status", unit_name, "--no-pager"],
        ["journalctl", "-u", unit_name, "-n", "40", "--no-pager"],
        ["podman", "logs", "--tail", "40", container_name],
    )
    for cmd in diagnostic_cmds:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            output = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
            if output:
                print(f"--- {' '.join(cmd)} ---\n{output}", file=sys.stderr)
        except (subprocess.SubprocessError, OSError):
            continue


def _run_systemctl(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = ["systemctl", *args]
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=False,
    )
    if check and proc.returncode != 0:
        if proc.stderr and proc.stderr.strip():
            print(f"systemctl error ({' '.join(cmd)}): {proc.stderr.strip()}", file=sys.stderr)
        for arg in args:
            if arg.endswith(".service"):
                _dump_service_diagnostics(arg)
                break
        raise subprocess.CalledProcessError(
            proc.returncode,
            cmd,
            output=proc.stdout,
            stderr=proc.stderr,
        )
    return proc


def enable_and_restart_services(
    module_id: str,
    role: str,
    nfs_enabled: bool = False,
    wait_api_timeout: int = 180,
) -> None:
    """Reload systemd, enable, and restart all active units for ``module_id``.

    For ``server`` role, starts ``k3s`` and ``dex`` first, waits for the k3s API
    with fail-fast crash detection, and then starts ``console`` (and optional
    ``nfs``). Dumps rich diagnostics to ``sys.stderr`` if any unit fails.
    """
    mid = module_id.strip()
    if not mid:
        raise ValueError("module_id must not be empty")

    role_clean = role.strip().lower()
    if role_clean not in {"server", "agent"}:
        raise ValueError(f"Unsupported role {role!r}; expected 'server' or 'agent'")

    _run_systemctl("daemon-reload", check=True)

    if role_clean == "server":
        if not nfs_enabled:
            _run_systemctl("disable", "--now", f"{mid}-nfs.service", check=False)

        for svc in (f"{mid}-k3s.service", f"{mid}-dex.service"):
            _run_systemctl("enable", svc, check=True)
            _run_systemctl("restart", svc, check=True)

        if wait_api_timeout > 0:
            if not wait_for_api_ready(mid, timeout_seconds=wait_api_timeout, poll_interval=2.0):
                _dump_service_diagnostics(f"{mid}-k3s.service")
                raise RuntimeError(
                    f"k3s API server for {mid} did not become ready within {wait_api_timeout}s"
                )

        post_ready_services = [f"{mid}-console.service"]
        if nfs_enabled:
            post_ready_services.append(f"{mid}-nfs.service")

        for svc in post_ready_services:
            _run_systemctl("enable", svc, check=True)
            _run_systemctl("restart", svc, check=True)
    else:
        svc = f"{mid}-k3s.service"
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
