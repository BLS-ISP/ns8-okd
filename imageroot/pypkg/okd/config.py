"""Configuration generators, atomic file writers, secrets storage, and manifest rendering."""

from __future__ import annotations

import json
import os
import secrets
import string
import tempfile
import uuid
from pathlib import Path
from string import Template
from typing import Any

try:
    import yaml as _yaml
except ImportError:  # pragma: no cover - fallback tested explicitly
    _yaml = None  # type: ignore[assignment]

try:
    import bcrypt as _bcrypt
except ImportError:  # pragma: no cover - fallback tested explicitly
    _bcrypt = None  # type: ignore[assignment]

_TEMPLATES_DIR = Path(__file__).resolve().parents[2] / "templates"
_SECRET_ALPHABET = string.ascii_letters + string.digits
_BCRYPT_ALPHABET = "./ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
_MASK32 = 0xFFFFFFFF

SECRETS_KEYS: tuple[str, ...] = (
    "K3S_TOKEN",
    "DEX_CLIENT_SECRET",
    "LOCAL_ADMIN_PASSWORD",
    "LOCAL_ADMIN_HASH",
)

# Cached Blowfish initial P-array (18 uint32) and S-boxes (4x256 uint32) from pi - 3
_PI_P_S_CACHE: tuple[list[int], list[list[int]]] | None = None


def get_state_dir(module_id: str) -> Path:
    """Return the persistent NS8 state directory for ``module_id``."""
    cleaned = module_id.strip()
    if not cleaned:
        raise ValueError("module_id must not be empty")
    return Path(f"/var/lib/nethserver/{cleaned}/state")


def generate_secret(length: int = 32) -> str:
    """Generate a cryptographically secure alphanumeric secret."""
    if length < 1:
        raise ValueError("Secret length must be >= 1")
    return "".join(secrets.choice(_SECRET_ALPHABET) for _ in range(length))


# ---------------------------------------------------------------------------
# Pure-Python OpenBSD $2b$ bcrypt fallback (zero external deps on NS8 host)
# ---------------------------------------------------------------------------


def _arctan_scaled(inv_x: int, scale: int) -> int:
    """Compute floor(scale * arctan(1 / inv_x)) using Taylor series."""
    term = scale // inv_x
    total = term
    x2 = inv_x * inv_x
    n = 3
    sign = -1
    while term:
        term //= x2
        delta = term // n
        if delta == 0:
            break
        total += sign * delta
        sign = -sign
        n += 2
    return total


def _init_blowfish_pi_tables() -> tuple[list[int], list[list[int]]]:
    """Compute Blowfish initial P (18 words) and S (4x256 words) from hex digits of pi - 3."""
    global _PI_P_S_CACHE
    if _PI_P_S_CACHE is not None:
        return _PI_P_S_CACHE

    total_words = 18 + 4 * 256  # 1042 32-bit words
    extra_bits = 64
    shift = total_words * 32 + extra_bits
    scale = 1 << shift
    pi_scaled = 16 * _arctan_scaled(5, scale) - 4 * _arctan_scaled(239, scale)
    frac = (pi_scaled - (3 << shift)) >> extra_bits

    words = [(frac >> (32 * (total_words - 1 - i))) & _MASK32 for i in range(total_words)]
    p_init = words[:18]
    s_init = [
        words[18 : 18 + 256],
        words[18 + 256 : 18 + 512],
        words[18 + 512 : 18 + 768],
        words[18 + 768 : 18 + 1024],
    ]
    _PI_P_S_CACHE = (p_init, s_init)
    return _PI_P_S_CACHE


def _bf_encipher(
    xl: int,
    xr: int,
    p: list[int],
    s0: list[int],
    s1: list[int],
    s2: list[int],
    s3: list[int],
) -> tuple[int, int]:
    xl ^= p[0]
    for i in range(0, 16, 2):
        f = (
            ((s0[(xl >> 24) & 0xFF] + s1[(xl >> 16) & 0xFF]) & _MASK32)
            ^ s2[(xl >> 8) & 0xFF]
        ) + s3[xl & 0xFF]
        xr ^= (f & _MASK32) ^ p[i + 1]
        f = (
            ((s0[(xr >> 24) & 0xFF] + s1[(xr >> 16) & 0xFF]) & _MASK32)
            ^ s2[(xr >> 8) & 0xFF]
        ) + s3[xr & 0xFF]
        xl ^= (f & _MASK32) ^ p[i + 2]
    xr ^= p[17]
    return xr, xl


