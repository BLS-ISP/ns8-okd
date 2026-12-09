# ns8-okd

[![Build and Test](https://github.com/BLS-ISP/ns8-okd/actions/workflows/build-and-test.yml/badge.svg)](https://github.com/BLS-ISP/ns8-okd/actions/workflows/build-and-test.yml)
[![NS8 Apps Catalog](https://img.shields.io/badge/NS8%20Apps-OKD-0f62fe)](https://nethserver.github.io/ns8-apps/#/app/okd)
[![License: GPL-3.0-or-later](https://img.shields.io/badge/License-GPL--3.0--or--later-blue.svg)](LICENSE)

**`ns8-okd`** is a community / NethForge module for **NethServer 8 (NS8)** that deploys a lightweight, 100% containerized Kubernetes platform with the official **OKD Web Console (`origin-console`)**, **Operator Lifecycle Manager (OLM / OperatorHub)**, **Helm** support, **Dex OIDC SSO** (local admin + optional NS8 Samba AD / OpenLDAP), and optional **ReadWriteMany NFS storage** — with **zero host OS package installations** on Debian 12 and Rocky Linux 9.

---

## Features

- **1-Click Single-Node & Multi-Node Cluster:** Start on a single NS8 node (`server` role) and expand to additional NS8 cluster nodes (`agent` role) with one click in the NS8 UI over the existing NS8 WireGuard mesh (`wg0`).
- **Authentic OKD Web Console:** Runs `quay.io/openshift/origin-console:4.22` backed by `k3s` (`v1.37.3-k3s1`) and OLM (`v0.46.0`) / OperatorHub.
- **Native NS8 Traefik Integration:** Zero port 80/443 conflicts.
  - `https://<console-host>/` → OKD Web Console (automatic Let's Encrypt)
  - `https://<console-host>/dex` → Dex OIDC Identity Provider
  - `https://*.apps.<console-host>/` → In-cluster `ingress-nginx` bound strictly to `127.0.0.1`
- **Instant Login + NS8 User Domain SSO:** Auto-generated local admin credentials and downloadable `kubeconfig` work out of the box, with optional 1-click integration into any NS8 Samba AD or OpenLDAP domain (`ldapproxy`) and RBAC admin group mapping.
- **Zero-Host-Dependency Storage:** `local-path` StorageClass enabled by default, plus optional cluster-wide `ReadWriteMany` (`okd-nfs-rwx`) using a containerized userspace `nfs-ganesha` server over WireGuard + `csi-driver-nfs`.
- **NS8 Restic Backup & Clean Lifecycle:** Consistent online SQLite state snapshot (`module-dump-state`), full `restore-module` / `clone-module` support, and residual-free `remove-module`.

---

## Screenshots

| OKD Control Plane Status & Credentials | 1-Click Multi-Node Cluster Management |
|---|---|
| ![OKD Control Plane Status](docs/screenshots/screen1-status.png) | ![Multi-Node Cluster Management](docs/screenshots/screen2-nodes.png) |

| Domain, TLS, AD/LDAP SSO & NFS Settings | Multi-Node NS8 WireGuard Architecture |
|---|---|
| ![OKD Settings](docs/screenshots/screen3-settings.png) | ![Architecture Overview](docs/screenshots/screen4-architecture.png) |

---

## Architecture Overview

```text
Internet / LAN (80 / 443)
         │
         ▼
┌────────────────────────────────────────────────────────────────────┐
│ NS8 Node 1 (Control Plane — okd1, role=server)                     │
│  NS8 Traefik:                                                      │
│   ├─ https://okd.example.com/          ──► 127.0.0.1:TCP_PORT_1    │
│   ├─ https://okd.example.com/dex/*     ──► 127.0.0.1:TCP_PORT_2    │
│   └─ https://*.apps.okd.example.com/*  ──► 127.0.0.1:TCP_PORT_3    │
│                                                                    │
│  Rootfull Podman Systemd Services (zero host packages):            │
│   ├─ okd1-k3s.service      (rancher/k3s:v1.37.3-k3s1, wg0, :6443)  │
│   │    └─ CoreDNS, local-path, ingress-nginx, OLM, csi-driver-nfs  │
│   ├─ okd1-dex.service      (dexidp/dex:v2.46.1-distroless -> ldap) │
│   ├─ okd1-console.service  (openshift/origin-console:4.22)         │
│   └─ okd1-nfs.service      (optional izdock/nfs-ganesha:15.12-25)  │
└─────────────────────────────┬──────────────────────────────────────┘
                              │ NS8 WireGuard Mesh (wg0)
              ┌───────────────┴───────────────┐
              ▼                               ▼
┌───────────────────────────┐   ┌───────────────────────────┐
│ NS8 Node 2 (okd2, agent)  │   │ NS8 Node N (okdN, agent)  │
│  okd2-k3s.service         │   │  okdN-k3s.service         │
└───────────────────────────┘   └───────────────────────────┘
```

### Pinned Workload Images

| Component | Image | NS8 Env Variable |
|---|---|---|
| Kubernetes Engine | `docker.io/rancher/k3s:v1.37.3-k3s1` | `K3S_IMAGE` |
| OKD Web Console | `quay.io/openshift/origin-console:4.22` | `ORIGIN_CONSOLE_IMAGE` |
| OIDC Provider | `ghcr.io/dexidp/dex:v2.46.1-distroless` | `DEX_IMAGE` |
| Shared NFS (optional) | `docker.io/izdock/nfs-ganesha:15.12-25` | `NFS_GANESHA_IMAGE` |

---

## Quick Install on NethServer 8

### Requirements
- NethServer 8 Core `>= 3.0.0` (Debian 12 or Rocky Linux 9)
- Recommended minimum: **2–4 GB free RAM** and **2 vCPUs** per participating node
- DNS records pointing to your NS8 Control Plane node:
  - `A` / `AAAA` record for your Console host (e.g. `okd.example.com`)
  - Wildcard `A` / `AAAA` (or `CNAME`) record for apps (e.g. `*.apps.okd.example.com`)

### Install via NS8 Software Center (BLS-ISP NethForge Repository)

1. In **Cluster Admin → Settings → Software repositories**, click **Add repository**:
   - **Name:** `bls-isp`
   - **URL:** `https://raw.githubusercontent.com/BLS-ISP/ns8-nethforge/repomd/ns8/updates/`
2. Return to **Software Center**, search for **OKD**, and click **Install**.

*(Browse `ns8-okd` in the [NethServer 8 Apps Catalog](https://nethserver.github.io/ns8-apps/#/app/okd).)*

### Install via CLI

```bash
add-module ghcr.io/bls-isp/okd:latest 1
```

Then open **Cluster Admin → Applications → OKD → Settings**, enter your Console Hostname (e.g. `okd.example.com`), adjust optional settings (NS8 User Domain SSO, Shared NFS Storage, External API access), and click **Save**.

For full operational instructions (Wildcard TLS certificates, Multi-Node Worker rollout, LDAP/AD RBAC, `kubectl` / `kubeconfig`, NFS RWX PVCs, and Backup/Restore), see the **[Administrator & User Guide](docs/user-guide.md)**.

---

## Development, Build & Testing

### Build the NS8 Module Image

```bash
# Standard NS8 build script (auto-detects buildah/podman/docker; builds UI + stages imageroot with LF & chmod +x)
./build-images.sh

# Or build directly with Docker / Podman
BUILDX_NO_DEFAULT_ATTESTATIONS=1 docker build -t ghcr.io/bls-isp/okd:latest .
```

### Run Automated Tests & Checks

```bash
# Python unit tests with coverage gate (>= 85% on imageroot/pypkg/okd)
python3 -m pytest tests/unit -v --cov=imageroot/pypkg/okd --cov-report=term-missing

# Cockpit UI install, lint, and production build
cd ui && npm install && npm run build && cd ..

# i18n parity (EN/DE) and NS8 UI rule checks
python3 tests/check_i18n.py

# Shell script linting
shellcheck build-images.sh imageroot/update-module.d/*

# Robot Framework E2E suite against an NS8 test node
robot \
  --variable NODE_ADDR:<ns8-node-ip> \
  --variable IMAGE_URL:ghcr.io/bls-isp/okd:latest \
  --variable OKD_HOST:okd.example.com \
  --variable APPS_DOMAIN:apps.okd.example.com \
  tests/e2e/10__okd.robot
```

---

## Documentation & Specifications

- **[Administrator & User Guide](docs/user-guide.md)** — DNS, Wildcard TLS, Multi-Node Workers, LDAP/AD SSO, Shared NFS Storage, `kubeconfig`, Backup & Restore
- **[Changelog](CHANGELOG.md)** & **[Security Policy](SECURITY.md)**
- **[Technical Specification](SPEC.md)** — Architecture, OCI labels, NS8 Action API contracts, and security boundaries
- **[Statement of Intent](docs/intent/ns8-okd.md)** — Goals, constraints, and v1 scope
- **[Implementation Plan](tasks/plan.md)** & **[Checklist](tasks/todo.md)**

---

## License

This project is licensed under the **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)** — see [LICENSE](LICENSE) for full details.
