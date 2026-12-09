# Changelog

All notable changes to **`ns8-okd`** are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

---

## [1.1.0] - 2026-12-09

### Security & Stack Upgrades
- **Major CVE remediation** reducing fixable CRITICAL vulnerabilities across the pinned container stack from **19 → 2** (`0` in `origin-console`, `dex`, and `nfs-ganesha`) and fixable HIGH vulnerabilities from **459 → 87** (−81%):
  - `docker.io/rancher/k3s`: `v1.31.4-k3s1` → **`v1.37.3-k3s1`**
  - `quay.io/openshift/origin-console`: `4.17` → **`4.22`**
  - `ghcr.io/dexidp/dex`: `v2.41.1` → **`v2.46.1-distroless`** (distroless image with zero Alpine/OpenSSL/BusyBox OS packages)
  - `docker.io/izdock/nfs-ganesha`: `15.12-23` → **`15.12-25`**
  - `docker.io/alpine/k8s` (OLM installer): `1.31.4` → **`1.37.3`**
  - `ingress-nginx` Helm chart: `4.11.3` → **`4.15.1`** (`appVersion: 1.15.1`)
  - `csi-driver-nfs` Helm chart: `v4.9.0` → **`v4.13.6`**
  - `Dockerfile` build prep stage: `alpine:3.20` → **`alpine:3.21`**

### Added
- Automated **Security Scan (Trivy)** CI job in `.github/workflows/build-and-test.yml` enforcing `0` fixable CRITICALs on `origin-console`, `dex`, and `nfs-ganesha` (and `<= 2` on `k3s`).
- Live rootful Podman **in-place `v1.0.9` → `v1.1.0` upgrade smoke test** in CI proving `k3s` SQLite `state.db`, `dex.db`, and Podman volumes upgrade cleanly without data loss.
- Automatic manifest re-rendering (`10-ingress-nginx.yaml`, `20-olm.yaml`, `40-csi-nfs.yaml`) in `update-module.d/30restart_services` so existing installations automatically receive updated Helm charts and OLM installer images on `update-module`.
- Cross-file pinned OCI image synchronization test in `tests/unit/`.

---

## [1.0.9] - 2026-12-09

### Fixed
- Bundled the 256×256 PNG application logo at `/ui/img/module_default_logo.png` so NS8 Core's `list-installed-modules` icon discovery (`img/*logo*png`) displays the OKD icon in the Cluster Admin app list.
- Added automated image export verification in CI & release pipelines to ensure `/ui/img/module_default_logo.png` is always packaged in the module image.

### Changed
- Upgraded `About.vue` to display the OKD app logo and live installed module version via `list-installed-modules`.
- Updated `README.md`, `docs/user-guide.md`, and GitHub Release notes to point to the central BLS-ISP NethForge repository URL (`https://raw.githubusercontent.com/BLS-ISP/ns8-nethforge/repomd/ns8/updates/`) with auto-generated release notes.
- Added `CHANGELOG.md`, `SECURITY.md`, and structured GitHub Issue Forms (`.github/ISSUE_TEMPLATE/`), and configured repository topics (`ns8`, `nethserver`, `kubernetes`, `k3s`, `okd`) for full 9/9 `NethServer/ns8-apps` compliance.

---

## [1.0.8] - 2026-12-06

### Fixed
- Isolated `k3s` `containerd`, `kubelet`, `local-path`, and `nfs-data` into native NS8 rootfull named Podman volumes (`${MODULE_ID}-{containerd,kubelet,local-path,nfs-data}`), preventing NS8 `extract-image`'s recursive `chown -cR` on `update-module` from corrupting container image snapshots, file capabilities, kubelet `emptyDir`s, and persistent volumes.
- Updated `imageroot/etc/state-include.conf` to back up `volumes/local-path` and `volumes/nfs-data` via NS8's native `module-backup` volume support.
- Added automatic one-time migration in `update-module.d/30restart_services` from pre-`1.0.8` state directories to Podman volumes, plus re-chowning `state/console/*` to UID `1001:1001`.
- Added live `chown -R 0:0` isolation verification to the rootful Podman CI smoke test.

---

## [1.0.7] - 2026-12-06

### Fixed
- Configured `ingress-nginx` HelmChart `livenessProbe` and `readinessProbe` `httpGet.host` to `127.0.0.1` (matching `healthCheckHost: 127.0.0.1`) and pinned the controller to `node-role.kubernetes.io/control-plane: "true"`.
- Extended `metrics-server` self-healing in `reconcile_failed_bootstrap_workloads` to inspect both current and `--previous` container logs.

---

## [1.0.6] - 2026-12-06