def _bf_expand_key(
    p: list[int],
    s: list[list[int]],
    data: bytes,
    key: bytes,
) -> None:
    s0, s1, s2, s3 = s
    k_len = len(key)
    j = 0
    for i in range(18):
        word = 0
        for _ in range(4):
            word = ((word << 8) | key[j]) & _MASK32
            j += 1
            if j == k_len:
                j = 0
        p[i] ^= word

    d_len = len(data)
    d_idx = 0

    def next_word() -> int:
        nonlocal d_idx
        w = 0
        for _ in range(4):
            w = ((w << 8) | data[d_idx]) & _MASK32
            d_idx += 1
            if d_idx == d_len:
                d_idx = 0
        return w

    dl = 0
    dr = 0
    for i in range(0, 18, 2):
        dl ^= next_word()
        dr ^= next_word()
        dl, dr = _bf_encipher(dl, dr, p, s0, s1, s2, s3)
        p[i] = dl
        p[i + 1] = dr

    for box in s:
        for i in range(0, 256, 2):
            dl ^= next_word()
            dr ^= next_word()
            dl, dr = _bf_encipher(dl, dr, p, s0, s1, s2, s3)
            box[i] = dl
            box[i + 1] = dr


def _bf_expand_0state(p: list[int], s: list[list[int]], key: bytes) -> None:
    s0, s1, s2, s3 = s
    k_len = len(key)
    j = 0
    for i in range(18):
        word = 0
        for _ in range(4):
            word = ((word << 8) | key[j]) & _MASK32
            j += 1
            if j == k_len:
                j = 0
        p[i] ^= word

    dl = 0
    dr = 0
    for i in range(0, 18, 2):
        dl, dr = _bf_encipher(dl, dr, p, s0, s1, s2, s3)
        p[i] = dl
        p[i + 1] = dr

    for box in s:
        for i in range(0, 256, 2):
            dl, dr = _bf_encipher(dl, dr, p, s0, s1, s2, s3)
            box[i] = dl
            box[i + 1] = dr


def _bcrypt_b64_encode(data: bytes) -> str:
    out: list[str] = []
    i = 0
    n = len(data)
    while i < n:
        c1 = data[i]
        i += 1
        out.append(_BCRYPT_ALPHABET[(c1 >> 2) & 0x3F])
        c1 = (c1 & 0x03) << 4
        if i >= n:
            out.append(_BCRYPT_ALPHABET[c1 & 0x3F])
            break
        c2 = data[i]
        i += 1
        c1 |= (c2 >> 4) & 0x0F
        out.append(_BCRYPT_ALPHABET[c1 & 0x3F])
        c1 = (c2 & 0x0F) << 2
        if i >= n:
            out.append(_BCRYPT_ALPHABET[c1 & 0x3F])
            break
        c3 = data[i]
        i += 1
        c1 |= (c3 >> 6) & 0x03
        out.append(_BCRYPT_ALPHABET[c1 & 0x3F])
        out.append(_BCRYPT_ALPHABET[c3 & 0x3F])
    return "".join(out)


def _bcrypt_hash_pure_python(password_bytes: bytes, salt_bytes: bytes, rounds: int) -> str:
    """Compute a standard OpenBSD ``$2b$`` bcrypt hash in pure Python."""
    if not (4 <= rounds <= 31):
        raise ValueError("bcrypt rounds must be between 4 and 31")
    if len(salt_bytes) != 16:
        raise ValueError("bcrypt salt must be 16 bytes")

    key = password_bytes[:72] + b"\x00"
    p_init, s_init = _init_blowfish_pi_tables()
    p = p_init.copy()
    s = [box.copy() for box in s_init]

    _bf_expand_key(p, s, salt_bytes, key)
    iterations = 1 << rounds
    for _ in range(iterations):
        _bf_expand_0state(p, s, key)
        _bf_expand_0state(p, s, salt_bytes)

    magic = b"OrpheanBeholderScryDoubt"
    cdata = [int.from_bytes(magic[i : i + 4], "big") for i in range(0, 24, 4)]
    s0, s1, s2, s3 = s
    for _ in range(64):
        for idx in range(0, 6, 2):
            cdata[idx], cdata[idx + 1] = _bf_encipher(
                cdata[idx], cdata[idx + 1], p, s0, s1, s2, s3
            )

    cipher = b"".join(w.to_bytes(4, "big") for w in cdata)
    salt_b64 = _bcrypt_b64_encode(salt_bytes)
    hash_b64 = _bcrypt_b64_encode(cipher[:23])
    return f"$2b${rounds:02d}${salt_b64}{hash_b64}"


