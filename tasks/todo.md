# Implementation Checklist: `ns8-okd` (v1)

## 1. Python Core & Templates (`pycore`)
- [x] `imageroot/pypkg/okd/__init__.py` & `config.py` (k3s server/agent, Dex local + LDAP, NFS-Ganesha, manifests, atomic writers)
- [x] `imageroot/pypkg/okd/systemd.py` & `imageroot/templates/systemd/*` (`--pull=missing`, `127.0.0.1` / `wg0` bindings, readiness loops)
- [x] `imageroot/pypkg/okd/traefik.py` (hostname validation, console, `/dex`, `*.apps.*` routes)
- [x] `imageroot/pypkg/okd/k8s.py` (API readiness, node list, drain/delete, external kubeconfig)
- [x] `imageroot/templates/manifests/*` (`ingress-nginx`, OLM `v0.46.0` via `alpine/k8s:1.31.4`, RBAC, `csi-driver-nfs` `v4.9.0` + `provisioner-secret`) & `imageroot/templates/ganesha/ganesha.conf`
- [x] `tests/unit/` passing with `>= 85%` line coverage on `imageroot/pypkg/okd/` (72/72 tests, 95.66% coverage)

## 2. NS8 Actions & Backup/Lifecycle (`actions`)
- [x] `imageroot/actions/create-module/20initialize` (5 ports, `wg0` IP, secrets, `agent.dump_env()`)
- [x] `imageroot/actions/configure-module/{01hostname-validation,20configure,30traefik,40firewall,80start_services}`
- [x] `imageroot/actions/{get-configuration,get-credentials,get-cluster-nodes}/20read` & `drain-node/20drain`
- [x] `imageroot/actions/destroy-module/20destroy`, `restore-module/{06copyenv,50configure}`, `clone-module/50configure`
- [x] `imageroot/bin/{module-dump-state,module-cleanup-state}`, `imageroot/etc/state-include.conf`, `imageroot/update-module.d/20pull_images`
- [x] Verified: NO `imageroot/actions/get-status`, all scripts compile cleanly with `py_compile`, LF-only line endings

## 3. Cockpit UI & i18n (`frontend`)
- [x] `ui/package.json`, `ui/public/metadata.json` (`BLS-ISP` / `ghcr.io/bls-isp/okd`), `ui/src/main.js` (loads both `en` & `de`, `fallbackLocale: "en"`)
- [x] `ui/src/views/{Status.vue,Nodes.vue,Settings.vue,About.vue}` & `ui/src/components/AppSideMenuContent.vue`
- [x] `ui/public/i18n/{en,de}/translation.json` with 100% key parity and NS8 required keys
- [x] `tests/check_i18n.py` passing with 0 errors and zero forbidden `createSuccessNotificationForApp` calls
- [x] `npm run build` produces clean `ui/dist`

## 4. Packaging, CI/CD, E2E & Docs (`infra`)
- [x] `.gitattributes`, `.gitignore`, `LICENSE` (GPL-3.0-or-later)
- [x] `build-images.sh` & `Dockerfile` with full BLS-ISP OCI/NS8 labels (`traefik@any:routeadm node:fwadm cluster:accountconsumer`), `BUILDX_NO_DEFAULT_ATTESTATIONS=1`, LF normalization, `chmod +x`, and UI bundling
- [x] `.github/workflows/build-and-test.yml` & `.github/workflows/release.yml` (GHCR + GitHub Release + `gh-pages` NethForge `repodata.json`)
- [x] `tests/e2e/10__okd.robot`
- [x] `README.md`, `docs/user-guide.md`, `SPEC.md`, `tasks/plan.md`, `tasks/todo.md`

## 5. Initial Release (`v1.0.0`) & Hardening (`v1.0.1`)
- [x] Cross-layer contract audit (`pypkg` ↔ `actions` ↔ `ui` ↔ `build-images.sh`/`Dockerfile`)
- [x] NS8 architectural rules audit (zero CRLF, no `get-status`, `agent.dump_env()`, no `--pull=always`, strict port bindings)
- [x] `v1.0.0` initial publish to `BLS-ISP/ns8-okd` & `ghcr.io/bls-isp/okd`
- [x] Adversarial real-NS8 & container runtime audit (`#35` & `#36`)
- [x] `v1.0.1` hardening: verified `docker.io/izdock/nfs-ganesha:15.12-23`, OLM `v0.46.0` + `alpine/k8s:1.31.4`, `ingress-nginx` ConfigMap bind + HTTPS port, `origin-console` 4.17 flags & `--network=host`, Dex UID 1001 & `--network=host`, `k3s` cgroup/rshared, `secrets.env` (`0600`), Traefik v3 dynamic wildcard YAML, `add_public_service` firewall, `restore-module`/`update-module.d` fixes, NS8 Cockpit UI `appId`/`QueryParamService`/`module_default_logo.png`, CI real container smoke tests, `repodata.json` version merge + `logo.png`
- [x] Re-audit pass (`verifier`, `audit-ns8`, `audit-runtime`), `v1.0.1` tag push, and green CI + NethForge `repodata.json` verification
