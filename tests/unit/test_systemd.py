"""Unit tests for okd.systemd."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from okd import DEFAULT_IMAGES, systemd


class TestRenderUnitFiles:
    def test_render_server_units_without_nfs(
        self,
        tmp_path: Path,
        sample_server_env: dict[str, str],
    ) -> None:
        state_dir = tmp_path / "state"
        systemd_dir = tmp_path / "systemd"

        # Pre-create stale NFS unit to verify cleanup when NFS is disabled
        systemd_dir.mkdir(parents=True)
        stale_nfs = systemd_dir / "okd1-nfs.service"
        stale_nfs.write_text("stale", encoding="utf-8")

        written = systemd.render_unit_files(
            module_id="okd1",
            role="server",
            state_dir=state_dir,
            env=sample_server_env,
            systemd_dir=systemd_dir,
        )

        assert [p.name for p in written] == [
            "okd1-k3s.service",
            "okd1-dex.service",
            "okd1-console.service",
        ]
        assert not stale_nfs.exists()

        # Verify OIDC client secret file was written
        secret_file = state_dir / "dex" / "oidc-client-secret"
        assert secret_file.exists()
        assert secret_file.read_text(encoding="utf-8") == "super-secret-oidc-client-token"

        for unit_path in written:
            raw = unit_path.read_bytes()
            assert b"\r" not in raw, f"CRLF detected in {unit_path.name}"
            text = raw.decode("utf-8")
            assert "--pull=missing" in text
            assert "--pull=always" not in text

        dex_text = (systemd_dir / "okd1-dex.service").read_text(encoding="utf-8")
        assert "--publish 127.0.0.1:20002:5556" in dex_text
        assert DEFAULT_IMAGES["dex"] in dex_text

        console_text = (systemd_dir / "okd1-console.service").read_text(encoding="utf-8")
        assert "--publish 127.0.0.1:20001:9000" in console_text
        assert "ExecStartPre=" in console_text
        assert "/readyz" in console_text
        assert "--base-address=https://okd.example.com" in console_text
        assert "--user-auth-oidc-issuer-url=https://okd.example.com/dex" in console_text
        assert DEFAULT_IMAGES["console"] in console_text

        k3s_text = (systemd_dir / "okd1-k3s.service").read_text(encoding="utf-8")
        assert "server --config=/etc/rancher/k3s/config.yaml" in k3s_text
        assert DEFAULT_IMAGES["k3s"] in k3s_text

    def test_render_server_units_with_nfs_and_image_overrides(
        self,
        tmp_path: Path,
        sample_server_env: dict[str, str],
    ) -> None:
        env = dict(sample_server_env)
        env["OKD_NFS_ENABLED"] = "true"
        env["NFS_GANESHA_IMAGE"] = "quay.io/nfs-ganesha/nfs-ganesha:v5.9"

        written = systemd.render_unit_files(
            module_id="okd1",
            role="server",
            state_dir=tmp_path / "state",
            env=env,
            systemd_dir=tmp_path / "systemd",
        )
        assert [p.name for p in written] == [
            "okd1-k3s.service",
            "okd1-dex.service",
            "okd1-console.service",
            "okd1-nfs.service",
        ]

        nfs_text = (tmp_path / "systemd" / "okd1-nfs.service").read_text(encoding="utf-8")
        assert "--publish 10.5.4.1:20004:20004/tcp" in nfs_text
        assert "/ganesha/ganesha.conf:/etc/ganesha/ganesha.conf:ro,Z" in nfs_text
        assert "127.0.0.1" not in nfs_text
        assert "--pull=missing" in nfs_text
        assert "--pull=always" not in nfs_text
        assert "quay.io/nfs-ganesha/nfs-ganesha:v5.9" in nfs_text

    def test_render_agent_units_cleans_server_units(
        self,
        tmp_path: Path,
        sample_server_env: dict[str, str],
    ) -> None:
        systemd_dir = tmp_path / "systemd"
        systemd_dir.mkdir(parents=True)
        for suffix in ("dex", "console", "nfs"):
            (systemd_dir / f"okd2-{suffix}.service").write_text("old", encoding="utf-8")

        written = systemd.render_unit_files(
            module_id="okd2",
            role="agent",
            state_dir=tmp_path / "state",
            env=sample_server_env,
            systemd_dir=systemd_dir,
        )
        assert [p.name for p in written] == ["okd2-k3s.service"]
        for suffix in ("dex", "console", "nfs"):
            assert not (systemd_dir / f"okd2-{suffix}.service").exists()

        agent_text = written[0].read_text(encoding="utf-8")
        assert "agent --config=/etc/rancher/k3s/agent-config.yaml" in agent_text
        assert "--pull=missing" in agent_text
        assert "--pull=always" not in agent_text

    def test_render_unit_files_validation(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):
            systemd.render_unit_files("", "server", tmp_path, {}, tmp_path)
        with pytest.raises(ValueError):
            systemd.render_unit_files("okd1", "master", tmp_path, {}, tmp_path)


class TestServiceLifecycle:
    def test_enable_and_restart_server_without_nfs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        calls: list[list[str]] = []

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            calls.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(subprocess, "run", fake_run)
        systemd.enable_and_restart_services("okd1", "server", nfs_enabled=False)

        assert calls[0] == ["systemctl", "daemon-reload"]
        assert ["systemctl", "disable", "--now", "okd1-nfs.service"] in calls
        for svc in ("okd1-k3s.service", "okd1-dex.service", "okd1-console.service"):
            assert ["systemctl", "enable", svc] in calls
            assert ["systemctl", "restart", svc] in calls

    def test_enable_and_restart_server_with_nfs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        mock_run = MagicMock(return_value=subprocess.CompletedProcess([], 0, "", ""))
        monkeypatch.setattr(subprocess, "run", mock_run)

        systemd.enable_and_restart_services("okd1", "server", nfs_enabled=True)
        cmds = [call.args[0] for call in mock_run.call_args_list]
        assert ["systemctl", "enable", "okd1-nfs.service"] in cmds
        assert ["systemctl", "restart", "okd1-nfs.service"] in cmds

    def test_enable_and_restart_agent(self, monkeypatch: pytest.MonkeyPatch) -> None:
        mock_run = MagicMock(return_value=subprocess.CompletedProcess([], 0, "", ""))
        monkeypatch.setattr(subprocess, "run", mock_run)

        systemd.enable_and_restart_services("okd2", "agent", nfs_enabled=False)
        cmds = [call.args[0] for call in mock_run.call_args_list]
        assert cmds == [
            ["systemctl", "daemon-reload"],
            ["systemctl", "enable", "okd2-k3s.service"],
            ["systemctl", "restart", "okd2-k3s.service"],
        ]

    def test_enable_and_restart_validation(self) -> None:
        with pytest.raises(ValueError):
            systemd.enable_and_restart_services("", "server")
        with pytest.raises(ValueError):
            systemd.enable_and_restart_services("okd1", "unknown")

    def test_stop_and_remove_services(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        for name in ("okd1-k3s.service", "okd1-dex.service", "okd1-console.service"):
            (tmp_path / name).write_text("[Unit]\n", encoding="utf-8")

        mock_run = MagicMock(return_value=subprocess.CompletedProcess([], 0, "", ""))
        monkeypatch.setattr(subprocess, "run", mock_run)

        removed = systemd.stop_and_remove_services("okd1", systemd_dir=tmp_path)
        assert removed == [
            "okd1-console.service",
            "okd1-dex.service",
            "okd1-k3s.service",
        ]
        assert list(tmp_path.iterdir()) == []

        cmds = [call.args[0] for call in mock_run.call_args_list]
        assert cmds[-1] == ["systemctl", "daemon-reload"]

    def test_stop_and_remove_empty_module_raises(self) -> None:
        with pytest.raises(ValueError):
            systemd.stop_and_remove_services("  ")
