# Security Policy

## Supported Versions

Security updates are provided for the current `1.x` release line of `ns8-okd` on NethServer 8 Core `>= 3.0.0`.

| Version | Supported |
|---|---|
| `1.x` (latest release) | Yes |
| `< 1.0.0` | No |

---

## Reporting a Vulnerability

Please **do not** disclose security vulnerabilities in public GitHub Issues.

Instead, report vulnerabilities privately through either of these channels:

1. **GitHub Security Advisories (preferred):**
   [Report a vulnerability on BLS-ISP/ns8-okd](https://github.com/BLS-ISP/ns8-okd/security/advisories/new)
2. **Email:**
   `info@bls-isp.de` (subject: `[SECURITY] ns8-okd: <short summary>`)

### What to Include
- Affected `ns8-okd` version and NethServer 8 Core version / host OS (Debian 12 or Rocky Linux 9).
- Clear reproduction steps or proof-of-concept configuration.
- Potential impact (e.g. credential exposure, privilege escalation, RBAC bypass, firewall/routing exposure).

### Response Process
- We aim to acknowledge vulnerability reports within **3 business days**.
- Confirmed issues will be prioritized for a patched `1.x` release and published via GHCR and the BLS-ISP NethForge repository, with credit to the reporter unless anonymity is requested.

---

## Security Architecture Notes

- **Secrets isolation:** Module credentials (`K3S_TOKEN`, `DEX_CLIENT_SECRET`, local admin password/bcrypt hash, and OIDC session cookie keys) are stored strictly on disk with mode `0600` (`state/secrets.env` and `state/console/*`), never in NS8 Redis or `get-configuration` output.
- **Minimal external attack surface:** OKD Console, Dex OIDC, and `ingress-nginx` bind strictly to `127.0.0.1` (or the WireGuard `wg0` IP when routed via a remote NS8 Traefik instance). External Kubernetes API access (TCP `6443`) is disabled by default.
- **Zero host OS package modifications:** All components run in pinned OCI containers (`--pull=missing`), and container snapshots/PVs are isolated in named rootfull Podman volumes.