### Fixed
- Configured `firewalld` on both control-plane (`server`) and worker (`agent`) nodes to trust Kubernetes pod (`10.42.0.0/16`) and service (`10.43.0.0/16`) CIDRs with masquerade enabled, fixing CoreDNS upstream DNS egress, Helm installs, and OLM bootstrap on NethServer 8.
- Persisted `/etc/rancher/node` across container restarts via `${STATE_DIR}/node-password` (and added it to `state-include.conf`) to eliminate `NodePasswordValidationFailed` errors.
- Added automatic bootstrap workload self-healing (`reconcile_failed_bootstrap_workloads`) for wedged `metrics-server`, `helm-install-ingress-nginx`, and failed OLM install jobs.

---

## [1.0.5] - 2026-12-06

### Added
- Multi-Node Traefik instance selector (`traefik_instance`) in `Settings.vue` and `get-configuration`, enabling control planes running on secondary NS8 nodes to route Console, Dex, and Apps over WireGuard (`wg0`) through a central Traefik instance (e.g. `traefik1` on Node 1).
- `OKD_BIND_IP` and `OKD_TRAEFIK_WG_IP` propagation across `k3s`, `dex`, `console`, and `ingress-nginx`.

### Fixed
- Renamed local dynamic wildcard Traefik routers to `{module_id}-apps-wildcard-tls` / `-plain` inside `_{module_id}-apps.yml` (with legacy `{module_id}-apps.yml` cleanup) to satisfy `ns8-traefik` `list-routes` schema validation.

---

## [1.0.4] - 2026-12-06

### Fixed
- Invoked `kubectl` directly inside `docker.io/rancher/k3s` (`podman exec <ctr> kubectl ...`) instead of `k3s kubectl`.
- Generated and persisted mandatory raw 32-byte encryption and 64-byte authentication session cookie keys for `quay.io/openshift/origin-console:4.17` under `--user-auth=oidc`.
- Switched Flannel backend to `vxlan` over WireGuard `wg0`, bind-mounted `/sys/fs/cgroup` and `kubelet` with `rshared` propagation, and added staged startup with rich `systemctl`/`journalctl`/`podman logs` diagnostics.
- Built a combined system + Traefik self-signed OIDC CA bundle for both `k3s` and `origin-console`.
- Called `agent.bind_user_domains` before `Ldapproxy().get_domain` and guarded `agent.remove_public_service` against absent `firewalld` services.
- Added a full-stack live rootful Podman boot test (`okd1-dex` + `okd1-k3s` + `okd1-console` + TLS proxy) to GitHub Actions CI.

---

## [1.0.3] - 2026-12-06

### Added
- Live searchable multi-select AD/LDAP group picker (`DomainPrincipalPicker.vue`) in `Settings.vue` using NS8 `cluster/list-domain-groups` with `list-domain-principals` module fallback.
- Multi-group `ClusterRoleBinding` RBAC (`admin_groups` array with backwards-compatible `admin_group`).

---

## [1.0.2] - 2026-12-06

### Added
- 4 high-resolution `1280×800` Cockpit UI and architecture screenshots in `docs/screenshots/` and `BLS-ISP/ns8-nethforge`.
- 5-language Software Center descriptions (`en`, `de`, `fr`, `it`, `es`) in `ui/public/metadata.json`.
- Bare semver tag support (`[0-9]*.[0-9]*.[0-9]*`) in `.github/workflows/release.yml` for `NethServer/ns8-apps` `release_date` detection.

---

## [1.0.1] - 2026-12-06

### Fixed
- Switched userspace NFS image to live-verified `docker.io/izdock/nfs-ganesha:15.12-23`, OLM to `v0.46.0` with `docker.io/alpine/k8s:1.31.4`, and wired `csi-driver-nfs` `provisioner-secret` for PVC deletion.
- Moved all module secrets out of Redis/`environment` into mode `0600` `state/secrets.env` with automatic migration on upgrade.
- Fixed `ns8-traefik` wildcard dynamic config, `ns8-core` `add_public_service`/`remove_public_service` firewall calls, `restore-module` ordering, UID `1001` permissions, and NS8 Cockpit iframe routing (`QueryParamService`, `AppMobileSideMenu`, 256×256 PNG logo).
- Added real container smoke tests in CI and version-merging `repodata.json` publishing.

---

## [1.0.0] - 2026-12-06

### Added
- Initial public release of `ns8-okd`: rootfull NethServer 8 module deploying containerized `k3s`, OKD Web Console (`origin-console:4.17`), Dex OIDC (local admin + NS8 Samba AD/OpenLDAP SSO), OLM OperatorHub, Helm, `ingress-nginx`, optional userspace NFS `ReadWriteMany` storage, 1-click multi-node worker scaling over WireGuard, NS8 Restic backup/restore, bilingual Cockpit UI (`EN`/`DE`), unit tests, Robot Framework E2E suite, and GitHub Actions CI/CD.