def hash_password_bcrypt(password: str, rounds: int = 10) -> str:
    """Hash ``password`` into a Dex-compatible ``$2b$`` bcrypt string.

    Uses the C ``bcrypt`` package when installed, and transparently falls back
    to an OpenBSD-compatible pure-Python ``$2b$`` implementation otherwise.
    """
    if not password:
        raise ValueError("Password must not be empty")
    if not (4 <= rounds <= 31):
        raise ValueError("bcrypt rounds must be between 4 and 31")

    pw_bytes = password.encode("utf-8")
    if _bcrypt is not None:
        hashed = _bcrypt.hashpw(pw_bytes[:72], _bcrypt.gensalt(rounds=rounds, prefix=b"2b"))
        return hashed.decode("ascii")

    salt = os.urandom(16)
    return _bcrypt_hash_pure_python(pw_bytes, salt, rounds)


# ---------------------------------------------------------------------------
# YAML helpers (PyYAML primary + deterministic stdlib fallback)
# ---------------------------------------------------------------------------


def _format_yaml_scalar(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    text = str(value)
    needs_quote = (
        text == ""
        or text.strip() != text
        or text.lower() in {"true", "false", "null", "~", "yes", "no", "on", "off"}
        or any(
            ch in text
            for ch in (
                ":",
                "#",
                "{",
                "}",
                "[",
                "]",
                ",",
                "&",
                "*",
                "!",
                "|",
                ">",
                "'",
                '"',
                "%",
                "@",
                "`",
                "\n",
            )
        )
        or text[0] in "-?0123456789."
    )
    if needs_quote:
        escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
        return f'"{escaped}"'
    return text


def _dump_yaml_fallback(data: Any, indent: int = 0) -> str:
    prefix = " " * indent
    if isinstance(data, dict):
        if not data:
            return "{}"
        lines: list[str] = []
        for key, val in data.items():
            key_str = _format_yaml_scalar(str(key))
            if isinstance(val, dict) and val:
                lines.append(f"{prefix}{key_str}:")
                lines.append(_dump_yaml_fallback(val, indent + 2))
            elif isinstance(val, list) and val:
                lines.append(f"{prefix}{key_str}:")
                lines.append(_dump_yaml_fallback(val, indent + 2))
            elif isinstance(val, dict):
                lines.append(f"{prefix}{key_str}: {{}}")
            elif isinstance(val, list):
                lines.append(f"{prefix}{key_str}: []")
            else:
                lines.append(f"{prefix}{key_str}: {_format_yaml_scalar(val)}")
        return "\n".join(lines)

    if isinstance(data, list):
        if not data:
            return "[]"
        lines = []
        for item in data:
            if isinstance(item, dict) and item:
                first = True
                for k, v in item.items():
                    k_str = _format_yaml_scalar(str(k))
                    lead = f"{prefix}- " if first else f"{prefix}  "
                    first = False
                    if isinstance(v, (dict, list)) and v:
                        lines.append(f"{lead}{k_str}:")
                        lines.append(_dump_yaml_fallback(v, indent + 4))
                    elif isinstance(v, dict):
                        lines.append(f"{lead}{k_str}: {{}}")
                    elif isinstance(v, list):
                        lines.append(f"{lead}{k_str}: []")
                    else:
                        lines.append(f"{lead}{k_str}: {_format_yaml_scalar(v)}")
            elif isinstance(item, list) and item:
                lines.append(f"{prefix}-")
                lines.append(_dump_yaml_fallback(item, indent + 2))
            else:
                lines.append(f"{prefix}- {_format_yaml_scalar(item)}")
        return "\n".join(lines)

    return _format_yaml_scalar(data)


def dump_yaml(data: dict[str, Any]) -> str:
    """Serialize a Python mapping to deterministic LF-only YAML."""
    if _yaml is not None:
        text = _yaml.safe_dump(
            data,
            sort_keys=False,
            default_flow_style=False,
            allow_unicode=True,
        )
    else:
        text = _dump_yaml_fallback(data)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.endswith("\n"):
        text += "\n"
    return text


def _parse_yaml_scalar(raw: str) -> Any:
    val = raw.strip()
    if not val or val in {"null", "~"}:
        return None
    if val == "{}":
        return {}
    if val == "[]":
        return []
    if val == "true":
        return True
    if val == "false":
        return False
    if (val.startswith('"') and val.endswith('"')) or (val.startswith("'") and val.endswith("'")):
        inner = val[1:-1]
        if val[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
        return inner
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        pass
    return val


def _load_yaml_fallback(text: str) -> Any:
    """Minimal indentation-based YAML loader supporting mappings, sequences, and scalars."""
    raw_lines = [
        line.rstrip()
        for line in text.replace("\r\n", "\n").split("\n")
        if line.strip() and not line.lstrip().startswith("#")
    ]
    if not raw_lines:
        return {}

    def parse_block(idx: int, min_indent: int) -> tuple[Any, int]:
        line = raw_lines[idx]
        indent = len(line) - len(line.lstrip(" "))
        stripped = line[indent:]

        if stripped.startswith("- ") or stripped == "-":
            items: list[Any] = []
            while idx < len(raw_lines):
                cur = raw_lines[idx]
                cur_indent = len(cur) - len(cur.lstrip(" "))
                cur_stripped = cur[cur_indent:]
                if cur_indent < min_indent or cur_indent != indent:
                    break
                if not (cur_stripped.startswith("- ") or cur_stripped == "-"):
                    break
                rest = cur_stripped[2:] if cur_stripped.startswith("- ") else ""
                idx += 1
                if not rest:
                    if idx < len(raw_lines):
                        val, idx = parse_block(idx, cur_indent + 1)
                        items.append(val)
                    else:
                        items.append(None)
                elif ":" in rest and not rest.startswith(('"', "'")):
                    k, _, v = rest.partition(":")
                    obj: dict[str, Any] = {}
                    v_str = v.strip()
                    if v_str:
                        obj[k.strip()] = _parse_yaml_scalar(v_str)
                    elif idx < len(raw_lines) and (
                        len(raw_lines[idx]) - len(raw_lines[idx].lstrip(" "))
                    ) > cur_indent + 2:
                        obj[k.strip()], idx = parse_block(idx, cur_indent + 3)
                    else:
                        obj[k.strip()] = None
                    while idx < len(raw_lines):
                        nxt = raw_lines[idx]
                        nxt_indent = len(nxt) - len(nxt.lstrip(" "))
                        if nxt_indent < cur_indent + 2:
                            break
                        nxt_stripped = nxt[nxt_indent:]
                        if ":" not in nxt_stripped:
                            break
                        nk, _, nv = nxt_stripped.partition(":")
                        nv_str = nv.strip()
                        idx += 1
                        if nv_str:
                            obj[nk.strip()] = _parse_yaml_scalar(nv_str)
                        elif idx < len(raw_lines) and (
                            len(raw_lines[idx]) - len(raw_lines[idx].lstrip(" "))
                        ) > nxt_indent:
                            obj[nk.strip()], idx = parse_block(idx, nxt_indent + 1)
                        else:
                            obj[nk.strip()] = None
                    items.append(obj)
                else:
                    items.append(_parse_yaml_scalar(rest))
            return items, idx

        mapping: dict[str, Any] = {}
        while idx < len(raw_lines):
            cur = raw_lines[idx]
            cur_indent = len(cur) - len(cur.lstrip(" "))
            if cur_indent < min_indent or cur_indent != indent:
                break
            cur_stripped = cur[cur_indent:]
            if cur_stripped.startswith("- ") or ":" not in cur_stripped:
                break
            k, _, v = cur_stripped.partition(":")
            v_str = v.strip()
            idx += 1
            if v_str:
                mapping[k.strip()] = _parse_yaml_scalar(v_str)
            elif idx < len(raw_lines):
                nxt_line = raw_lines[idx]
                nxt_indent = len(nxt_line) - len(nxt_line.lstrip(" "))
                nxt_stripped = nxt_line[nxt_indent:]
                if nxt_indent > cur_indent or (
                    nxt_indent == cur_indent
                    and (nxt_stripped.startswith("- ") or nxt_stripped == "-")
                ):
                    mapping[k.strip()], idx = parse_block(idx, nxt_indent)
                else:
                    mapping[k.strip()] = None
            else:
                mapping[k.strip()] = None
        return mapping, idx

    parsed, _ = parse_block(0, 0)
    return parsed


def load_yaml(text: str) -> Any:
    """Parse YAML text using PyYAML if available, else the built-in fallback."""
    if _yaml is not None:
        return _yaml.safe_load(text)
    return _load_yaml_fallback(text)


# ---------------------------------------------------------------------------
# Atomic file writers & local secrets.env helpers (never stored in Redis!)
# ---------------------------------------------------------------------------


def write_text_atomic(path: Path | str, content: str, mode: int = 0o600) -> None:
    """Atomically write LF-normalized UTF-8 text to ``path`` with ``mode`` permissions."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")

    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(normalized)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.chmod(tmp_path, mode)
        except OSError:
            pass
        os.replace(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def write_yaml_atomic(path: Path | str, data: dict[str, Any]) -> None:
    """Serialize ``data`` as YAML and atomically write it to ``path`` (mode 0600)."""
    write_text_atomic(path, dump_yaml(data), mode=0o600)


def write_secrets(state_dir: Path | str, secrets_data: dict[str, str]) -> Path:
    """Atomically write module secrets to ``state_dir/secrets.env`` (mode 0600).

    Secrets are persisted strictly on disk (mode 0600) and loaded by systemd
    via ``EnvironmentFile=-${STATE_DIR}/secrets.env`` — never pushed to NS8 Redis.
    """
    target = Path(state_dir) / "secrets.env"
    ordered_keys = [k for k in SECRETS_KEYS if k in secrets_data] + sorted(
        k for k in secrets_data if k not in SECRETS_KEYS
    )
    lines: list[str] = []
    for key in ordered_keys:
        clean_key = key.strip()
        if not clean_key or "=" in clean_key or "\n" in clean_key or "\r" in clean_key:
            raise ValueError(f"Invalid secret key: {key!r}")
        raw_val = secrets_data[key]
        if raw_val is None:
            continue
        val_str = str(raw_val)
        if "\n" in val_str or "\r" in val_str:
            raise ValueError(f"Secret value for {clean_key!r} must not contain newlines")
        lines.append(f"{clean_key}={val_str}")

    content = ("\n".join(lines) + "\n") if lines else ""
    write_text_atomic(target, content, mode=0o600)
    return target


def read_secrets(state_dir: Path | str) -> dict[str, str]:
    """Read key=value entries from ``state_dir/secrets.env`` (returns ``{}`` if absent)."""
    target = Path(state_dir) / "secrets.env"
    if not target.is_file():
        return {}
    result: dict[str, str] = {}
    for raw_line in target.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        k = key.strip()
        v = val.strip()
        if len(v) >= 2 and ((v[0] == '"' and v[-1] == '"') or (v[0] == "'" and v[-1] == "'")):
            v = v[1:-1]
        if k:
            result[k] = v
    return result


# ---------------------------------------------------------------------------
# Config & manifest builders
# ---------------------------------------------------------------------------


def build_k3s_server_config(
    wg_ip: str,
    console_host: str,
    dex_issuer: str,
    state_dir: str | Path = "/var/lib/rancher/k3s",
    external_san: str | None = None,
    oidc_ca_file: str | None = None,
    flannel_iface: str | None = "wg0",
) -> dict[str, Any]:
    """Build the ``config.yaml`` dictionary for a k3s control-plane server."""
    wg_ip_clean = wg_ip.strip()
    console_clean = console_host.strip().lower()
    issuer_clean = dex_issuer.strip().rstrip("/")
    if not wg_ip_clean:
        raise ValueError("wg_ip must not be empty")
    if not console_clean:
        raise ValueError("console_host must not be empty")
    if not issuer_clean:
        raise ValueError("dex_issuer must not be empty")
    if not str(state_dir).strip():
        raise ValueError("state_dir must not be empty")

    tls_sans: list[str] = []
    for candidate in (wg_ip_clean, console_clean, "127.0.0.1", "localhost", external_san):
        if candidate:
            val = candidate.strip()
            if val and val not in tls_sans:
                tls_sans.append(val)

    apiserver_args = [
        f"oidc-issuer-url={issuer_clean}",
        "oidc-client-id=okd-console",
        "oidc-username-claim=email",
        "oidc-username-prefix=-",
        "oidc-groups-claim=groups",
    ]
    if oidc_ca_file and oidc_ca_file.strip():
        apiserver_args.append(f"oidc-ca-file={oidc_ca_file.strip()}")

    cfg: dict[str, Any] = {
        "node-ip": wg_ip_clean,
        "advertise-address": wg_ip_clean,
        "disable": ["traefik", "servicelb"],
        "tls-san": tls_sans,
        "data-dir": "/var/lib/rancher/k3s",
        "default-local-storage-path": "/var/lib/rancher/k3s/storage",
        "write-kubeconfig": "/var/lib/rancher/k3s/k3s.yaml",
        "write-kubeconfig-mode": "0600",
        "kube-apiserver-arg": apiserver_args,
    }
    if flannel_iface and flannel_iface.strip():
        cfg["flannel-iface"] = flannel_iface.strip()
        cfg["flannel-backend"] = "vxlan"
    return cfg


def build_k3s_agent_config(
    wg_ip: str,
    server_url: str,
    join_token: str,
    node_name: str | None = None,
    flannel_iface: str | None = "wg0",
) -> dict[str, Any]:
    """Build the ``agent-config.yaml`` dictionary for a k3s worker agent."""
    wg_ip_clean = wg_ip.strip()
    server_clean = server_url.strip()
    token_clean = join_token.strip()
    if not wg_ip_clean:
        raise ValueError("wg_ip must not be empty")
    if not server_clean.startswith(("https://", "http://")):
        raise ValueError("server_url must start with https:// or http://")
    if not token_clean:
        raise ValueError("join_token must not be empty")

    cfg: dict[str, Any] = {
        "server": server_clean,
        "token": token_clean,
        "node-ip": wg_ip_clean,
    }
    if flannel_iface and flannel_iface.strip():
        cfg["flannel-iface"] = flannel_iface.strip()
    if node_name and node_name.strip():
        cfg["node-name"] = node_name.strip()
    return cfg


def build_dex_config(
    issuer_url: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    local_admin_user: str,
    local_admin_email: str,
    local_admin_hash: str,
    ldap_cfg: dict[str, Any] | None = None,
    dex_port: int | None = None,
    web_http_addr: str | None = None,
    bind_ip: str = "127.0.0.1",
) -> dict[str, Any]:
    """Build the Dex OIDC ``config.yaml`` dictionary.

    Binds strictly to ``<bind_ip>:<dex_port>`` (``127.0.0.1`` for local Traefik
    or ``wg_ip`` for remote Traefik over WireGuard, with no fixed telemetry port).
    """
    issuer_clean = issuer_url.strip().rstrip("/")
    if not issuer_clean:
        raise ValueError("issuer_url must not be empty")
    if not client_id.strip() or not client_secret.strip():
        raise ValueError("client_id and client_secret must not be empty")
    if not redirect_uri.strip():
        raise ValueError("redirect_uri must not be empty")
    if not local_admin_hash.startswith(("$2a$", "$2b$", "$2y$")):
        raise ValueError("local_admin_hash must be a valid bcrypt hash")

    bind_clean = bind_ip.strip()
    if not bind_clean:
        raise ValueError("bind_ip must not be empty")

    if web_http_addr and web_http_addr.strip():
        http_listen = web_http_addr.strip()
    elif dex_port is not None:
        port_int = int(dex_port)
        if not (1 <= port_int <= 65535):
            raise ValueError(f"dex_port out of range: {dex_port}")
        http_listen = f"{bind_clean}:{port_int}"
    else:
        http_listen = f"{bind_clean}:5556"

    admin_user_id = str(
        uuid.uuid5(uuid.NAMESPACE_DNS, f"ns8-okd:{local_admin_email.strip().lower()}")
    )

    cfg: dict[str, Any] = {
        "issuer": issuer_clean,
        "storage": {
            "type": "sqlite3",
            "config": {
                "file": "/var/dex/data/dex.db",
            },
        },
        "web": {
            "http": http_listen,
        },
        "oauth2": {
            "skipApprovalScreen": True,
            "responseTypes": ["code"],
        },
        "enablePasswordDB": True,
        "staticPasswords": [
            {
                "email": local_admin_email.strip().lower(),
                "hash": local_admin_hash,
                "username": local_admin_user.strip(),
                "userID": admin_user_id,
            }
        ],
        "staticClients": [
            {
                "id": client_id.strip(),
                "name": "OKD Web Console",
                "secret": client_secret.strip(),
                "redirectURIs": [redirect_uri.strip()],
            }
        ],
    }

    if ldap_cfg:
        host = str(ldap_cfg.get("host") or "127.0.0.1").strip()
        port = int(ldap_cfg.get("port") or 389)
        ldap_host = host if ":" in host else f"{host}:{port}"
        tls_enabled = bool(ldap_cfg.get("tls", False))
        tls_verify = bool(ldap_cfg.get("tls_verify", False))
        schema = str(ldap_cfg.get("schema") or "rfc2307").strip().lower()
        base_dn = str(ldap_cfg.get("base_dn") or "").strip()
        user_dn = str(ldap_cfg.get("user_dn") or base_dn).strip()
        group_dn = str(ldap_cfg.get("group_dn") or base_dn).strip()
        bind_dn = str(ldap_cfg.get("bind_dn") or "").strip()
        bind_pw = str(ldap_cfg.get("bind_password") or "")
        domain_label = str(ldap_cfg.get("domain") or "NS8 Directory").strip()

        if schema == "ad":
            user_search: dict[str, Any] = {
                "baseDN": user_dn,
                "filter": "(objectClass=person)",
                "username": "sAMAccountName",
                "idAttr": "DN",
                "emailAttr": "userPrincipalName",
                "nameAttr": "cn",
            }
            group_search = {
                "baseDN": group_dn,
                "filter": "(objectClass=group)",
                "userMatchers": [{"userAttr": "DN", "groupAttr": "member"}],
                "nameAttr": "cn",
            }
        else:
            # Dex v2.41.1 connector/ldap/ldap.go: emailSuffix must NOT start with '@'
            raw_suffix = (
                str(ldap_cfg.get("email_suffix") or ldap_cfg.get("domain") or "local")
                .strip()
                .lstrip("@")
            )
            email_suffix = raw_suffix if "." in raw_suffix else "local"
            user_search = {
                "baseDN": user_dn,
                "filter": "(objectClass=inetOrgPerson)",
                "username": "uid",
                "idAttr": "uid",
                "emailAttr": "mail",
                "emailSuffix": email_suffix,
                "nameAttr": "cn",
            }
            group_search = {
                "baseDN": group_dn,
                "filter": "(objectClass=posixGroup)",
                "userMatchers": [{"userAttr": "uid", "groupAttr": "memberUid"}],
                "nameAttr": "cn",
            }

        connector_cfg: dict[str, Any] = {
            "host": ldap_host,
            "insecureNoSSL": not tls_enabled,
            "insecureSkipVerify": not tls_verify,
            "startTLS": False,
            "usernamePrompt": "Username",
            "userSearch": user_search,
            "groupSearch": group_search,
        }
        if bind_dn:
            connector_cfg["bindDN"] = bind_dn
            connector_cfg["bindPW"] = bind_pw

        cfg["connectors"] = [
            {
                "type": "ldap",
                "id": "ns8-ldap",
                "name": domain_label,
                "config": connector_cfg,
            }
        ]

    return cfg


def build_ganesha_config(
    export_path: str,
    nfs_port: int,
    allowed_cidr: str = "10.5.4.0/24",
    bind_addr: str = "0.0.0.0",
) -> str:
    """Render the NFS-Ganesha userspace NFSv4 configuration from template."""
    port = int(nfs_port)
    if not (1 <= port <= 65535):
        raise ValueError(f"NFS port out of range: {nfs_port}")
    exp = export_path.strip()
    if not exp.startswith("/"):
        raise ValueError("export_path must be an absolute path")
    cidr = allowed_cidr.strip()
    if not cidr:
        raise ValueError("allowed_cidr must not be empty")
    bind = bind_addr.strip()
    if not bind:
        raise ValueError("bind_addr must not be empty")

    tmpl_path = _TEMPLATES_DIR / "ganesha" / "ganesha.conf"
    tmpl_text = tmpl_path.read_text(encoding="utf-8")
    rendered = Template(tmpl_text).safe_substitute(
        BIND_ADDR=bind,
        EXPORT_PATH=exp,
        NFS_PORT=str(port),
        ALLOWED_CIDR=cidr,
    )
    return rendered.replace("\r\n", "\n").replace("\r", "\n")


def _dedupe_groups(items: list[Any]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if item is None:
            continue
        cleaned = str(item).strip()
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            result.append(cleaned)
    return result


def parse_admin_groups(
    admin_groups: list[str] | str | None = None,
    admin_group: str | None = None,
    default: str = "Domain Admins",
) -> list[str]:
    """Normalize single or multi-select AD/LDAP cluster-admin group inputs.

    - Accepts a Python list, a JSON-encoded array string, or a comma-separated
      string in ``admin_groups``, plus backwards-compatible ``admin_group``.
    - Preserves exact case and order while stripping whitespace and deduplicating.
    - Explicitly passing ``admin_groups=[]`` (or ``"[]"``) returns ``[]``.
    - If both ``admin_groups is None`` and ``admin_group is None``, returns
      ``[default]`` when ``default`` is non-empty (else ``[]``).
    """
    if admin_groups is not None:
        if isinstance(admin_groups, (list, tuple)):
            return _dedupe_groups(list(admin_groups))
        if isinstance(admin_groups, str):
            raw = admin_groups.strip()
            if not raw:
                if admin_group is not None:
                    return parse_admin_groups(admin_groups=None, admin_group=admin_group, default="")
                return []
            if raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, list):
                        return _dedupe_groups(parsed)
                except ValueError:
                    pass
            return _dedupe_groups(raw.split(","))
        raise TypeError(f"admin_groups must be list[str], str, or None, got {type(admin_groups).__name__}")

    if admin_group is not None:
        raw_single = str(admin_group).strip()
        if not raw_single:
            return []
        return _dedupe_groups(raw_single.split(","))

    default_clean = default.strip() if default else ""
    return [default_clean] if default_clean else []


def _render_admin_group_binding(admin_groups: list[str]) -> str:
    if not admin_groups:
        return ""
    subject_blocks = []
    for group in admin_groups:
        group_quoted = json.dumps(group, ensure_ascii=False)
        subject_blocks.append(
            "  - kind: Group\n"
            "    apiGroup: rbac.authorization.k8s.io\n"
            f"    name: {group_quoted}\n"
        )
    return (
        "---\n"
        "apiVersion: rbac.authorization.k8s.io/v1\n"
        "kind: ClusterRoleBinding\n"
        "metadata:\n"
        "  name: ns8-okd-ldap-admin-group\n"
        "  labels:\n"
        "    app.kubernetes.io/managed-by: ns8-okd\n"
        "roleRef:\n"
        "  apiGroup: rbac.authorization.k8s.io\n"
        "  kind: ClusterRole\n"
        "  name: cluster-admin\n"
        "subjects:\n"
        + "".join(subject_blocks)
    )


def render_manifests(
    state_dir: Path,
    ingress_http_port: int,
    admin_email: str,
    admin_group: str | None = None,
    nfs_enabled: bool = False,
    wg_ip: str = "",
    nfs_port: int = 2049,
    ingress_https_port: int | None = None,
    admin_groups: list[str] | str | None = None,
    ingress_bind_ip: str = "127.0.0.1",
) -> list[Path]:
    """Render k3s auto-deploy manifests into ``state_dir/k3s/server/manifests``.

    Supports multiple LDAP/AD cluster-admin groups via ``admin_groups`` while
    remaining backwards-compatible with single ``admin_group``. Removes
    ``40-csi-nfs.yaml`` if ``nfs_enabled`` is ``False``.
    """
    ingress_port = int(ingress_http_port)
    if not (1 <= ingress_port <= 65535) or ingress_port in (80, 443):
        raise ValueError(f"ingress_http_port invalid or reserved: {ingress_http_port}")

    if ingress_https_port is None:
        candidate = ingress_port + 2
        if candidate > 65535 or candidate in (80, 443):
            candidate = ingress_port - 1
        https_port = candidate
    else:
        https_port = int(ingress_https_port)

    if not (1 <= https_port <= 65535) or https_port in (80, 443) or https_port == ingress_port:
        raise ValueError(f"ingress_https_port invalid or collides: {https_port}")

    if not admin_email or not admin_email.strip():
        raise ValueError("admin_email must not be empty")

    bind_ip_clean = ingress_bind_ip.strip()
    if not bind_ip_clean:
        raise ValueError("ingress_bind_ip must not be empty")

    if admin_groups is not None:
        resolved_groups = parse_admin_groups(
            admin_groups=admin_groups,
            admin_group=admin_group,
            default="",
        )
    elif admin_group is not None:
        resolved_groups = parse_admin_groups(admin_group=admin_group, default="")
    else:
        resolved_groups = []

    manifests_dir = Path(state_dir) / "k3s" / "server" / "manifests"
    manifests_dir.mkdir(parents=True, exist_ok=True)
    tmpl_dir = _TEMPLATES_DIR / "manifests"

    written: list[Path] = []

    # 1. ingress-nginx (bound strictly to ingress_bind_ip on allocated HTTP & HTTPS ports)
    ingress_tmpl = (tmpl_dir / "10-ingress-nginx.yaml.tmpl").read_text(encoding="utf-8")
    ingress_content = Template(ingress_tmpl).safe_substitute(
        INGRESS_BIND_IP=bind_ip_clean,
        INGRESS_HTTP_PORT=str(ingress_port),
        INGRESS_HTTPS_PORT=str(https_port),
    )
    ingress_path = manifests_dir / "10-ingress-nginx.yaml"
    write_text_atomic(ingress_path, ingress_content, mode=0o644)
    written.append(ingress_path)

    # 2. OLM v0.46.0
    olm_tmpl = (tmpl_dir / "20-olm.yaml.tmpl").read_text(encoding="utf-8")
    olm_content = Template(olm_tmpl).safe_substitute()
    olm_path = manifests_dir / "20-olm.yaml"
    write_text_atomic(olm_path, olm_content, mode=0o644)
    written.append(olm_path)

    # 3. RBAC ClusterRoleBindings (local admin + optional LDAP admin groups)
    rbac_tmpl = (tmpl_dir / "30-rbac.yaml.tmpl").read_text(encoding="utf-8")
    email_escaped = admin_email.strip().lower().replace("\\", "\\\\").replace('"', '\\"')
    rbac_content = Template(rbac_tmpl).safe_substitute(
        ADMIN_EMAIL=email_escaped,
        ADMIN_GROUP_BINDING=_render_admin_group_binding(resolved_groups),
    )
    rbac_path = manifests_dir / "30-rbac.yaml"
    write_text_atomic(rbac_path, rbac_content, mode=0o644)
    written.append(rbac_path)

    # 4. CSI Driver NFS v4.9.0 + provisioner secret + okd-nfs-rwx StorageClass (conditional)
    nfs_path = manifests_dir / "40-csi-nfs.yaml"
    if nfs_enabled:
        nfs_port_int = int(nfs_port)
        if not (1 <= nfs_port_int <= 65535):
            raise ValueError(f"nfs_port out of range: {nfs_port}")
        if not wg_ip or not wg_ip.strip():
            raise ValueError("wg_ip must not be empty when nfs_enabled=True")
        nfs_tmpl = (tmpl_dir / "40-csi-nfs.yaml.tmpl").read_text(encoding="utf-8")
        nfs_content = Template(nfs_tmpl).safe_substitute(
            WG_IP=wg_ip.strip(),
            NFS_PORT=str(nfs_port_int),
        )
        write_text_atomic(nfs_path, nfs_content, mode=0o644)
        written.append(nfs_path)
    elif nfs_path.exists():
        nfs_path.unlink()

    return written
