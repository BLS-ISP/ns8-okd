# `ns8-okd` Administrator & User Guide

This guide covers planning, installation, DNS & TLS configuration, 1-click multi-node scaling, NS8 LDAP/AD Single Sign-On, shared `ReadWriteMany` NFS storage, CLI (`kubectl` / `helm`) access, and backup/restore for **`ns8-okd`** on NethServer 8.

---

## 1. Prerequisites & Sizing

| Resource | Minimum (Single-Node) | Recommended (Control Plane + Workloads) |
|---|---|---|
| **NS8 Core** | `>= 3.0.0` (Debian 12 or Rocky Linux 9) | Latest NS8 stable |
| **CPU** | 2 vCPUs | 4+ vCPUs |
| **Free RAM** | 2 GB | 4–8 GB |
| **Disk Space** | 20 GB free under `/var/lib/nethserver` | 50+ GB SSD |

> **Zero Host Packages:** `ns8-okd` runs as a rootfull container module (`org.nethserver.rootfull=1`, max 1 instance per node). You do **not** need to install `nfs-common`, `open-iscsi`, `kubectl`, or `libvirt` on the NS8 host OS.

---

## 2. DNS Records & Wildcard TLS

`ns8-okd` integrates directly with **NS8 Traefik** so ports `80` and `443` remain exclusively owned by NS8 and all other NS8 applications continue operating normally.

### Required DNS Records

Assume your NS8 Control Plane node is reachable at public/LAN IP `203.0.113.10` and your chosen Console Hostname is `okd.example.com`:

| Record Type | Hostname | Target | Purpose |
|---|---|---|---|
| `A` / `AAAA` | `okd.example.com` | `203.0.113.10` | OKD Web Console (`/`) and Dex OIDC (`/dex`) |
| `A` / `AAAA` (or `CNAME`) | `*.apps.okd.example.com` | `203.0.113.10` | All Kubernetes `Ingress` web applications |

> You may customize the Apps Domain in **Settings** (for example `apps.example.com` instead of `apps.okd.example.com`). Ensure your wildcard DNS record matches `*.<apps_domain>`.

### TLS Certificates (Let's Encrypt vs. Wildcard Certificate)

1. **Console & Dex (`okd.example.com`):**
   - Enable **Request Let's Encrypt certificate** in **OKD → Settings**.
   - NS8 Traefik automatically obtains and renews a valid TLS certificate via HTTP-01 / TLS-ALPN-01.
2. **Wildcard Apps Domain (`*.apps.okd.example.com`):**
   - `ns8-okd` manages a Traefik v3 dynamic route file at `/home/<traefik_instance>/.config/state/configs/<module_id>-apps.yml` using `HostRegexp` and `tls: {}`, forwarding to in-cluster `ingress-nginx` on `127.0.0.1` (avoiding any port 80/443 conflicts).
   - Because NS8 Traefik's built-in Let's Encrypt uses HTTP-01/TLS-ALPN-01 (which cannot issue wildcard `*.` certificates), this wildcard route uses NS8 Traefik's uploaded wildcard certificate or default certificate.
   - **To serve trusted HTTPS for all `*.apps.*` workloads:**
     1. Obtain a wildcard certificate for `*.apps.okd.example.com` (for example via DNS-01 using Certbot/acme.sh or your internal CA).
     2. In NS8 Cluster Admin, go to **Settings → TLS certificates → Upload certificate** and select the Control Plane node.
     3. Upload the wildcard certificate and private key. NS8 Traefik automatically serves it for any hostname matching `*.apps.okd.example.com` via SNI!
   - Without a custom wildcard certificate, NS8 Traefik serves its default certificate for `*.apps.*` routes.

---

## 3. Initial 1-Click Setup (Single-Node)

1. Install the module from the NS8 Software Center by adding the BLS-ISP NethForge repository URL `https://raw.githubusercontent.com/BLS-ISP/ns8-nethforge/repomd/ns8/updates/` (under **Settings → Software repositories**), or install directly via CLI:
   ```bash
   add-module ghcr.io/bls-isp/okd:latest 1
   ```
2. Open **Cluster Admin → Applications → OKD → Settings**.
3. Configure:
   - **Console Hostname:** e.g. `okd.example.com`
   - **Apps Domain:** defaults to `apps.okd.example.com`
   - **Request Let's Encrypt certificate:** `On` (when publicly reachable)
   - **Force HTTPS:** `On`
