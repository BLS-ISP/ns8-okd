"""Kubernetes CLI helpers (kubectl via podman exec) and kubeconfig builder."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from typing import Any

from okd.config import dump_yaml, load_yaml

_NODE_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?$")


def _k3s_container_name(module_id: str) -> str:
    cleaned = module_id.strip()
    if not cleaned:
        raise ValueError("module_id must not be empty")
    return f"{cleaned}-k3s"


def _kubectl_cmd(module_id: str, *args: str) -> list[str]:
    return [
        "podman",
        "exec",
        _k3s_container_name(module_id),
        "k3s",
        "kubectl",
        *args,
    ]


def _dump_k3s_container_logs(container_name: str, tail: int = 60) -> None:
    try:
        proc = subprocess.run(
            ["podman", "logs", "--tail", str(tail), container_name],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        output = (proc.stdout or "") + (proc.stderr or "")
        if output.strip():
            print(
                f"--- podman logs --tail {tail} {container_name} ---\n{output.rstrip()}",
                file=sys.stderr,
            )
    except (subprocess.SubprocessError, OSError):
        pass


def _is_k3s_container_running(container_name: str) -> bool | None:
    """Return ``True`` if running, ``False`` if exited/crashed, ``None`` if unknown."""
    try:
        proc = subprocess.run(
            ["podman", "inspect", "-f", "{{.State.Running}}", container_name],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if proc.returncode == 0:
            state = proc.stdout.strip().lower()
            if state == "true":
                return True
            if state == "false":
                return False
    except (subprocess.SubprocessError, OSError):
        pass
    return None


def wait_for_api_ready(
    module_id: str,
    timeout_seconds: int = 180,
    poll_interval: float = 2.0,
    fail_fast_grace_seconds: float = 10.0,
) -> bool:
    """Wait until the k3s Kubernetes API ``/readyz`` endpoint responds ``ok``.

    After ``fail_fast_grace_seconds``, inspects the k3s container state on failed
    polls; if the container has exited/crashed, immediately dumps its recent logs
    to ``sys.stderr`` and returns ``False`` instead of stalling until timeout.
    """
    container_name = _k3s_container_name(module_id)
    cmd = _kubectl_cmd(module_id, "get", "--raw", "/readyz")
    start = time.monotonic()
    deadline = start + max(0, timeout_seconds)

    while True:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and "ok" in proc.stdout.strip().lower():
                return True
        except (subprocess.SubprocessError, OSError):
            pass

        now = time.monotonic()
        if (now - start) >= fail_fast_grace_seconds:
            running = _is_k3s_container_running(container_name)
            if running is False:
                print(
                    f"ERROR: Container {container_name} is not running; aborting API readiness wait.",
                    file=sys.stderr,
                )
                _dump_k3s_container_logs(container_name)
                return False

        remaining = deadline - now
        if remaining <= 0:
            _dump_k3s_container_logs(container_name)
            return False
        time.sleep(min(poll_interval, remaining))


def get_nodes(module_id: str) -> list[dict[str, str]]:
    """Query ``kubectl get nodes -o json`` and return normalized node summaries."""
    cmd = _kubectl_cmd(module_id, "get", "nodes", "-o", "json")
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"kubectl get nodes failed (exit {proc.returncode}): {proc.stderr.strip()}"
        )

    payload = json.loads(proc.stdout or "{}")
    nodes: list[dict[str, str]] = []

    for item in payload.get("items", []):
        meta = item.get("metadata") or {}
        labels = meta.get("labels") or {}
        status_obj = item.get("status") or {}

        is_control_plane = (
            "node-role.kubernetes.io/control-plane" in labels
            or "node-role.kubernetes.io/master" in labels
        )
        k8s_role = "control-plane" if is_control_plane else "worker"

        node_status = "NotReady"
        for cond in status_obj.get("conditions") or []:
            if cond.get("type") == "Ready":
                node_status = "Ready" if cond.get("status") == "True" else "NotReady"
                break

        internal_ip = ""
        for addr in status_obj.get("addresses") or []:
            if addr.get("type") == "InternalIP":
                internal_ip = str(addr.get("address") or "")
                break

        node_info = status_obj.get("nodeInfo") or {}
        capacity = status_obj.get("capacity") or {}

        nodes.append(
            {
                "name": str(meta.get("name") or ""),
                "k8s_role": k8s_role,
                "status": node_status,
                "version": str(node_info.get("kubeletVersion") or ""),
                "internal_ip": internal_ip,
                "cpu": str(capacity.get("cpu") or ""),
                "memory": str(capacity.get("memory") or ""),
            }
        )

    return nodes


def drain_and_delete_node(
    module_id: str,
    node_name: str,
    timeout_seconds: int = 120,
) -> dict[str, Any]:
    """Drain workloads from a Kubernetes worker node and delete it from the cluster."""
    cleaned_node = node_name.strip().lower()
    if not cleaned_node or not _NODE_NAME_RE.match(cleaned_node):
        raise ValueError(f"Invalid Kubernetes node name: {node_name!r}")

    drain_timeout = max(10, int(timeout_seconds))
    drain_cmd = _kubectl_cmd(
        module_id,
        "drain",
        cleaned_node,
        "--ignore-daemonsets",
        "--delete-emptydir-data",
        "--force",
        f"--timeout={drain_timeout}s",
    )
    drain_proc = subprocess.run(
        drain_cmd,
        capture_output=True,
        text=True,
        timeout=drain_timeout + 30,
        check=False,
    )
    if drain_proc.returncode != 0:
        raise RuntimeError(
            f"Failed to drain node {cleaned_node!r} (exit {drain_proc.returncode}): "
            f"{drain_proc.stderr.strip()}"
        )

    delete_cmd = _kubectl_cmd(module_id, "delete", "node", cleaned_node)
    delete_proc = subprocess.run(
        delete_cmd,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if delete_proc.returncode != 0:
        raise RuntimeError(
            f"Failed to delete node {cleaned_node!r} (exit {delete_proc.returncode}): "
            f"{delete_proc.stderr.strip()}"
        )

    return {
        "node_name": cleaned_node,
        "drained": True,
        "deleted": True,
        "drain_output": drain_proc.stdout.strip(),
        "delete_output": delete_proc.stdout.strip(),
    }


def _format_server_endpoint(endpoint_host: str) -> str:
    host = endpoint_host.strip().rstrip("/")
    if not host:
        raise ValueError("endpoint_host must not be empty")
    if host.startswith(("https://", "http://")):
        # Append :6443 only if no explicit port is present after scheme
        after_scheme = host.split("://", 1)[1]
        if ":" not in after_scheme:
            return f"{host}:6443"
        return host
    if ":" in host and not host.startswith("["):
        return f"https://{host}"
    return f"https://{host}:6443"


def build_external_kubeconfig(
    raw_kubeconfig_yaml: str,
    endpoint_host: str,
    cluster_name: str = "ns8-okd",
) -> str:
    """Rewrite a k3s ``k3s.yaml`` kubeconfig for external admin download.

    Preserves the cluster CA and client certificate credentials while rewriting
    the API server endpoint to ``https://<endpoint_host>:6443`` and naming the
    cluster/context cleanly.
    """
    if not raw_kubeconfig_yaml or not raw_kubeconfig_yaml.strip():
        raise ValueError("raw_kubeconfig_yaml must not be empty")

    target_name = cluster_name.strip() or "ns8-okd"
    server_url = _format_server_endpoint(endpoint_host)

    parsed = load_yaml(raw_kubeconfig_yaml)
    if not isinstance(parsed, dict) or not parsed.get("clusters"):
        raise ValueError("Invalid kubeconfig YAML: missing 'clusters' section")

    for entry in parsed.get("clusters", []):
        if isinstance(entry, dict):
            entry["name"] = target_name
            cluster_obj = entry.get("cluster")
            if isinstance(cluster_obj, dict):
                cluster_obj["server"] = server_url

    user_name = f"{target_name}-admin"
    for entry in parsed.get("users", []):
        if isinstance(entry, dict):
            entry["name"] = user_name

    for entry in parsed.get("contexts", []):
        if isinstance(entry, dict):
            entry["name"] = target_name
            ctx_obj = entry.get("context")
            if isinstance(ctx_obj, dict):
                ctx_obj["cluster"] = target_name
                ctx_obj["user"] = user_name

    parsed["current-context"] = target_name

    return dump_yaml(parsed)
