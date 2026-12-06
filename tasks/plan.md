# Implementation Plan: `ns8-okd` (v1)

> **Basis:** [SPEC.md](../SPEC.md) & [Statement of Intent](../docs/intent/ns8-okd.md)  
> **Target Platform:** NethServer 8 Core `>= 3.0.0` (Debian 12 & Rocky Linux 9, Single- & Multi-Node)

---

## 1. Architecture Summary & Locked Contracts

### Pinned OCI Images (`org.nethserver.images`)
| Component | OCI Image | NS8 Env Variable |
|---|---|---|
| Kubernetes Engine | `docker.io/rancher/k3s:v1.31.4-k3s1` | `K3S_IMAGE` |
| OKD Web Console | `quay.io/openshift/origin-console:4.17` | `ORIGIN_CONSOLE_IMAGE` |
| OIDC Identity Provider | `ghcr.io/dexidp/dex:v2.41.1` | `DEX_IMAGE` |
| Shared Userspace NFS | `quay.io/nfs-ganesha/nfs-ganesha:v5.9` | `NFS_GANESHA_IMAGE` |

### OCI Packaging Labels (`build-images.sh` & `Dockerfile`)
- `org.opencontainers.image.source="https://github.com/BLS-ISP/ns8-okd"`
- `org.opencontainers.image.vendor="BLS-ISP"`
- `org.opencontainers.image.licenses="GPL-3.0-or-later"`
- `org.nethserver.name="okd"`
- `org.nethserver.rootfull=1`
- `org.nethserver.max-per-node=1`
- `org.nethserver.min-core=3.0.0`
- `org.nethserver.tcp-ports-demand=5` (`CONSOLE`, `DEX`, `INGRESS_HTTP`, `NFS`, `RESERVED`)
- `org.nethserver.authorizations="traefik@any:routeadm node:fwadm cluster:accountconsumer"`
- Target Registry & NethForge Repository: `ghcr.io/bls-isp/okd` & `https://bls-isp.github.io/ns8-okd/`

### Strict NS8 Invariants
1. Never override NS8 Core `imageroot/actions/get-status`.
2. Always flush `agent.dump_env()` immediately after `agent.set_env(...)`.
3. Never use `--pull=always` in systemd units (use `--pull=missing` + `update-module.d/20pull_images`).
4. Bind Console, Dex, and Cluster Ingress strictly to `127.0.0.1:${TCP_PORT_*}`; bind NFS strictly to `${WG_IP}:${TCP_PORT_NFS}`.
5. Enforce LF (`\n`) line endings on all `imageroot/**` and `*.sh` files and executable permissions on actions, scripts, and update hooks.
6. Zero host OS package installations (`apt`/`dnf`).
7. Never call `createSuccessNotificationForApp` in the Cockpit UI; register all Carbon icons; load both `en` and `de` locales in `main.js`.

---

## 2. Workstreams & Execution Phases

### Phase 1: Python Core Library & Templates (`imageroot/pypkg/okd/`, `imageroot/templates/`)
- `okd/config.py`: secret/bcrypt generation, `k3s` server & agent YAML config builders, Dex OIDC (local + NS8 `ldapproxy` LDAP connector) config builder, NFS-Ganesha export config builder, Kubernetes auto-deploy manifest renderer (`ingress-nginx`, OLM `v0.29.0`, RBAC, optional `csi-driver-nfs` `v4.9.0` + `okd-nfs-rwx`), atomic file/YAML writers.
- `okd/systemd.py`: rootfull systemd unit renderer (`${MODULE_ID}-k3s`, `dex`, `console`, `nfs`), readiness checks, enable/restart and clean teardown helpers.
- `okd/traefik.py`: hostname validation and route builders for Console (`/`), Dex (`/dex`), and wildcard apps (`*.apps.<domain>`).
- `okd/k8s.py`: `kubectl` wrappers for API readiness polling, cluster node inspection, graceful `drain` + `delete node`, and external `kubeconfig` generation.
- `tests/unit/`: `pytest` suite achieving `>= 85%` coverage on `imageroot/pypkg/okd/`.

### Phase 2: NS8 Lifecycle Actions & Restic Backup (`imageroot/actions/`, `imageroot/bin/`, `imageroot/etc/`, `imageroot/update-module.d/`)
- `create-module/20initialize`: port allocation, WireGuard IP discovery, secret/password initialization, `agent.dump_env()`.
- `configure-module/`: `01hostname-validation` (collision check via `agent.http_route_in_use`, exit 2), `20configure` (server/agent config + manifests + `agent.dump_env()`), `30traefik`, `40firewall` (optional TCP 6443 via `fwadm`), `80start_services`.
- Query & operational actions: `get-configuration/20read` (secrets redacted), `get-credentials/20read`, `get-cluster-nodes/20read`, `drain-node/20drain`.
- Teardown & recovery: `destroy-module/20destroy`, `restore-module/{06copyenv,50configure}`, `clone-module/50configure`, `bin/module-dump-state` (SQLite online `.backup`), `bin/module-cleanup-state`, `etc/state-include.conf`, `update-module.d/20pull_images`.

### Phase 3: NS8 Cockpit UI & i18n (`ui/`, `tests/check_i18n.py`)
- Vue 2 / Carbon Design System Cockpit app with `Status.vue` (Console URL, local admin credentials, kubeconfig download, worker link), `Nodes.vue` (1-click multi-node worker rollout & drain/remove), `Settings.vue` (DNS/TLS guidance, User Domain selector, NFS toggle, external API toggle), and `AppSideMenuContent.vue`.
- Full EN/DE i18n translations + NS8 required keys verified by `tests/check_i18n.py`.
- NS8 Software Center `ui/public/metadata.json`.

### Phase 4: Packaging, CI/CD, E2E Tests & Documentation
- `.gitattributes`, `.gitignore`, `LICENSE` (GPL-3.0-or-later).
- `build-images.sh` (multi-engine Buildah/Podman/Docker build with UI compilation, LF stripping, `chmod +x`, OCI/NS8 labels, `BUILDX_NO_DEFAULT_ATTESTATIONS=1`) & mirroring multi-stage `Dockerfile`.
- `.github/workflows/build-and-test.yml` (pytest coverage gate, `py_compile`, `check_i18n.py`, `shellcheck`, LF/invariant check, UI lint/build, Docker image build + label verification + GHCR push to `ghcr.io/bls-isp/okd`).
- `.github/workflows/release.yml` (semver tag release + `repodata.json` NS8 Software Repository metadata published to GitHub Release & `gh-pages` at `https://bls-isp.github.io/ns8-okd/`).
- `tests/e2e/10__okd.robot` (Robot Framework E2E suite).
- `README.md` & `docs/user-guide.md`.

### Phase 5: Cross-Layer Integration Audit & Verification Gate
- Cross-layer contract verification across `pypkg`, `actions`, `ui`, and packaging scripts.
- Executable gate: `pytest` (`>= 85%`), `py_compile`, `check_i18n.py`, `npm run build`, YAML validation, and zero-CRLF scan.
