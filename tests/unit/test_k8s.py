"""Unit tests for okd.k8s."""

from __future__ import annotations

import json
import subprocess
import time
from unittest.mock import MagicMock

import pytest
import yaml

from okd import config, k8s


class TestWaitForApiReady:
    def test_ready_on_first_attempt(self, monkeypatch: pytest.MonkeyPatch) -> None:
        mock_run = MagicMock(return_value=subprocess.CompletedProcess([], 0, "ok\n", ""))
        monkeypatch.setattr(subprocess, "run", mock_run)

        assert k8s.wait_for_api_ready("okd1", timeout_seconds=10, poll_interval=0.01) is True
        assert mock_run.call_count == 1
        assert mock_run.call_args.args[0] == [
            "podman",
            "exec",
            "okd1-k3s",
            "kubectl",
            "get",
            "--raw",
            "/readyz",
        ]

    def test_ready_after_retries_and_errors(self, monkeypatch: pytest.MonkeyPatch) -> None:
        responses = [
            subprocess.TimeoutExpired(cmd="kubectl", timeout=15),
            subprocess.CompletedProcess([], 1, "", "connection refused"),
            subprocess.CompletedProcess([], 0, "ok", ""),
        ]

        def fake_run(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
            item = responses.pop(0)
            if isinstance(item, BaseException):
                raise item
            return item

        monkeypatch.setattr(subprocess, "run", fake_run)
        monkeypatch.setattr(time, "sleep", lambda _: None)

        assert k8s.wait_for_api_ready("okd1", timeout_seconds=30, poll_interval=0.1) is True
        assert responses == []

    def test_timeout_returns_false(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            subprocess,
            "run",
            MagicMock(return_value=subprocess.CompletedProcess([], 1, "", "not ready")),
        )
        # Simulate monotonic clock advancing past deadline
        ticks = iter([0.0, 1.0, 5.0])
        monkeypatch.setattr(time, "monotonic", lambda: next(ticks))
        monkeypatch.setattr(time, "sleep", lambda _: None)

        assert k8s.wait_for_api_ready("okd1", timeout_seconds=2, poll_interval=1.0) is False

    def test_fail_fast_when_k3s_container_exited(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if cmd[:2] == ["podman", "exec"]:
                return subprocess.CompletedProcess(cmd, 125, "", "container not running")
            if cmd[:2] == ["podman", "inspect"]:
                return subprocess.CompletedProcess(cmd, 0, "false\n", "")
            if cmd[:2] == ["podman", "logs"]:
                return subprocess.CompletedProcess(cmd, 0, "fatal: cgroup error\n", "")
            raise AssertionError(f"Unexpected cmd: {cmd}")

        monkeypatch.setattr(subprocess, "run", fake_run)
        ticks = iter([0.0, 12.0])
        monkeypatch.setattr(time, "monotonic", lambda: next(ticks))
        monkeypatch.setattr(time, "sleep", lambda _: None)

        assert (
            k8s.wait_for_api_ready(
                "okd1",
                timeout_seconds=180,
                poll_interval=2.0,
                fail_fast_grace_seconds=10.0,
            )
            is False
        )
        captured = capsys.readouterr()
        assert "is not running" in captured.err
        assert "fatal: cgroup error" in captured.err


class TestGetNodes:
    def test_get_nodes_parses_control_plane_and_worker(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        k8s_response = {
            "items": [
                {
                    "metadata": {
                        "name": "ns8-node1",
                        "labels": {
                            "node-role.kubernetes.io/control-plane": "true",
                        },
                    },
                    "status": {
                        "conditions": [{"type": "Ready", "status": "True"}],
                        "addresses": [{"type": "InternalIP", "address": "10.5.4.1"}],
                        "nodeInfo": {"kubeletVersion": "v1.31.4+k3s1"},
                        "capacity": {"cpu": "4", "memory": "8123456Ki"},
                    },
                },
                {
                    "metadata": {
                        "name": "ns8-node2",
                        "labels": {},
                    },
                    "status": {
                        "conditions": [{"type": "Ready", "status": "False"}],
                        "addresses": [{"type": "InternalIP", "address": "10.5.4.2"}],
                        "nodeInfo": {"kubeletVersion": "v1.31.4+k3s1"},
                        "capacity": {"cpu": "2", "memory": "4096000Ki"},
                    },
                },
            ]
        }
        monkeypatch.setattr(
            subprocess,
            "run",
            MagicMock(return_value=subprocess.CompletedProcess([], 0, json.dumps(k8s_response), "")),
        )

        nodes = k8s.get_nodes("okd1")
        assert nodes == [
            {
                "name": "ns8-node1",
                "k8s_role": "control-plane",
                "status": "Ready",
                "version": "v1.31.4+k3s1",
                "internal_ip": "10.5.4.1",
                "cpu": "4",
                "memory": "8123456Ki",
            },
            {
                "name": "ns8-node2",
                "k8s_role": "worker",
                "status": "NotReady",
                "version": "v1.31.4+k3s1",
                "internal_ip": "10.5.4.2",
                "cpu": "2",
                "memory": "4096000Ki",
            },
        ]

    def test_get_nodes_failure_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            subprocess,
            "run",
            MagicMock(return_value=subprocess.CompletedProcess([], 1, "", "api unreachable")),
        )
        with pytest.raises(RuntimeError, match="api unreachable"):
            k8s.get_nodes("okd1")


class TestDrainAndDeleteNode:
    def test_drain_and_delete_success(self, monkeypatch: pytest.MonkeyPatch) -> None:
        mock_run = MagicMock(
            side_effect=[
                subprocess.CompletedProcess([], 0, "node/ns8-node2 drained\n", ""),
                subprocess.CompletedProcess([], 0, 'node "ns8-node2" deleted\n', ""),
            ]
        )
        monkeypatch.setattr(subprocess, "run", mock_run)

        result = k8s.drain_and_delete_node("okd1", "ns8-node2", timeout_seconds=90)
        assert result["node_name"] == "ns8-node2"
        assert result["drained"] is True
        assert result["deleted"] is True
        assert mock_run.call_count == 2
        assert "--ignore-daemonsets" in mock_run.call_args_list[0].args[0]
        assert "--delete-emptydir-data" in mock_run.call_args_list[0].args[0]
        assert "--timeout=90s" in mock_run.call_args_list[0].args[0]
        assert mock_run.call_args_list[1].args[0][-3:] == ["delete", "node", "ns8-node2"]

    def test_drain_failure_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            subprocess,
            "run",
            MagicMock(return_value=subprocess.CompletedProcess([], 1, "", "pdb blocked")),
        )
        with pytest.raises(RuntimeError, match="Failed to drain"):
            k8s.drain_and_delete_node("okd1", "ns8-node2")

    def test_delete_failure_raises(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(
            subprocess,
            "run",
            MagicMock(
                side_effect=[
                    subprocess.CompletedProcess([], 0, "drained", ""),
                    subprocess.CompletedProcess([], 1, "", "not found"),
                ]
            ),
        )
        with pytest.raises(RuntimeError, match="Failed to delete"):
            k8s.drain_and_delete_node("okd1", "ns8-node2")

    def test_invalid_node_name_raises(self) -> None:
        with pytest.raises(ValueError):
            k8s.drain_and_delete_node("okd1", "bad node; rm -rf /")
        with pytest.raises(ValueError):
            k8s.drain_and_delete_node("", "ns8-node2")


class TestBuildExternalKubeconfig:
    def test_rewrites_server_and_preserves_certs(self, sample_raw_kubeconfig: str) -> None:
        out = k8s.build_external_kubeconfig(
            sample_raw_kubeconfig,
            endpoint_host="okd.example.com",
            cluster_name="ns8-okd",
        )
        assert "\r" not in out
        parsed = yaml.safe_load(out)
        assert parsed["current-context"] == "ns8-okd"
        assert parsed["clusters"][0]["name"] == "ns8-okd"
        assert parsed["clusters"][0]["cluster"]["server"] == "https://okd.example.com:6443"
        assert parsed["clusters"][0]["cluster"]["certificate-authority-data"].startswith("LS0t")
        assert parsed["users"][0]["name"] == "ns8-okd-admin"
        assert parsed["users"][0]["user"]["client-certificate-data"].startswith("LS0t")
        assert parsed["contexts"][0]["context"]["cluster"] == "ns8-okd"
        assert parsed["contexts"][0]["context"]["user"] == "ns8-okd-admin"

    def test_endpoint_variants_and_fallback_yaml(
        self,
        sample_raw_kubeconfig: str,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        out_port = k8s.build_external_kubeconfig(sample_raw_kubeconfig, "10.5.4.1:7443")
        assert "https://10.5.4.1:7443" in out_port

        out_scheme = k8s.build_external_kubeconfig(sample_raw_kubeconfig, "https://okd.example.com")
        assert "https://okd.example.com:6443" in out_scheme

        # Test without PyYAML installed
        monkeypatch.setattr(config, "_yaml", None)
        out_fallback = k8s.build_external_kubeconfig(sample_raw_kubeconfig, "10.5.4.1")
        parsed = yaml.safe_load(out_fallback)
        assert parsed["clusters"][0]["cluster"]["server"] == "https://10.5.4.1:6443"
        assert parsed["current-context"] == "ns8-okd"

    def test_invalid_inputs_raise(self) -> None:
        with pytest.raises(ValueError):
            k8s.build_external_kubeconfig("", "okd.example.com")
        with pytest.raises(ValueError):
            k8s.build_external_kubeconfig("apiVersion: v1\nkind: Config\n", "okd.example.com")
        with pytest.raises(ValueError):
            k8s.build_external_kubeconfig("clusters: []\n", "")


class TestReconcileFailedBootstrapWorkloads:
    def test_reconciles_olm_metrics_server_and_ingress_helm_job(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls: list[list[str]] = []

        olm_jobs_json = json.dumps(
            {
                "items": [
                    {
                        "metadata": {"name": "ns8-okd-olm-install-v0-46-0"},
                        "status": {
                            "conditions": [{"type": "Failed", "status": "True"}],
                        },
                    }
                ]
            }
        )
        ks_pods_json = json.dumps(
            {
                "items": [
                    {
                        "metadata": {"name": "metrics-server-abc12"},
                        "status": {
                            "containerStatuses": [
                                {"state": {"waiting": {"reason": "CrashLoopBackOff"}}}
                            ]
                        },
                    },
                    {
                        "metadata": {"name": "helm-install-ingress-nginx-xyz99"},
                        "status": {
                            "containerStatuses": [
                                {"state": {"terminated": {"exitCode": 1, "reason": "Error"}}}
                            ]
                        },
                    },
                ]
            }
        )
        ks_jobs_json = json.dumps(
            {
                "items": [
                    {
                        "metadata": {"name": "helm-install-ingress-nginx"},
                        "status": {"conditions": []},
                    }
                ]
            }
        )

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            args = cmd[4:]  # after podman exec okd1-k3s kubectl
            if args == ["-n", "olm", "get", "jobs", "-o", "json"]:
                return subprocess.CompletedProcess(cmd, 0, olm_jobs_json, "")
            if args == ["-n", "kube-system", "get", "pods", "-o", "json"]:
                return subprocess.CompletedProcess(cmd, 0, ks_pods_json, "")
            if args == ["-n", "kube-system", "logs", "metrics-server-abc12", "--tail=30"]:
                return subprocess.CompletedProcess(
                    cmd, 0, "", "error reading /tmp/apiserver.key: EOF\n"
                )
            if args == ["-n", "kube-system", "get", "jobs", "-o", "json"]:
                return subprocess.CompletedProcess(cmd, 0, ks_jobs_json, "")
            return subprocess.CompletedProcess(cmd, 0, "ok\n", "")

        monkeypatch.setattr(subprocess, "run", fake_run)

        result = k8s.reconcile_failed_bootstrap_workloads("okd1")
        assert result == {
            "deleted_jobs": [
                "olm/ns8-okd-olm-install-v0-46-0",
                "kube-system/helm-install-ingress-nginx",
            ],
            "deleted_pods": [
                "kube-system/metrics-server-abc12",
            ],
        }
        assert [
            "podman",
            "exec",
            "okd1-k3s",
            "kubectl",
            "apply",
            "-f",
            "/var/lib/rancher/k3s/server/manifests/20-olm.yaml",
        ] in calls

    def test_leaves_healthy_workloads_untouched_and_survives_errors(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def fake_healthy(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            return subprocess.CompletedProcess(cmd, 0, '{"items": []}', "")

        monkeypatch.setattr(subprocess, "run", fake_healthy)
        assert k8s.reconcile_failed_bootstrap_workloads("okd1") == {
            "deleted_jobs": [],
            "deleted_pods": [],
        }

        # Never raises on subprocess/OS errors
        def fake_err(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            raise OSError("podman missing")

        monkeypatch.setattr(subprocess, "run", fake_err)
        assert k8s.reconcile_failed_bootstrap_workloads("okd1") == {
            "deleted_jobs": [],
            "deleted_pods": [],
        }

    def test_reconciles_unready_restarting_metrics_server_via_previous_logs(
        self,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        ks_pods_json = json.dumps(
            {
                "items": [
                    {
                        "metadata": {"name": "metrics-server-restarting"},
                        "status": {
                            "containerStatuses": [
                                {"ready": False, "restartCount": 3, "state": {"running": {}}}
                            ]
                        },
                    }
                ]
            }
        )

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            args = cmd[4:]
            if args == ["-n", "kube-system", "get", "pods", "-o", "json"]:
                return subprocess.CompletedProcess(cmd, 0, ks_pods_json, "")
            if args == ["-n", "kube-system", "logs", "metrics-server-restarting", "--tail=30"]:
                return subprocess.CompletedProcess(cmd, 0, "starting up...\n", "")
            if args == ["-n", "kube-system", "logs", "metrics-server-restarting", "--previous", "--tail=30"]:
                return subprocess.CompletedProcess(
                    cmd, 0, "", "error reading /tmp/apiserver.key: EOF\n"
                )
            if args == ["-n", "olm", "get", "jobs", "-o", "json"] or args == [
                "-n",
                "kube-system",
                "get",
                "jobs",
                "-o",
                "json",
            ]:
                return subprocess.CompletedProcess(cmd, 0, '{"items": []}', "")
            return subprocess.CompletedProcess(cmd, 0, "ok\n", "")

        monkeypatch.setattr(subprocess, "run", fake_run)
        result = k8s.reconcile_failed_bootstrap_workloads("okd1")
        assert result == {
            "deleted_jobs": [],
            "deleted_pods": ["kube-system/metrics-server-restarting"],
        }