4. Click **Save**.
   - `ns8-okd` validates that the hostname is not already used by another Traefik route.
   - Starts `k3s` (`server`), deploys `ingress-nginx` (bound strictly to `127.0.0.1`), installs **OLM v0.46.0 / OperatorHub**, starts **Dex OIDC** and the **OKD Web Console**, and waits until the Kubernetes API is ready.
5. Open **Status**:
   - Click **Open OKD Web Console**.
   - Copy the auto-generated **Local Admin Username** (`admin`) and **Password** to log in immediately via Dex.

---

## 4. 1-Click Multi-Node Worker Rollout

You can scale your cluster across additional NS8 cluster nodes without etcd quorum complexity — `ns8-okd` connects worker nodes (`agent` role) to the Control Plane (`server` role) over the encrypted **NS8 WireGuard mesh (`wg0`)**.

### Adding a Worker Node

1. Open the Control Plane instance (`okd1`) in NS8 Cluster Admin and go to **Nodes**.
2. Click **Add Worker Node**.
3. Select an available NS8 cluster node that does not yet host an `okd` module.
4. Click **Add**. The NS8 UI automatically:
   - Installs a new `okd` instance on the target node (`add-module`),
   - Fetches the Control Plane WireGuard URL (`https://<wg_ip>:6443`) and `join_token` via `get-credentials`,
   - Configures the worker instance with `role: "agent"` (`configure-module`).
5. Within 1–2 minutes, the new node appears in the **Nodes** table with status **`Ready`**.

### Removing a Worker Node Safely

1. In **Nodes**, click **Remove** on the target worker row.
2. `ns8-okd` automatically executes:
   - `drain-node` on the Control Plane (`kubectl drain --ignore-daemonsets --delete-emptydir-data` followed by `kubectl delete node`),
   - `remove-module` on the worker's NS8 node to stop and remove its container and systemd unit cleanly.

---

## 5. NS8 LDAP / Active Directory SSO via Dex

By default, Dex provides the local `admin` account (`staticPasswords`). You can additionally enable Single Sign-On against any NS8 **Samba Active Directory** or **OpenLDAP** user domain:

1. In **OKD → Settings**, select your **NS8 User Domain** from the dropdown (populated via NS8 `list-user-domains`).
2. Set **Kubernetes Admin Group** (default: `Domain Admins` for Active Directory). Any user in this LDAP/AD group is automatically granted `cluster-admin` privileges via the managed `ClusterRoleBinding`.
3. Click **Save**.
   - `ns8-okd` queries NS8's internal `ldapproxy` endpoint (`127.0.0.1:<port>`), renders the Dex LDAP connector in `dex/config.yaml`, and restarts Dex and the OKD Console.
4. When logging into the OKD Web Console, users can choose between **Local Admin** and **NS8 Directory (LDAP/AD)**.

> **Fallback Safety:** Even with LDAP/AD enabled, the local `admin` login remains available as a break-glass account unless disabled.

---

## 6. Shared `ReadWriteMany` Storage (Userspace NFS)

By default, every cluster includes `local-path` (`ReadWriteOnce`) for single-node persistent volumes. To share persistent volumes across pods scheduled on **different nodes** (`ReadWriteMany`):

1. Enable **Shared NFS Storage (`okd-nfs-rwx`)** in **OKD → Settings** and click **Save**.
2. `ns8-okd` starts a containerized userspace NFSv4 server (`nfs-ganesha`) bound **strictly to the Control Plane's WireGuard IP (`${WG_IP}:${TCP_PORT_NFS}`)** and auto-deploys Kubernetes **`csi-driver-nfs` (`v4.13.6`)** plus the `okd-nfs-rwx` `StorageClass`.
3. Request an RWX volume in any namespace:

```yaml
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: shared-assets
spec:
  accessModes:
    - ReadWriteMany
  storageClassName: okd-nfs-rwx
  resources:
    requests:
      storage: 10Gi
```

All NFS data is stored inside `/var/lib/nethserver/<module_id>/state/nfs-data` and is automatically included in NS8 Restic backups.

---

## 7. Deploying Apps Under `*.apps.<domain>`

Standard Kubernetes `Ingress` objects using `ingressClassName: nginx` are automatically exposed via NS8 Traefik:

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: my-webapp
  namespace: default
