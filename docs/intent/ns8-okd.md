# Statement of Intent: `ns8-okd`

> **Status:** Bestätigt  
> **Datum:** 2026-12-06  
> **Ziel-Repository:** `ns8-okd` (NethServer 8 Community / NethForge Modul)

## 1. Ergebnis (Outcome)
Ein öffentliches, standardkonformes **NethServer-8-Community-/NethForge-Modul** (`ns8-okd`), das komplett in eigenen Containern (rootfull NS8-Modul, ohne KVM/VMs und ohne Host-OS-Pakete) ein leichtgewichtiges **`k3s` + echte OKD Web Console (`origin-console`) + OLM/Helm** per 1-Klick auf einem bestehenden NethServer-8-Cluster installiert und verwaltet.

## 2. Zielgruppe (User)
NethServer-8-Administratoren und die NS8-Community auf **Debian 12** und **Rocky Linux 9** — sowohl auf Single-Node-Instanzen als auch auf Multi-Node-NS8-Clustern (ab ca. 2–4 GB freiem RAM pro Node).

## 3. Kernfunktionen & Architektur-Leitplanken (v1)
- **Multi-Node ab Version 1:** 1 Control-Plane-Modulinstanz (`server`) + 1-Klick-Rollout von Worker-Instanzen (`agent`) auf gewählte NS8-Cluster-Nodes über das bestehende NS8-WireGuard-Mesh (läuft stabil ab 1, 2 oder beliebig vielen Nodes ohne 3-Node-etcd-Quorum-Zwang).
- **Netzwerk & Traefik:** Vollständige Integration in NS8-Traefik ohne Port-80/443-Konflikte:
  - OKD Web Console über NS8-Traefik-Route (z. B. `okd.domain.tld` mit automatischem Let's Encrypt).
  - Durchgereichte Wildcard-Apps-Domain (`*.apps.okd.domain.tld`) an den internen Cluster-Ingress auf Localhost.
- **Authentifizierung:**
  - Sofort nutzbarer lokaler Admin-Zugang + Kubeconfig-Download direkt in der NS8-UI (1-Klick ohne Vorbedingungen).
  - Optionale Anbindung an eine bestehende NS8-Benutzerdomäne (Samba AD / OpenLDAP) über einen integrierten OIDC-Provider (**Dex**).
- **Storage & Backup:**
  - `local-path` als Standard-StorageClass (0 Overhead, sofort einsatzbereit).
  - Optionaler containerisierter Userspace-NFS-Provisioner für `ReadWriteMany`-Shared-Storage über alle Worker-Nodes hinweg.
  - Voll kompatibel mit NS8-Restic-Backup, Restore und sauberer Deinstallation.
- **Community-/NethForge-Qualität:**
  - Standardkonforme NS8-Cockpit-UI (`@nethserver/ns8-ui-lib` / Carbon Design System).
  - Mehrsprachigkeit (i18n: DE / EN).
  - Vollständige Dokumentation, GitHub Actions CI/CD (`ghcr.io` + NS8-Software-Repository-Metadaten) und automatisierte Tests.

## 4. Erfolgskriterium (Success)
Ein NS8-Administrator installiert `ns8-okd` aus dem Software Center, vergibt eine Domain, bindet optional per Klick weitere NS8-Nodes als Worker ein und kann innerhalb weniger Minuten in der **OKD Web Console** Anwendungen per Helm oder OperatorHub (OLM) deployen und über `*.apps.<domain>` erreichen.

## 5. Harte Rahmenbedingung (Constraint)
**100 % containerisiert innerhalb des NS8-Ökosystems:** Keine Modifikationen oder Paketinstallationen am NS8-Host-OS (kein `open-iscsi`, kein KVM/libvirt am Host), volle Kompatibilität mit Debian 12 und Rocky Linux 9.

## 6. Bewusst NICHT im Umfang (Out of Scope für v1)
- Vollständiges Upstream-OKD 4 auf CentOS Stream CoreOS / Fedora CoreOS in KVM/QEMU-VMs.
- 3-Node-HA-Control-Plane mit embedded etcd-Quorum.
- OpenShift-proprietäre Build-Pipelines (`BuildConfig` / Source-to-Image S2I).
- Verteilter replizierter Block-Storage auf Host-Kernel/iSCSI-Basis (z. B. Longhorn, Rook/Ceph).
