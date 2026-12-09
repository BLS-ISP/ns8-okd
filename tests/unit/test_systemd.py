"""Unit tests for okd.systemd."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from okd import DEFAULT_IMAGES, config, systemd


class TestRenderUnitFiles:
    def test_render_server_units_without_nfs(
        self,
        tmp_path: Path,
        sample_server_env: dict[str, str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        state_dir = tmp_path / "state"
        systemd_dir = tmp_path / "systemd"

        # Pre-create stale NFS unit, existing dex config, and restored dex.db
        systemd_dir.mkdir(parents=True)
        stale_nfs = systemd_dir / "okd1-nfs.service"
        stale_nfs.write_text("stale", encoding="utf-8")
        (state_dir / "dex" / "data").mkdir(parents=True)
        dex_db = state_dir / "dex" / "data" / "dex.db"
        dex_db.write_bytes(b"sqlite-data")
        (state_dir / "dex" / "config.yaml").write_text("issuer: https://okd.example.com/dex\n", encoding="utf-8")

        chowned: list[Path] = []
        monkeypatch.setattr(systemd, "_chown_safe", lambda p, uid=1001, gid=1001: chowned.append(p))

        # Also test reading DEX_CLIENT_SECRET from secrets.env instead of env dict
        env = dict(sample_server_env)
        secret_val = env.pop("DEX_CLIENT_SECRET")
        config.write_secrets(state_dir, {"DEX_CLIENT_SECRET": secret_val})

        written = systemd.render_unit_files(
            module_id="okd1",
            role="server",
            state_dir=state_dir,
            env=env,
            systemd_dir=systemd_dir,
        )
        assert dex_db in chowned
        assert (state_dir / "dex" / "config.yaml") in chowned
        assert (state_dir / "console" / "oidc-client-secret") in chowned

        assert [p.name for p in written] == [
            "okd1-k3s.service",
            "okd1-dex.service",
            "okd1-console.service",
        ]
        assert not stale_nfs.exists()
        assert (state_dir / "cni").is_dir()
        assert (state_dir / "node-password").is_dir()
        assert (state_dir / "dex" / "data").is_dir()

        # Verify OIDC client secret & cookie session keys were written in state/console/
        secret_file = state_dir / "console" / "oidc-client-secret"
        assert secret_file.exists()
        assert secret_file.read_text(encoding="utf-8") == secret_val

        enc_key_file = state_dir / "console" / "cookie-encryption-key"
        auth_key_file = state_dir / "console" / "cookie-authentication-key"
        assert enc_key_file in chowned
        assert auth_key_file in chowned
        enc_bytes = enc_key_file.read_bytes()
        auth_bytes = auth_key_file.read_bytes()
        assert len(enc_bytes) == 32
        assert len(auth_bytes) == 64

        # Re-render preserves existing valid keys; wrong-length key is regenerated
        auth_key_file.write_bytes(b"short")
        systemd.render_unit_files("okd1", "server", state_dir, env, systemd_dir)
        assert enc_key_file.read_bytes() == enc_bytes
        assert len(auth_key_file.read_bytes()) == 64

        for unit_path in written:
            raw = unit_path.read_bytes()
            assert b"\r" not in raw, f"CRLF detected in {unit_path.name}"
            text = raw.decode("utf-8")
            assert "--pull=missing" in text
            assert "--pull=always" not in text
            assert "EnvironmentFile=-" in text
            assert "/agent.env" in text
            assert "/secrets.env" in text
            assert ":Z" not in text

        dex_text = (systemd_dir / "okd1-dex.service").read_text(encoding="utf-8")
        assert "--network=host" in dex_text
        assert "--publish" not in dex_text
        assert "/dex/data:/var/dex/data:z" in dex_text
        assert "/dex/config.yaml:/etc/dex/config.yaml:ro,z" in dex_text
        assert DEFAULT_IMAGES["dex"] in dex_text

        console_text = (systemd_dir / "okd1-console.service").read_text(encoding="utf-8")
        assert "--network=host" in console_text
        assert "--publish" not in console_text
        assert "--public-dir=/opt/bridge/static" in console_text
        assert "--listen=http://127.0.0.1:20001" in console_text
        assert "--add-host=okd.example.com:127.0.0.1" in console_text
        assert "--k8s-mode-off-cluster-endpoint=https://127.0.0.1:6443" in console_text
        assert "--k8s-mode-off-cluster-skip-verify-tls=true" in console_text
        assert "--user-auth-oidc-token-scopes=email,groups,profile" in console_text
        assert "--cookie-encryption-key-file=/etc/console/cookie-encryption-key" in console_text
        assert "--cookie-authentication-key-file=/etc/console/cookie-authentication-key" in console_text
        assert "--k8s-auth=oidc" not in console_text
        assert "--user-auth-oidc-ca-file" not in console_text
        assert "/console/oidc-client-secret:/etc/console/oidc-client-secret:ro,z" in console_text
        assert "/console/cookie-encryption-key:/etc/console/cookie-encryption-key:ro,z" in console_text
        assert "/console/cookie-authentication-key:/etc/console/cookie-authentication-key:ro,z" in console_text
        assert "/readyz" not in console_text
        assert DEFAULT_IMAGES["console"] in console_text

        k3s_text = (systemd_dir / "okd1-k3s.service").read_text(encoding="utf-8")
        assert "--cgroupns=host" in k3s_text
        assert "--security-opt label=disable" in k3s_text
        assert "--mount type=bind,src=/sys/fs/cgroup,dst=/sys/fs/cgroup,bind-propagation=rshared" in k3s_text
        assert "mount --make-rshared" in k3s_text
        assert "--tmpfs /run" in k3s_text
        assert "--tmpfs /var/run" in k3s_text
        assert "-v /lib/modules:/lib/modules:ro" in k3s_text
        assert "-v okd1-kubelet:/var/lib/kubelet:rshared,suid,dev,exec" in k3s_text
        assert "-v okd1-containerd:/var/lib/rancher/k3s/agent/containerd:suid,dev,exec" in k3s_text
        assert "-v okd1-local-path:/var/lib/rancher/k3s/storage:suid,dev,exec" in k3s_text
        assert "/cni:/var/lib/cni" in k3s_text
        assert "/node-password:/etc/rancher/node" in k3s_text
        assert "--add-host=okd.example.com:127.0.0.1" in k3s_text
        assert "server --config=/etc/rancher/k3s/config.yaml" in k3s_text
        assert DEFAULT_IMAGES["k3s"] in k3s_text

    def test_render_server_units_with_nfs_and_oidc_ca(
        self,
        tmp_path: Path,
        sample_server_env: dict[str, str],
    ) -> None:
        ca_src = tmp_path / "traefik-default.pem"
        ca_src.write_text("-----BEGIN CERTIFICATE-----\nTEST\n-----END CERTIFICATE-----\n", encoding="utf-8")

        env = dict(sample_server_env)
        env["OKD_NFS_ENABLED"] = "true"
        env["OKD_OIDC_CA_FILE"] = str(ca_src)
        env["OKD_BIND_IP"] = "10.5.4.2"
        env["OKD_TRAEFIK_WG_IP"] = "10.5.4.1"
        env["NFS_GANESHA_IMAGE"] = "docker.io/izdock/nfs-ganesha:15.12-25"

        state_dir = tmp_path / "state"
        systemd_dir = tmp_path / "systemd"
        written = systemd.render_unit_files(
            module_id="okd1",
            role="server",
            state_dir=state_dir,
            env=env,
            systemd_dir=systemd_dir,
        )
        assert [p.name for p in written] == [
            "okd1-k3s.service",
            "okd1-dex.service",
            "okd1-console.service",
            "okd1-nfs.service",
        ]

        # OIDC CA copied & wired into both k3s and console
        console_ca = state_dir / "console" / "oidc-ca.crt"
        k3s_ca = state_dir / "k3s" / "oidc-ca.crt"
        assert console_ca.is_file()
        assert k3s_ca.is_file()
        console_text = (systemd_dir / "okd1-console.service").read_text(encoding="utf-8")
        assert "--listen=http://10.5.4.2:20001" in console_text
        assert "--add-host=okd.example.com:10.5.4.1" in console_text
        assert "--user-auth-oidc-ca-file=/etc/console/oidc-ca.crt" in console_text
        assert "/console/oidc-ca.crt:/etc/console/oidc-ca.crt:ro,z" in console_text
        k3s_text = (systemd_dir / "okd1-k3s.service").read_text(encoding="utf-8")
        assert "--add-host=okd.example.com:10.5.4.1" in k3s_text
        assert "/k3s/oidc-ca.crt:/etc/rancher/k3s/oidc-ca.crt:ro" in k3s_text

        # Re-rendering when OKD_OIDC_CA_FILE already points to console/oidc-ca.crt must not raise SameFileError
        env_same = dict(env)
        env_same["OKD_OIDC_CA_FILE"] = str(console_ca)
        systemd.render_unit_files("okd1", "server", state_dir, env_same, systemd_dir)
        assert console_ca.is_file()

        # Clearing OKD_OIDC_CA_FILE removes stale oidc-ca.crt files
        env_cleared = dict(env)
        env_cleared.pop("OKD_OIDC_CA_FILE")
        systemd.render_unit_files("okd1", "server", state_dir, env_cleared, systemd_dir)
        assert not console_ca.exists()
        assert not k3s_ca.exists()

        nfs_text = (systemd_dir / "okd1-nfs.service").read_text(encoding="utf-8")
        assert "--network=host" in nfs_text
        assert "--publish" not in nfs_text
        assert "--entrypoint /usr/bin/ganesha.nfsd" in nfs_text
        assert "--cap-add=DAC_READ_SEARCH" in nfs_text
        assert "--cap-add=SYS_RESOURCE" in nfs_text
        assert "podman volume exists okd1-nfs-data || podman volume create okd1-nfs-data" in nfs_text
        assert "-v okd1-nfs-data:/export:z" in nfs_text
        assert "/ganesha/ganesha.conf:/etc/ganesha/ganesha.conf:ro,z" in nfs_text
        assert "--pull=missing" in nfs_text
        assert "--pull=always" not in nfs_text
        assert "docker.io/izdock/nfs-ganesha:15.12-25" in nfs_text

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
        assert "--cgroupns=host" in agent_text
        assert "--security-opt label=disable" in agent_text
        assert "--mount type=bind,src=/sys/fs/cgroup,dst=/sys/fs/cgroup,bind-propagation=rshared" in agent_text
        assert "mount --make-rshared" in agent_text
        assert "-v okd2-kubelet:/var/lib/kubelet:rshared,suid,dev,exec" in agent_text
        assert "-v okd2-containerd:/var/lib/rancher/k3s/agent/containerd:suid,dev,exec" in agent_text
        assert "-v okd2-local-path:/var/lib/rancher/k3s/storage:suid,dev,exec" in agent_text
        assert "/node-password:/etc/rancher/node" in agent_text
        assert ":Z" not in agent_text
        assert "--pull=missing" in agent_text
        assert "--pull=always" not in agent_text

    def test_podman_volume_helpers(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert systemd.podman_volume_names("okd1") == [
            "okd1-containerd",
            "okd1-kubelet",
            "okd1-local-path",
            "okd1-nfs-data",
        ]
        with pytest.raises(ValueError):
            systemd.podman_volume_names(" ")

        created: list[str] = []

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if cmd[:3] == ["podman", "volume", "exists"]:
                # containerd already exists, others need creation
                return subprocess.CompletedProcess(cmd, 0 if cmd[3] == "okd1-containerd" else 1, "", "")
            if cmd[:3] == ["podman", "volume", "create"]:
                created.append(cmd[3])
                return subprocess.CompletedProcess(cmd, 0, cmd[3] + "\n", "")
            if cmd[:3] == ["podman", "volume", "inspect"]:
                if cmd[-1] == "okd1-kubelet":
                    return subprocess.CompletedProcess(
                        cmd, 0, "/var/lib/containers/storage/volumes/okd1-kubelet/_data\n", ""
                    )
                return subprocess.CompletedProcess(cmd, 1, "", "no such volume")
            raise AssertionError(f"Unexpected cmd: {cmd}")

        monkeypatch.setattr(subprocess, "run", fake_run)
        ensured = systemd.ensure_podman_volumes("okd1")
        assert ensured == [
            "okd1-containerd",
            "okd1-kubelet",
            "okd1-local-path",
            "okd1-nfs-data",
        ]
        assert created == ["okd1-kubelet", "okd1-local-path", "okd1-nfs-data"]
        assert systemd.get_podman_volume_mountpoint("okd1-kubelet") == Path(
            "/var/lib/containers/storage/volumes/okd1-kubelet/_data"
        )
        assert systemd.get_podman_volume_mountpoint("missing-vol") is None
        assert systemd.get_podman_volume_mountpoint("  ") is None

        # Graceful best-effort when podman is unavailable
        def fake_missing(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            raise FileNotFoundError("podman")

        monkeypatch.setattr(subprocess, "run", fake_missing)
        assert systemd.ensure_podman_volumes("okd1") == []
        assert systemd.get_podman_volume_mountpoint("okd1-kubelet") is None

    def test_combined_ca_bundle_merges_system_and_traefik(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        sys_ca = tmp_path / "ca-bundle.crt"
        sys_ca.write_text("-----BEGIN CERTIFICATE-----\nISRG-ROOT\n-----END CERTIFICATE-----\n", encoding="utf-8")
        traefik_ca = tmp_path / "selfsigned.crt"
        traefik_ca.write_text("-----BEGIN CERTIFICATE-----\nTRAEFIK-SELF\n-----END CERTIFICATE-----\n", encoding="utf-8")

        monkeypatch.setattr(systemd, "_SYSTEM_CA_PATHS", (sys_ca,))
        combined = systemd._build_combined_ca_bundle(traefik_ca, system_ca_paths=(sys_ca,))
        assert "ISRG-ROOT" in combined
        assert "TRAEFIK-SELF" in combined

        # Re-combining an already-combined bundle does not duplicate
        already = tmp_path / "oidc-ca.crt"
        already.write_text(combined, encoding="utf-8")
        recombined = systemd._build_combined_ca_bundle(already, system_ca_paths=(sys_ca,))
        assert recombined.count("ISRG-ROOT") == 1
        assert recombined.count("TRAEFIK-SELF") == 1

    def test_render_unit_files_validation(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):
            systemd.render_unit_files("", "server", tmp_path, {}, tmp_path)
        with pytest.raises(ValueError):
            systemd.render_unit_files("okd1", "master", tmp_path, {}, tmp_path)


class TestServiceLifecycle:
    def test_enable_and_restart_server_without_nfs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        events: list[object] = []

        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            events.append(cmd)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        def fake_wait(module_id: str, timeout_seconds: int = 180, poll_interval: float = 2.0) -> bool:
            events.append(("wait_api", module_id, timeout_seconds))
            return True

        monkeypatch.setattr(subprocess, "run", fake_run)
        monkeypatch.setattr(systemd, "wait_for_api_ready", fake_wait)
        systemd.enable_and_restart_services("okd1", "server", nfs_enabled=False)

        assert events[0] == ["systemctl", "daemon-reload"]
        assert ["systemctl", "disable", "--now", "okd1-nfs.service"] in events
        wait_idx = events.index(("wait_api", "okd1", 180))
        assert events.index(["systemctl", "restart", "okd1-k3s.service"]) < wait_idx
        assert events.index(["systemctl", "restart", "okd1-dex.service"]) < wait_idx
        assert events.index(["systemctl", "restart", "okd1-console.service"]) > wait_idx

    def test_enable_and_restart_server_with_nfs(self, monkeypatch: pytest.MonkeyPatch) -> None:
        mock_run = MagicMock(return_value=subprocess.CompletedProcess([], 0, "", ""))
        monkeypatch.setattr(subprocess, "run", mock_run)
        monkeypatch.setattr(systemd, "wait_for_api_ready", lambda *a, **kw: True)

        systemd.enable_and_restart_services("okd1", "server", nfs_enabled=True)
        cmds = [call.args[0] for call in mock_run.call_args_list]
        assert ["systemctl", "enable", "okd1-nfs.service"] in cmds
        assert ["systemctl", "restart", "okd1-nfs.service"] in cmds

    def test_enable_and_restart_server_api_not_ready_raises_with_diagnostics(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if cmd[0] == "podman" and cmd[1] == "logs":
                return subprocess.CompletedProcess(cmd, 0, "k3s crash detail\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(subprocess, "run", fake_run)
        monkeypatch.setattr(systemd, "wait_for_api_ready", lambda *a, **kw: False)

        with pytest.raises(RuntimeError, match="did not become ready"):
            systemd.enable_and_restart_services("okd1", "server", nfs_enabled=False, wait_api_timeout=30)

        captured = capsys.readouterr()
        assert "k3s crash detail" in captured.err

    def test_restart_failure_dumps_diagnostics_before_raising(
        self,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
            if cmd == ["systemctl", "restart", "okd1-console.service"]:
                return subprocess.CompletedProcess(cmd, 1, "", "Job failed")
            if cmd[0] == "journalctl":
                return subprocess.CompletedProcess(cmd, 0, "console journal err\n", "")
            if cmd[0] == "podman" and cmd[1] == "logs":
                return subprocess.CompletedProcess(cmd, 0, "bridge OIDC error\n", "")
            return subprocess.CompletedProcess(cmd, 0, "", "")

        monkeypatch.setattr(subprocess, "run", fake_run)
        monkeypatch.setattr(systemd, "wait_for_api_ready", lambda *a, **kw: True)

        with pytest.raises(subprocess.CalledProcessError):
            systemd.enable_and_restart_services("okd1", "server", nfs_enabled=False)

        captured = capsys.readouterr()
        assert "Job failed" in captured.err
        assert "console journal err" in captured.err
        assert "bridge OIDC error" in captured.err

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