spec:
  ingressClassName: nginx
  rules:
    - host: webapp.apps.okd.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: my-webapp
                port:
                  number: 80
```

You can deploy applications through:
- **OKD Web Console → +Add / Helm Charts**
- **OKD Web Console → Operators → OperatorHub** (powered by OLM)
- **`kubectl` / `helm` CLI** using the downloaded `kubeconfig`

---

## 8. Kubeconfig & External API Access (`:6443`)

1. Open **OKD → Status** and click **Download kubeconfig**.
2. Save the file (e.g. `~/.kube/ns8-okd.yaml`) and run:
   ```bash
   export KUBECONFIG=~/.kube/ns8-okd.yaml
   kubectl get nodes
   kubectl get pods -A
   ```
3. **Firewall Note (Port 6443):**
   - For security, **External Kubernetes API access (TCP 6443)** is **disabled by default** — the API listens on the internal WireGuard/node interface.
   - If you need to run `kubectl` from a workstation outside the NS8 WireGuard network, enable **Open External Kubernetes API (TCP 6443)** in **OKD → Settings**. `ns8-okd` uses NS8 `fwadm` to open TCP 6443 and includes your Console Hostname as a TLS SAN on the API server certificate.
   - For direct troubleshooting on the NS8 Control Plane host via SSH:
     ```bash
     podman exec okd1-k3s kubectl get nodes
     ```

---

## 9. Backup, Restore & Clean Removal

### NS8 Restic Backup

`ns8-okd` supports standard NS8 scheduled cluster backups (**Cluster Admin → Backup**):

- Before Restic reads the state directory, `imageroot/bin/module-dump-state` performs a consistent online SQLite backup (`sqlite3.Connection.backup()`) of k3s's `state.db` into `state/backup/k3s-state.db`.
- `imageroot/etc/state-include.conf` backs up:
  - `state/environment` and `state/secrets.env` (`0600` module credentials)
  - `state/backup/` (consistent `k3s-state.db`, `dex.db`, and `k3s-token` snapshots)
  - `state/k3s/server/tls`, `state/k3s/server/cred`
  - `state/dex`
  - `state/local-path`
  - `state/nfs-data`
- After backup completion, `imageroot/bin/module-cleanup-state` removes temporary snapshot files.

### Restore & Clone

Restore an `okd` Control Plane instance via **Cluster Admin → Backup → Restore**:
- `restore-module/06copyenv` restores environment variables and the SQLite state snapshot, flushing via `agent.dump_env()`.
- `restore-module/50configure` re-registers NS8 Traefik routes, updates WireGuard/node IP bindings, and restarts all services.
- Note: Worker (`agent`) nodes are stateless with respect to cluster state; after restoring a Control Plane to a new node, re-join workers from the **Nodes** tab if their Control Plane IP changed.

### Clean Removal

Removing an `okd` instance via NS8 Software Center or `remove-module --no-preserve <module_id>` executes `destroy-module/20destroy`, which:
1. Stops, disables, and removes all `/etc/systemd/system/<module_id>-*.service` units,
2. Removes all `<module_id>-*` Podman containers,
3. Deletes NS8 Traefik routes (`<module_id>-console`, `<module_id>-dex`) and removes the managed wildcard Traefik dynamic config (`<module_id>-apps.yml`),
4. Closes TCP `6443` in NS8 `fwadm` (`remove-public-service`) if external API access was enabled and unbinds user domains.

---

## 10. Troubleshooting

| Symptom | Diagnostic Command on NS8 Node |
|---|---|
| Service fails to start | `systemctl status okd1-k3s okd1-dex okd1-console` and `journalctl -u okd1-k3s -n 100` |
| OIDC login redirect error | `curl -ksS https://<console-host>/dex/.well-known/openid-configuration` |
| Ingress returns 404 or 502 | `podman exec okd1-k3s kubectl -n ingress-nginx get pods,svc` |
| Worker stuck in `NotReady` | Check WireGuard connectivity (`ping <wg_ip>`) and `journalctl -u okd2-k3s -n 100` on worker node |
| RWX PVC stuck `Pending` | Verify `nfs_enabled=true`, `systemctl status okd1-nfs`, and `podman exec okd1-k3s kubectl -n kube-system get pods -l app.kubernetes.io/name=csi-driver-nfs` |
