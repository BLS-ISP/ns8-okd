# Technical Specification: `ns8-okd`

> **Status:** Draft zur Freigabe  
> **Version:** 1.0 (MVP / v1)  
> **Basis:** [Statement of Intent](docs/intent/ns8-okd.md)  
> **Ziel-Plattform:** NethServer 8 (Debian 12 & Rocky Linux 9, Single- & Multi-Node-Cluster)

---

## 1. Objective

`ns8-okd` ist ein öffentliches, standardkonformes **NethServer-8-Community-/NethForge-Modul** (rootfull Container-Modul), das per 1-Klick eine leichtgewichtige, vollständig containerisierte Kubernetes-Plattform mit **echter OKD Web Console (`origin-console`)**, **OLM (Operator Lifecycle Manager)** und **Helm-Unterstützung** auf einem bestehenden NS8-Cluster ausrollt.

### Kern-User-Stories
1. **1-Klick-Start (Single-Node):** Ein NS8-Admin installiert `ns8-okd` über das Software Center, gibt in der NS8-UI eine Basis-Domain (z. B. `okd.example.com`) an und startet das Modul — innerhalb weniger Minuten sind die OKD Web Console (inkl. Let's Encrypt), OLM/OperatorHub und der Download einer fertigen `kubeconfig` verfügbar.
2. **1-Klick-Multi-Node-Erweiterung:** In der Modul-UI der Control-Plane-Instanz wählt der Admin weitere Nodes seines NS8-Clusters aus. Die UI rollt per NS8-Cluster-API Worker-Instanzen (`agent`-Rolle) auf den gewählten Nodes aus, die sich automatisch über das bestehende NS8-WireGuard-Mesh (`wg0`) mit dem Control-Plane verbinden.
3. **App-Deployment & Routing:** Im Cluster über Helm oder OperatorHub deployte Web-Apps werden über Standard-`Ingress`-Objekte unter `*.apps.<console-domain>` (oder einer konfigurierbaren Apps-Domain) automatisch durch NS8-Traefik erreichbar gemacht — ohne Port-80/443-Konflikte.
4. **Auth & NS8-Integration:** Sofortiger Login mit automatisch generiertem lokalem Admin-Konto (via eingebautem Dex-OIDC), plus optionaler 1-Klick-Aktivierung einer bestehenden NS8-Benutzerdomäne (Samba AD / OpenLDAP via `ldapproxy`).
5. **Storage & Backup:** Persistente Volumes funktionieren out-of-the-box via `local-path` und optional clusterweit (`ReadWriteMany`) über einen containerisierten Userspace-NFS-Provisioner (ohne Host-OS-Pakete). Cluster-State und Volumes sind über NS8-Restic-Backup sicherbar und wiederherstellbar.

---

## 2. Explicit Assumptions (vorab offengelegt)

1. **Rootfull NS8-Modul (`org.nethserver.rootfull=1`):** `k3s` benötigt privilegierte Container-Rechte (cgroups v2, overlayfs, Flannel-Netzwerk-Namespace), weshalb `ns8-okd` als rootfull NS8-Modul mit `org.nethserver.max-per-node=1` paketiert wird. Alle Workloads laufen dennoch **ausschließlich in Podman-Containern** ohne Paketinstallationen auf dem Host-OS.
2. **Einheitliche Authentifizierung über Dex (OIDC):** `quay.io/openshift/origin-console` wird im Modus `--user-auth=oidc --k8s-auth=oidc` betrieben. Ein sehr leichtgewichtiger **Dex**-Container (~20 MB RAM) läuft immer mit und stellt standardmäßig ein lokales Admin-Konto (`staticPasswords`, bcrypt-Hash) bereit. Wird eine NS8-Benutzerdomäne gewählt, wird zusätzlich der Dex-LDAP-Connector auf NS8 `ldapproxy` aktiviert.
3. **Dex-Erreichbarkeit auf derselben Domain (`/dex`):** Um keine zweite DNS-Domain für Login zu erzwingen, wird Dex über NS8-Traefik unter `https://<console-host>/dex` geroutet (oder per internem Path-Routing im Modul vor Console & Dex). Dadurch reicht **ein A-Record** für die Console plus **ein Wildcard-Record** für `*.apps.<domain>`.
4. **Wildcard-TLS-Realität bei NS8-Traefik:** NS8-Traefiks eingebautes Let's Encrypt nutzt HTTP-01/TLS-ALPN-01 und kann keine Wildcard-Zertifikate (`*.apps.*`) ausstellen. Die Console (`<console-host>`) erhält automatisches Let's Encrypt; die Wildcard-Apps-Route nutzt NS8-Traefik mit `lets_encrypt: false` (nutzt automatisch ein ggf. in NS8 hinterlegtes Custom-Wildcard-Zertifikat oder NS8-Default-Cert; die UI weist klar darauf hin).
5. **Userspace-NFS + CSI-Driver-NFS statt Host-`nfs-common`:** Für optionales Shared Storage (`ReadWriteMany`) läuft ein containerisierter Userspace-NFSv4-Server (`nfs-ganesha`) auf der WireGuard-IP des Control-Plane-Nodes, kombiniert mit dem offiziellen Kubernetes `csi-driver-nfs` (läuft als Pod im Cluster und bringt eigene Mount-Binaries mit → **0 Host-Abhängigkeiten** auf Debian 12 & Rocky 9).
6. **Multi-Node-Rollout über die Cockpit-UI (Admin-JWT):** Um dem Modul keine unnötig mächtigen `cluster:owner`-Rechte in Redis geben zu müssen, stößt die NS8-Cockpit-UI beim Hinzufügen/Entfernen von Workern die NS8-Cluster-Tasks (`add-module` / `remove-module`) direkt im Kontext des angemeldeten NS8-Cluster-Admins an und konfiguriert die Worker-Instanz anschließend mit dem vom Control-Plane generierten Join-Token.
7. **Target-Container-Images & Registry:** Alle OCI-Images werden fest gepinnt (kein `:latest` in Systemd-Units, `--pull=missing` statt `--pull=always`). Das Modul-Image wird für `ghcr.io/bls-isp/okd` (Repository `BLS-ISP/ns8-okd`, NethForge-URL `https://bls-isp.github.io/ns8-okd/`) gebaut.

---

## 3. Architecture & Tech Stack

### 3.1 Komponenten & gepinnte Versionen

| Komponente | Image / Technologie | Rolle & Ressourcenbedarf |
|---|---|---|
| **NS8 Module Agent** | Python 3.11+ (`agent` SDK), Bash | Lifecycle-Actions, Redis-State, Traefik/FW/LDAP-Integration |
| **Kubernetes Engine** | `docker.io/rancher/k3s:v1.37.3-k3s1` | Control-Plane (`server`) oder Worker (`agent`) im privilegierten Podman-Container; `--disable=traefik --disable=servicelb` |
| **OKD Web Console** | `quay.io/openshift/origin-console:4.22` | Echte OKD/OpenShift-Weboberfläche (`--k8s-mode=off-cluster`, `--user-auth=oidc`) |
| **OIDC Identity Provider** | `ghcr.io/dexidp/dex:v2.46.1-distroless` | Lokaler Admin-Login + optionaler NS8-LDAP/AD-Connector (`ldapproxy`, distroless) |
| **Cluster Ingress Controller** | `ingress-nginx` `4.15.1` (via k3s HelmChart-Manifest) | Läuft im Cluster, lauscht ausschließlich auf `127.0.0.1:${TCP_PORT_INGRESS_HTTP}` (kein Port-80/443-Konflikt) |
| **Operator Lifecycle Manager** | OLM `v0.46.0` (k3s Auto-Deploy Manifest via `docker.io/alpine/k8s:1.37.3`) | OperatorHub + Operator-Management in der OKD Console |
| **Shared Storage (optional)** | Userspace `docker.io/izdock/nfs-ganesha:15.12-25` + `csi-driver-nfs` `v4.13.6` | `ReadWriteMany` (`okd-nfs-rwx`) über WireGuard ohne Host-Pakete |
| **Cockpit Frontend UI** | Vue 2, `@nethserver/ns8-ui-lib`, `@carbon/vue`, `@carbon/icons-vue`, VueI18n (DE/EN) | Standardkonforme NS8-Weboberfläche (Status, Nodes, Settings) |
| **CI/CD & Packaging** | `buildah` (`build-images.sh`), GitHub Actions, Robot Framework, `pytest` | Build nach `ghcr.io`, NS8-Software-Repo-Metadaten, E2E-Tests |

### 3.2 System-Architektur (Multi-Node über NS8-WireGuard)

```text
Internet / LAN (443/80)
         │
         ▼
┌──────────────────────────────────────────────────────────────────────┐
│ NS8 Node 1 (Control Plane — Modulinstanz: okd1, ROLE=server)         │
│                                                                      │
│  ┌────────────────────── NS8 Traefik (80/443) ────────────────────┐  │
│  │  https://okd.domain.tld/       ──► 127.0.0.1:${PORT_CONSOLE}   │  │
│  │  https://okd.domain.tld/dex/*  ──► 127.0.0.1:${PORT_DEX}       │  │
│  │  https://*.apps.okd.domain.tld ──► 127.0.0.1:${PORT_INGRESS}   │  │
│  └────────────────────────────────────────────────────────────────┘  │
│                                                                      │
│  Systemd Services (/etc/systemd/system/${MODULE_ID}-*.service):      │
│  ├── ${MODULE_ID}-k3s.service      (rancher/k3s server, wg0, :6443)  │
│  │     ├── CoreDNS, local-path-provisioner, Helm Controller          │
│  │     ├── ingress-nginx (bound to 127.0.0.1:${PORT_INGRESS})        │
│  │     ├── OLM + OperatorHub Catalog                                 │
│  │     └── csi-driver-nfs (wenn nfs_enabled=true)                    │
│  ├── ${MODULE_ID}-dex.service      (Dex OIDC -> local + ldapproxy)   │
│  ├── ${MODULE_ID}-console.service  (origin-console -> k3s + Dex)     │
│  └── ${MODULE_ID}-nfs.service      (optional: nfs-ganesha auf wg0)   │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ NS8 WireGuard VPN (wg0 / 10.5.4.x)
                                │ Flannel VXLAN + k3s API (:6443) + NFS
         ┌──────────────────────┴──────────────────────┐
         ▼                                             ▼
┌──────────────────────────────┐     ┌──────────────────────────────┐
│ NS8 Node 2 (okd2, ROLE=agent)│     │ NS8 Node N (okdN, ROLE=agent)│
│  ${MODULE_ID}-k3s.service    │     │  ${MODULE_ID}-k3s.service    │
│  (rancher/k3s agent -> wg0)  │     │  (rancher/k3s agent -> wg0)  │
└──────────────────────────────┘     └──────────────────────────────┘
```

### 3.3 NS8 OCI Labels & Berechtigungen
- `org.nethserver.rootfull=1`
- `org.nethserver.max-per-node=1`
- `org.nethserver.min-core=3.0.0`
- `org.nethserver.tcp-ports-demand=5`
  1. `TCP_PORT_CONSOLE` — OKD Web Console (`127.0.0.1`)
  2. `TCP_PORT_DEX` — Dex OIDC (`127.0.0.1`)
  3. `TCP_PORT_INGRESS_HTTP` — Cluster Ingress HTTP (`127.0.0.1`)
  4. `TCP_PORT_NFS` — Userspace NFS-Ganesha (`${WG_IP}`, nur wenn aktiviert)
  5. `TCP_PORT_INGRESS_HTTPS` — Cluster Ingress HTTPS (`127.0.0.1`, kein Konflikt mit Host-Port 443)
- `org.nethserver.authorizations=traefik@any:routeadm node:fwadm cluster:accountconsumer`
- `org.nethserver.images=...` (alle gepinnten Container-Images: `k3s`, `origin-console`, `dex`, `nfs-ganesha`)

### 3.4 NS8 Actions (API-Vertrag)

| Action | Rolle | Zweck |
|---|---|---|
| `create-module` | beide | Initialisiert Verzeichnisse (`/var/lib/nethserver/${MODULE_ID}/state`), generiert Secrets (`K3S_TOKEN`, `DEX_CLIENT_SECRET`, lokales Admin-Passwort + bcrypt-Hash) in `state/secrets.env` (`0600`), weist `TCP_PORT_*` zu, `agent.dump_env()` |
| `configure-module` | beide | **Server:** Validiert Hostname-Kollision (`01hostname-validation`), schreibt `k3s/config.yaml`, `dex/config.yaml`, Auto-Deploy-Manifeste (Ingress, OLM, RBAC, optional CSI-NFS), rendert Systemd-Units, registriert NS8-Traefik-Routen, startet Services & wartet auf API-Readiness.<br>**Agent:** Validiert `server_url` & `join_token`, schreibt `k3s/agent-config.yaml`, rendert `${MODULE_ID}-k3s.service`, startet Agent & verifiziert Node-Join. |
| `get-configuration` | beide | Gibt Modulkonfiguration zurück (`role`, `host`, `apps_domain`, `lets_encrypt`, `http2https`, `user_domain`, `admin_group`, `nfs_enabled`, `external_api_enabled`, `server_module_id`, `local_admin_user`, Statusflags — niemals Klartext-Secrets außer per expliziter Abruf-Action). |
| `get-credentials` | server | Gibt das herunterladbare `kubeconfig` (mit TLS-CA und Server-Endpoint), den lokalen Admin-Benutzernamen/Passwort sowie den Worker-Join-Payload (`server_url`, `join_token`) für den angemeldeten NS8-Admin zurück. |
| `get-cluster-nodes` | server | Fragt über `k3s kubectl get nodes -o json` alle Kubernetes-Nodes (Name, Rolle, Ready-Status, CPU/RAM-Kapazität, Version, NS8-Node-ID-Mapping) ab und kombiniert sie mit verfügbaren NS8-Cluster-Nodes. |
| `drain-node` | server | Entleert (`kubectl drain --ignore-daemonsets --delete-emptydir-data`) und entfernt (`kubectl delete node`) einen Worker sauber aus Kubernetes, bevor die UI `remove-module` für den Worker ausführt. |
| `destroy-module` | beide | Stoppt & deaktiviert alle `${MODULE_ID}-*.service` Units, entfernt Container/Volumes, räumt Traefik-Routen und Firewall-Regeln auf, entfernt `/etc/systemd/system/${MODULE_ID}-*.service`. |
| `restore-module` | server | `06copyenv` + `50configure`: Stellt `environment`, `k3s`-SQLite-Snapshot, TLS-Zertifikate, Dex-Config und Volumes wieder her, ruft `agent.dump_env()` auf und rekonfiguriert Traefik + Services. |
| `clone-module` | server | `50configure`: Rekonfiguriert Traefik-Routen und WireGuard-IPs auf dem Zielnode. |
| **HINWEIS** | — | **`get-status` wird NICHT überschrieben** — NS8 Core liefert `get-status` nativ. |

---

## 4. Commands

```bash
# Container-Image lokal bauen (Linux / CI mit buildah + podman)
./build-images.sh

# Python-Unit-Tests für imageroot/actions & Hilfsmodule ausführen
python3 -m pytest tests/unit -v --cov=imageroot/pypkg --cov-report=term-missing

# Shell- & Packaging-Linting
shellcheck build-images.sh imageroot/bin/* imageroot/update-module.d/*

# Cockpit-UI installieren, linten und Produktions-Build erstellen
cd ui && yarn install --frozen-lockfile && yarn lint && yarn build

# i18n-Schlüssel-Vollständigkeit (en vs de) prüfen
python3 tests/check_i18n.py

# E2E-Integrationstests gegen einen NS8-Cluster (Robot Framework)
robot --variable NODE_ADDR:<ns8-node-ip> --variable IMAGE_URL:ghcr.io/bls-isp/okd:latest tests/e2e/10__okd.robot
```

---

## 5. Project Structure

```text
ns8-okd/
├── .gitattributes                         # Erzwingt LF-Zeilenenden für imageroot/** und *.sh
├── .github/
│   └── workflows/
│       ├── build-and-test.yml             # CI: pytest, UI lint/build, shellcheck, build-images.sh -> ghcr.io
│       └── release.yml                    # Tag-Release + NS8 Software Repository Metadaten
├── docs/
│   ├── intent/
│   │   └── ns8-okd.md                     # Bestätigtes Statement of Intent
│   └── user-guide.md                      # DNS-, Wildcard-TLS-, Multi-Node- & Backup-Anleitung (DE/EN)
├── SPEC.md                                # Diese technische Spezifikation
├── tasks/
│   ├── plan.md                            # Implementierungsplan (folgt in Phase 2 nach Spec-Freigabe)
│   └── todo.md                            # Geordnete Task-Liste mit Checkpoints (Phase 2/3)
├── build-images.sh                        # NS8-Standard Buildah-Build-Skript (Labels, UI-Build, imageroot)
├── Dockerfile                             # (Optional/Alternativ zu build-images.sh für lokale Prüfung)
├── imageroot/
│   ├── actions/
│   │   ├── create-module/
│   │   │   └── 20initialize               # Initialisiert State, Secrets, Ports, agent.dump_env()
│   │   ├── configure-module/
│   │   │   ├── 01hostname-validation      # Prüft Traefik-Hostname-Kollisionen (exit 2)
│   │   │   ├── 20configure                # Schreibt k3s/Dex/Manifest-Configs & agent.dump_env()
│   │   │   ├── 30traefik                  # Registriert Console-, Dex- & Wildcard-Apps-Routen
│   │   │   ├── 40firewall                 # Öffnet optional externen K8s-API-Port (6443) via fwadm
│   │   │   └── 80start_services           # Rendert /etc/systemd/system/${MODULE_ID}-*.service & startet
│   │   ├── get-configuration/
│   │   │   └── 20read
│   │   ├── get-credentials/
│   │   │   └── 20read                     # Liefert kubeconfig, lokalen Admin-Login & Join-Payload
│   │   ├── get-cluster-nodes/
│   │   │   └── 20read                     # Kubernetes-Nodes + NS8-Node-Mapping
│   │   ├── drain-node/
│   │   │   └── 20drain                    # Sauberes Drain & Delete eines K8s-Worker-Nodes
│   │   ├── destroy-module/
│   │   │   └── 20destroy                  # Rückstandslose Deinstallation (Units, Container, Routen, FW)
│   │   ├── restore-module/
│   │   │   ├── 06copyenv
│   │   │   └── 50configure
│   │   └── clone-module/
│   │       └── 50configure
│   ├── bin/
│   │   ├── module-dump-state              # Konsistenter SQLite-Online-Backup der k3s state.db
│   │   └── module-cleanup-state           # Räumt temporäre Backup-Dumps auf
│   ├── etc/
│   │   └── state-include.conf             # Restic Backup-Pfade (State, k3s-DB/TLS, Dex, Volumes)
│   ├── pypkg/
│   │   └── okd/                           # Testbare Python-Kernlogik (Config-Generatoren, Validators, K8s-Client)
│   │       ├── __init__.py
│   │       ├── config.py                  # k3s-, Dex-, Ingress-, OLM- & RBAC-Config-Generierung
│   │       ├── systemd.py                 # Systemd-Unit-Renderer & Service-Lifecycle-Helfer
│   │       ├── traefik.py                 # Traefik-Routen-Builder & Validierung
│   │       └── k8s.py                     # kubectl-Wrapper (Readiness, Nodes, Drain, Kubeconfig)
│   ├── templates/
│   │   ├── systemd/                       # Jinja2/Template-Units für k3s, dex, console, nfs
│   │   ├── manifests/                     # k3s Auto-Deploy Manifeste (ingress-nginx, OLM, RBAC, csi-nfs)
│   │   └── ganesha/                       # nfs-ganesha.conf Template
│   └── update-module.d/
│       └── 20pull_images                  # Zieht aktualisierte Container-Images bei Modul-Update
├── ui/
│   ├── public/
│   │   ├── metadata.json                  # NS8 Software Center Metadaten (Name, Kategorien, Autoren, Lizenz)
│   │   └── i18n/
│   │       ├── en/translation.json
│   │       └── de/translation.json
│   └── src/
│       ├── main.js                        # VueI18n (en + aktives Locale geladen)
│       ├── views/
│       │   ├── Status.vue                 # Core get-status + Console-Link, Kubeconfig-Download, Admin-Login
│       │   ├── Nodes.vue                  # Multi-Node-Übersicht + 1-Klick Worker hinzufügen/entfernen
│       │   └── Settings.vue               # Domains, Let's Encrypt, User Domain (LDAP/AD), NFS, API-Zugriff
│       └── components/
│           └── AppSideMenuContent.vue
└── tests/
    ├── unit/                              # pytest Unit-Tests für imageroot/pypkg/okd & Actions
    ├── check_i18n.py                      # Prüft Schlüssel-Parität EN/DE + Pflichtschlüssel
    └── e2e/
        └── 10__okd.robot                  # Robot-Framework E2E-Testsuite gegen NS8-Cluster
```

---

## 6. Code Style & Conventions

### Python (`imageroot/pypkg/okd/` & `imageroot/actions/`)
- Python 3.11+ mit Typ-Annotationen (`from __future__ import annotations`).
- Alle Geschäftslogik (Config-Generierung, Validierung, YAML-Rendering, K8s-Aufrufe) liegt in importierbaren Modulen unter `imageroot/pypkg/okd/`, sodass Actions schlanke Entry-Points bleiben und vollständig per `pytest` unit-testbar sind.
- **Zwingende NS8-Regeln:**
  - Nach jedem `agent.set_env(...)` unmittelbar `agent.dump_env()` aufrufen, bevor Services gestartet werden.
  - Validierungsfehler in Actions über `agent.set_status("validation-failed")`, JSON-Array auf `sys.stdout` und `sys.exit(2)`.
  - Strikt `LF` (`\n`) Zeilenenden und `chmod +x` für alle Actions/Scripts.

```python
#!/usr/bin/env python3
from __future__ import annotations

import json
import sys
import agent
from okd.config import build_k3s_server_config, write_yaml_atomic


def main() -> None:
    request = json.load(sys.stdin)
    host = request["host"].strip().lower()
    agent.set_env("OKD_HOST", host)
    agent.set_env("OKD_APPS_DOMAIN", request.get("apps_domain") or f"apps.{host}")
    agent.dump_env()

    cfg = build_k3s_server_config(
        wg_ip=request["wg_ip"],
        console_host=host,
        dex_issuer=f"https://{host}/dex",
    )
    write_yaml_atomic("/var/lib/nethserver/state/k3s/config.yaml", cfg)


if __name__ == "__main__":
    main()
```

### Vue / Cockpit UI (`ui/`)
- Folgt `@nethserver/ns8-ui-lib` + Carbon Design System (`@carbon/vue`).
- **Verboten:** `this.createSuccessNotificationForApp(...)` (existiert nicht in `@nethserver/ns8-ui-lib`).
- **Pflicht:** Alle als Template-Tag genutzten `@carbon/icons-vue` Icons in `components: {}` registrieren; Prop-Icons in `data()` exponieren; `en` immer als `fallbackLocale` zusammen mit der aktiven Sprache in `main.js` laden.

---

## 7. Testing Strategy

| Ebene | Framework / Tool | Was wird geprüft | Zielabdeckung / Gate |
|---|---|---|---|
| **Unit Tests** | `pytest` (`tests/unit/`) | Config-Generatoren (`k3s`, `dex`, `ganesha`, `rbac`, `systemd`), Hostname-Validierung, Kubeconfig-Builder, Traefik-Payload-Builder, Worker-Drain-Flow (gemocktes `agent` + `subprocess`) | >= 85 % Line Coverage auf `imageroot/pypkg/okd/` |
| **UI & i18n Checks** | `yarn lint`, `yarn build`, `tests/check_i18n.py` | ESLint-Fehlerfreiheit, Produktions-Build, 100 % Schlüsselparität DE/EN inkl. NS8-Pflichtschlüssel, keine verbotenen NS8-UI-Methoden | 0 Fehler, 0 fehlende i18n-Keys |
| **Static & Packaging** | `shellcheck`, LF/chmod-Check, `build-images.sh` | Valide Shell-Skripte, keine CRLF-Zeilenenden in `imageroot/`, korrekte OCI-Labels & `chmod +x` | 100 % grün in CI |
| **E2E Integration** | Robot Framework (`tests/e2e/10__okd.robot`) | `add-module` → `configure-module` → OKD Console HTTP 200 + Dex Discovery JSON + `kubectl get nodes` Ready + OLM CRDs + Beispiel-App-Deployment + Worker-Join (Multi-Node) + Backup/Restore + `remove-module` sauber | Grüner Durchlauf auf Debian 12 & Rocky 9 NS8-Testcluster |

---

## 8. Boundaries

- **Always do:**
  - Alle neuen/geänderten Dateien unter `imageroot/` mit LF-Zeilenenden und korrektem `chmod +x` ausstatten.
  - Nach `agent.set_env()` immer `agent.dump_env()` aufrufen.
  - Gepinnte Container-Image-Tags in `org.nethserver.images` deklarieren und `--pull=missing` in Systemd-Units nutzen.
  - Ports für Console, Dex und Cluster-Ingress strikt an `127.0.0.1:${TCP_PORT_*}` binden; NFS strikt an `${WG_IP}:${TCP_PORT_NFS}`.
  - Unit-Tests (`pytest`), UI-Build (`yarn build`) und i18n-Check vor jedem Meilenstein ausführen.
- **Ask first:**
  - Änderungen an gepinnten Major-Versionen (`k3s`, `origin-console`, `OLM`, `dex`).
  - Zusätzliche `org.nethserver.authorizations` über `traefik@any:routeadm`, `node:fwadm`, `cluster:accountconsumer` hinaus.
  - Änderungen an der CI/CD-Ziel-Registry (`ghcr.io/bls-isp/okd`) oder öffentlichen Repo-Metadaten (Autoren, Lizenz, Paketname).
- **Never do:**
  - `imageroot/actions/get-status` anlegen oder überschreiben.
  - Pakete auf dem NS8-Host-OS installieren (`apt`, `dnf`, `open-iscsi`, `nfs-common`, `libvirt`).
  - `--pull=always` in Systemd-Units verwenden.
  - Ports `80` oder `443` direkt durch `k3s` oder dessen Ingress-Controller auf dem Host binden.
  - Secrets, Tokens oder Passwörter im Git-Repository committen oder ungeschützt in `get-configuration` loggen/zurückgeben.
  - `this.createSuccessNotificationForApp(...)` in der UI aufrufen.

---

## 9. Success Criteria (Definition of Done für v1)

1. `build-images.sh` baut ein valides NS8-Modul-Image mit korrekten OCI-Labels (`rootfull=1`, `max-per-node=1`, `tcp-ports-demand=5`, `images`, `authorizations`).
2. Installation auf einem frischen NS8-Node (Debian 12 oder Rocky Linux 9) per `add-module` + Konfiguration einer Domain in der NS8-Cockpit-UI bringt innerhalb von < 3 Minuten einen `Ready` k3s-Server, Dex OIDC, die **OKD Web Console** (per HTTPS/Let's Encrypt) und **OLM/OperatorHub** hoch.
3. Lokaler Admin-Login in der OKD Web Console sowie heruntergeladene `kubeconfig` (`kubectl get nodes`) funktionieren sofort ohne zusätzliche NS8-User-Domain.
4. Bei Auswahl einer NS8-Benutzerdomäne (Samba AD / OpenLDAP) funktioniert der Login in die OKD Web Console mit NS8-Domänen-Credentials inkl. RBAC-Mapping der Admin-Gruppe.
5. In der NS8-UI (`Nodes`-Ansicht) lässt sich per 1-Klick ein weiterer NS8-Cluster-Node als Worker hinzufügen (erscheint als `Ready` Worker im Cluster über `wg0`) und wieder sauber per Drain + `remove-module` entfernen.
6. Eine im Cluster deployte Demo-App mit `Ingress` für `demo.apps.<domain>` ist über NS8-Traefik erreichbar, ohne dass NS8-Traefik oder andere NS8-Apps gestört werden.
7. Bei aktiviertem Shared Storage (`nfs_enabled=true`) lässt sich ein `ReadWriteMany`-PVC über `StorageClass/okd-nfs-rwx` gleichzeitig auf Control-Plane und Worker mounten — ohne Host-OS-Pakete.
8. NS8-Restic-Backup + Restore stellt Cluster-Konfiguration, K8s-State und Volumes konsistent wieder her; `remove-module` hinterlässt keine laufenden Container, Systemd-Units oder Traefik-Routen.
9. Alle automatisierten Prüfungen (`pytest`, `yarn lint`, `yarn build`, `shellcheck`, `check_i18n.py`) sind grün und die GitHub-Actions-Pipeline baut & prüft das Modul vollständig.

---

## 10. Open Questions (vor Übergang zu Plan & Tasks)

1. **GitHub-Organisation / Image-Namespace & Lizenz:** Unter welcher GitHub-Org/Registry soll das Modul standardmäßig gebaut werden (z. B. `ghcr.io/<dein-user-oder-org>/okd`) und welche Open-Source-Lizenz soll verwendet werden (Empfehlung: **GPL-3.0-or-later**, Standard im NethServer/NethForge-Ökosystem)?
2. **Externer `kubectl`-API-Zugriff (`:6443`):** Soll Port `6443` standardmäßig **nur intern (WireGuard/LAN)** erreichbar sein mit einem optionalen Toggle in den Einstellungen für „Externen API-Zugriff über Firewall öffnen“ (Empfehlung: standardmäßig **aus** aus Sicherheitsgründen)?
3. **Host-Testumgebung:** Hast du bereits einen eigenen NS8-Testcluster (1 oder 2+ Nodes) für spätere Live-/Robot-Framework-Tests, oder bauen & verifizieren wir lokal erst über `pytest`, UI-Build und Container-Build-Checks in CI?
