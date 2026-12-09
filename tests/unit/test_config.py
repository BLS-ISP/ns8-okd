"""Unit tests for okd.config."""

from __future__ import annotations

from pathlib import Path

import bcrypt
import pytest
import yaml

from okd import config


class TestBasicHelpers:
    def test_get_state_dir(self) -> None:
        assert config.get_state_dir("okd1") == Path("/var/lib/nethserver/okd1/state")
        assert config.get_state_dir("  okd2  ") == Path("/var/lib/nethserver/okd2/state")

    def test_get_state_dir_empty_raises(self) -> None:
        with pytest.raises(ValueError):
            config.get_state_dir("   ")

    def test_generate_secret(self) -> None:
        s1 = config.generate_secret()
        s2 = config.generate_secret()
        assert len(s1) == 32
        assert s1 != s2
        assert s1.isalnum()
        assert len(config.generate_secret(64)) == 64

    def test_generate_secret_invalid_length(self) -> None:
        with pytest.raises(ValueError):
            config.generate_secret(0)

    def test_hash_password_bcrypt_native(self) -> None:
        hashed = config.hash_password_bcrypt("S3cur3P@ssw0rd!", rounds=4)
        assert hashed.startswith("$2b$04$")
        assert len(hashed) == 60
        assert bcrypt.checkpw(b"S3cur3P@ssw0rd!", hashed.encode("ascii"))

    def test_hash_password_bcrypt_pure_python_fallback(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(config, "_bcrypt", None)
        hashed = config.hash_password_bcrypt("NS8-OKD-Admin#2026", rounds=4)
        assert hashed.startswith("$2b$04$")
        assert len(hashed) == 60
        assert bcrypt.checkpw(b"NS8-OKD-Admin#2026", hashed.encode("ascii"))
        assert not bcrypt.checkpw(b"wrong-password", hashed.encode("ascii"))

    def test_hash_password_bcrypt_validation(self) -> None:
        with pytest.raises(ValueError):
            config.hash_password_bcrypt("")
        with pytest.raises(ValueError):
            config.hash_password_bcrypt("secret", rounds=3)
        with pytest.raises(ValueError):
            config.hash_password_bcrypt("secret", rounds=32)


class TestSecretsStorage:
    def test_write_and_read_secrets_roundtrip(self, tmp_path: Path) -> None:
        assert config.read_secrets(tmp_path) == {}
        bcrypt_hash = config.hash_password_bcrypt("AdminPass123", rounds=4)
        secrets_map = {
            "K3S_TOKEN": "k3s-token-value",
            "DEX_CLIENT_SECRET": "dex-secret-value",
            "LOCAL_ADMIN_PASSWORD": "AdminPass123",
            "LOCAL_ADMIN_HASH": bcrypt_hash,
        }
        path = config.write_secrets(tmp_path, secrets_map)
        assert path == tmp_path / "secrets.env"
        raw = path.read_bytes()
        assert b"\r" not in raw
        assert config.read_secrets(tmp_path) == secrets_map

    def test_read_secrets_ignores_comments_and_unquotes(self, tmp_path: Path) -> None:
        (tmp_path / "secrets.env").write_text(
            '# comment\n\nK3S_TOKEN="tok123"\nLOCAL_ADMIN_HASH=$2b$10$abc$def\n',
            encoding="utf-8",
        )
        assert config.read_secrets(tmp_path) == {
            "K3S_TOKEN": "tok123",
            "LOCAL_ADMIN_HASH": "$2b$10$abc$def",
        }

    def test_write_secrets_validation(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):
            config.write_secrets(tmp_path, {"BAD=KEY": "val"})
        with pytest.raises(ValueError):
            config.write_secrets(tmp_path, {"K3S_TOKEN": "line1\nline2"})


class TestK3sConfigs:
    def test_build_k3s_server_config(self) -> None:
        cfg = config.build_k3s_server_config(
            wg_ip="10.5.4.1",
            console_host="OKD.Example.COM",
            dex_issuer="https://okd.example.com/dex/",
            state_dir="/var/lib/nethserver/okd1/state",
            external_san="203.0.113.10",
            oidc_ca_file="/etc/rancher/k3s/oidc-ca.crt",
        )
        assert cfg["node-ip"] == "10.5.4.1"
        assert cfg["advertise-address"] == "10.5.4.1"
        assert cfg["flannel-iface"] == "wg0"
        assert cfg["flannel-backend"] == "vxlan"
        assert cfg["disable"] == ["traefik", "servicelb"]
        assert cfg["write-kubeconfig-mode"] == "0600"
        assert cfg["tls-san"] == [
            "10.5.4.1",
            "okd.example.com",
            "127.0.0.1",
            "localhost",
            "203.0.113.10",
        ]
        api_args = cfg["kube-apiserver-arg"]
        assert "oidc-issuer-url=https://okd.example.com/dex" in api_args
        assert "oidc-client-id=okd-console" in api_args
        assert "oidc-username-claim=email" in api_args
        assert "oidc-groups-claim=groups" in api_args
        assert "oidc-ca-file=/etc/rancher/k3s/oidc-ca.crt" in api_args

    def test_build_k3s_server_config_without_wg0_and_dedup_san(self) -> None:
        cfg = config.build_k3s_server_config(
            wg_ip="10.5.4.1",
            console_host="okd.example.com",
            dex_issuer="https://okd.example.com/dex",
            state_dir="/var/lib/nethserver/okd1/state",
            external_san="okd.example.com",
            flannel_iface=None,
        )
        assert cfg["tls-san"].count("okd.example.com") == 1
        assert "flannel-iface" not in cfg
        assert "flannel-backend" not in cfg

    def test_build_k3s_server_config_invalid_inputs(self) -> None:
        with pytest.raises(ValueError):
            config.build_k3s_server_config("", "okd.example.com", "https://okd.example.com/dex", "/state")
        with pytest.raises(ValueError):
            config.build_k3s_server_config("10.5.4.1", "", "https://okd.example.com/dex", "/state")
        with pytest.raises(ValueError):
            config.build_k3s_server_config("10.5.4.1", "okd.example.com", "", "/state")
        with pytest.raises(ValueError):
            config.build_k3s_server_config("10.5.4.1", "okd.example.com", "https://okd.example.com/dex", "")

    def test_build_k3s_agent_config(self) -> None:
        cfg = config.build_k3s_agent_config(
            wg_ip="10.5.4.2",
            server_url="https://10.5.4.1:6443",
            join_token="K10secret::server:abc",
            node_name="ns8-worker-2",
        )
        assert cfg == {
            "server": "https://10.5.4.1:6443",
            "token": "K10secret::server:abc",
            "node-ip": "10.5.4.2",
            "flannel-iface": "wg0",
            "node-name": "ns8-worker-2",
        }

    def test_build_k3s_agent_config_without_wg0_and_errors(self) -> None:
        cfg = config.build_k3s_agent_config(
            "10.5.4.2", "https://10.5.4.1:6443", "tok", flannel_iface=None
        )
        assert "node-name" not in cfg
        assert "flannel-iface" not in cfg
        with pytest.raises(ValueError):
            config.build_k3s_agent_config("", "https://10.5.4.1:6443", "tok")
        with pytest.raises(ValueError):
            config.build_k3s_agent_config("10.5.4.2", "10.5.4.1:6443", "tok")
        with pytest.raises(ValueError):
            config.build_k3s_agent_config("10.5.4.2", "https://10.5.4.1:6443", "")


class TestDexConfig:
    def test_build_dex_config_local_only_host_network(self) -> None:
        pw_hash = config.hash_password_bcrypt("adminpass", rounds=4)
        cfg = config.build_dex_config(
            issuer_url="https://okd.example.com/dex/",
            client_id="okd-console",
            client_secret="secret123",
            redirect_uri="https://okd.example.com/auth/callback",
            local_admin_user="admin",
            local_admin_email="admin@okd.example.com",
            local_admin_hash=pw_hash,
            ldap_cfg=None,
            dex_port=20002,
        )
        assert cfg["issuer"] == "https://okd.example.com/dex"
        assert cfg["web"]["http"] == "127.0.0.1:20002"
        assert "telemetry" not in cfg
        assert cfg["storage"]["config"]["file"] == "/var/dex/data/dex.db"
        assert cfg["enablePasswordDB"] is True
        assert cfg["staticPasswords"][0]["email"] == "admin@okd.example.com"
        assert cfg["staticPasswords"][0]["hash"] == pw_hash
        assert cfg["staticClients"][0]["id"] == "okd-console"
        assert "connectors" not in cfg

        # Remote Traefik mode binds Dex on WireGuard IP
        cfg_remote = config.build_dex_config(
            issuer_url="https://okd.example.com/dex",
            client_id="okd-console",
            client_secret="secret123",
            redirect_uri="https://okd.example.com/auth/callback",
            local_admin_user="admin",
            local_admin_email="admin@okd.example.com",
            local_admin_hash=pw_hash,
            dex_port=20002,
            bind_ip="10.5.4.2",
        )
        assert cfg_remote["web"]["http"] == "10.5.4.2:20002"

    def test_build_dex_config_with_ad_ldap(self) -> None:
        pw_hash = config.hash_password_bcrypt("adminpass", rounds=4)
        cfg = config.build_dex_config(
            issuer_url="https://okd.example.com/dex",
            client_id="okd-console",
            client_secret="secret123",
            redirect_uri="https://okd.example.com/auth/callback",
            local_admin_user="admin",
            local_admin_email="admin@okd.example.com",
            local_admin_hash=pw_hash,
            ldap_cfg={
                "domain": "ad.example.com",
                "host": "127.0.0.1",
                "port": 20010,
                "schema": "ad",
                "base_dn": "dc=ad,dc=example,dc=com",
                "bind_dn": "cn=ldapservice,dc=ad,dc=example,dc=com",
                "bind_password": "bindsecret",
                "tls": True,
                "tls_verify": False,
            },
        )
        assert len(cfg["connectors"]) == 1
        conn = cfg["connectors"][0]
        assert conn["type"] == "ldap"
        assert conn["name"] == "ad.example.com"
        assert conn["config"]["host"] == "127.0.0.1:20010"
        assert conn["config"]["insecureNoSSL"] is False
        assert conn["config"]["insecureSkipVerify"] is True
        assert conn["config"]["userSearch"]["username"] == "sAMAccountName"
        assert conn["config"]["groupSearch"]["filter"] == "(objectClass=group)"
        assert conn["config"]["bindDN"] == "cn=ldapservice,dc=ad,dc=example,dc=com"

    def test_build_dex_config_with_openldap_rfc2307_email_suffix(self) -> None:
        pw_hash = config.hash_password_bcrypt("adminpass", rounds=4)
        cfg = config.build_dex_config(
            issuer_url="https://okd.example.com/dex",
            client_id="okd-console",
            client_secret="secret123",
            redirect_uri="https://okd.example.com/auth/callback",
            local_admin_user="admin",
            local_admin_email="admin@okd.example.com",
            local_admin_hash=pw_hash,
            ldap_cfg={
                "domain": "ldap.example.com",
                "host": "127.0.0.1:20011",
                "schema": "rfc2307",
                "base_dn": "dc=directory,dc=nh",
                "tls": False,
            },
            web_http_addr="127.0.0.1:20099",
        )
        assert cfg["web"]["http"] == "127.0.0.1:20099"
        conn = cfg["connectors"][0]
        assert conn["config"]["host"] == "127.0.0.1:20011"
        assert conn["config"]["insecureNoSSL"] is True
        assert conn["config"]["userSearch"]["username"] == "uid"
        assert conn["config"]["userSearch"]["emailSuffix"] == "ldap.example.com"
        assert not conn["config"]["userSearch"]["emailSuffix"].startswith("@")
        assert conn["config"]["groupSearch"]["filter"] == "(objectClass=posixGroup)"
        assert "bindDN" not in conn["config"]

    def test_build_dex_config_validation(self) -> None:
        with pytest.raises(ValueError):
            config.build_dex_config("", "id", "sec", "https://cb", "admin", "a@b.c", "$2b$10$abc")
        with pytest.raises(ValueError):
            config.build_dex_config("https://i", "", "sec", "https://cb", "admin", "a@b.c", "$2b$10$abc")
        with pytest.raises(ValueError):
            config.build_dex_config("https://i", "id", "sec", "", "admin", "a@b.c", "$2b$10$abc")
        with pytest.raises(ValueError):
            config.build_dex_config("https://i", "id", "sec", "https://cb", "admin", "a@b.c", "plaintext")
        with pytest.raises(ValueError):
            config.build_dex_config(
                "https://i", "id", "sec", "https://cb", "admin", "a@b.c", "$2b$10$abc", dex_port=99999
            )
        with pytest.raises(ValueError):
            config.build_dex_config(
                "https://i", "id", "sec", "https://cb", "admin", "a@b.c", "$2b$10$abc", bind_ip=""
            )


class TestGaneshaAndManifests:
    def test_build_ganesha_config(self) -> None:
        rendered = config.build_ganesha_config("/export", 20004, "10.5.4.0/24", bind_addr="10.5.4.1")
        assert "\r" not in rendered
        assert "Bind_addr = 10.5.4.1;" in rendered
        assert "NFS_Port = 20004;" in rendered
        assert "Enable_NLM = false;" in rendered
        assert "Enable_RQUOTA = false;" in rendered
        assert "Enable_Metrics = false;" in rendered
        assert "Allow_Numeric_Owners = true;" in rendered
        assert "Only_Numeric_Owners = true;" in rendered
        assert "Idmapping_Active = false;" in rendered
        assert "Access_Type = NONE;" in rendered
        assert "Plugins_Dir" not in rendered
        assert 'Path = "/export";' in rendered
        assert "Clients = 10.5.4.0/24;" in rendered

    def test_build_ganesha_config_validation(self) -> None:
        with pytest.raises(ValueError):
            config.build_ganesha_config("relative/path", 20004)
        with pytest.raises(ValueError):
            config.build_ganesha_config("/export", 70000)
        with pytest.raises(ValueError):
            config.build_ganesha_config("/export", 20004, "")
        with pytest.raises(ValueError):
            config.build_ganesha_config("/export", 20004, "10.5.4.0/24", bind_addr="")

    def test_render_manifests_nfs_enabled_then_disabled(self, tmp_path: Path) -> None:
        written = config.render_manifests(
            state_dir=tmp_path,
            ingress_http_port=20003,
            admin_email="admin@okd.example.com",
            admin_group="Domain Admins",
            nfs_enabled=True,
            wg_ip="10.5.4.1",
            nfs_port=20004,
            ingress_https_port=20005,
        )
        names = [p.name for p in written]
        assert names == [
            "10-ingress-nginx.yaml",
            "20-olm.yaml",
            "30-rbac.yaml",
            "40-csi-nfs.yaml",
        ]

        for path in written:
            raw = path.read_bytes()
            assert b"\r" not in raw, f"CRLF found in {path}"
            docs = list(yaml.safe_load_all(raw.decode("utf-8")))
            assert len(docs) >= 1

        ingress_text = (tmp_path / "k3s/server/manifests/10-ingress-nginx.yaml").read_text(encoding="utf-8")
        assert 'bind-address-ipv4: "127.0.0.1"' in ingress_text
        assert 'disable-ipv6: "true"' in ingress_text
        assert 'healthCheckHost: "127.0.0.1"' in ingress_text
        ingress_doc = yaml.safe_load(ingress_text)
        assert ingress_doc["spec"]["version"] == "4.15.1"
        ingress_vals = yaml.safe_load(ingress_doc["spec"]["valuesContent"])
        assert ingress_vals["controller"]["livenessProbe"]["httpGet"]["host"] == "127.0.0.1"
        assert ingress_vals["controller"]["readinessProbe"]["httpGet"]["host"] == "127.0.0.1"
        assert ingress_vals["controller"]["nodeSelector"] == {
            "node-role.kubernetes.io/control-plane": "true"
        }
        assert "bind-address:" not in ingress_text
        assert 'http-port: "20003"' in ingress_text
        assert 'https-port: "20005"' in ingress_text
        assert "https: 20005" in ingress_text
        assert 'https-port: "0"' not in ingress_text

        olm_text = (tmp_path / "k3s/server/manifests/20-olm.yaml").read_text(encoding="utf-8")
        assert "v0.46.0" in olm_text
        assert "backoffLimit: 10" in olm_text
        assert "imagePullPolicy: IfNotPresent" in olm_text
        assert "docker.io/alpine/k8s:1.37.3" in olm_text
        assert "pipefail" not in olm_text
        assert "$${" not in olm_text

        rbac_text = (tmp_path / "k3s/server/manifests/30-rbac.yaml").read_text(encoding="utf-8")
        assert '"admin@okd.example.com"' in rbac_text
        assert '"Domain Admins"' in rbac_text

        nfs_text = (tmp_path / "k3s/server/manifests/40-csi-nfs.yaml").read_text(encoding="utf-8")
        assert 'version: "v4.13.6"' in nfs_text
        assert "name: okd-nfs-provisioner-secret" in nfs_text
        assert 'mountOptions: "nfsvers=4.1,port=20004"' in nfs_text
        assert "csi.storage.k8s.io/provisioner-secret-name: okd-nfs-provisioner-secret" in nfs_text
        assert "csi.storage.k8s.io/provisioner-secret-namespace: kube-system" in nfs_text
        assert "name: okd-nfs-rwx" in nfs_text
        assert 'server: "10.5.4.1"' in nfs_text
        assert "port=20004" in nfs_text

        # Now disable NFS and clear admin_group -> NFS manifest must be deleted
        written_disabled = config.render_manifests(
            state_dir=tmp_path,
            ingress_http_port=20003,
            admin_email="admin@okd.example.com",
            admin_group=None,
            nfs_enabled=False,
            wg_ip="10.5.4.1",
            nfs_port=20004,
        )
        assert [p.name for p in written_disabled] == [
            "10-ingress-nginx.yaml",
            "20-olm.yaml",
            "30-rbac.yaml",
        ]
        assert not (tmp_path / "k3s/server/manifests/40-csi-nfs.yaml").exists()
        rbac_local_only = (tmp_path / "k3s/server/manifests/30-rbac.yaml").read_text(encoding="utf-8")
        assert "ns8-okd-ldap-admin-group" not in rbac_local_only
        docs_zero = list(yaml.safe_load_all(rbac_local_only))
        assert len(docs_zero) == 1

    def test_parse_admin_groups_all_variants(self) -> None:
        # Both None -> default
        assert config.parse_admin_groups() == ["Domain Admins"]
        assert config.parse_admin_groups(default="Custom Admins") == ["Custom Admins"]
        assert config.parse_admin_groups(default="") == []

        # Explicit empty list or JSON empty array -> [] (overrides admin_group & default)
        assert config.parse_admin_groups(admin_groups=[]) == []
        assert config.parse_admin_groups(admin_groups=[], admin_group="Domain Admins") == []
        assert config.parse_admin_groups(admin_groups="[]") == []

        # List with whitespace, empties, duplicates, and case sensitivity
        assert config.parse_admin_groups(
            admin_groups=["  Domain Admins ", "", "OKD-Admins", "Domain Admins", "okd-admins", "  "]
        ) == ["Domain Admins", "OKD-Admins", "okd-admins"]

        # JSON array string
        assert config.parse_admin_groups(
            admin_groups='["Domain Admins", "DevOps-Team", "Domain Admins"]'
        ) == ["Domain Admins", "DevOps-Team"]

        # Comma-separated string (and invalid JSON bracket fallback)
        assert config.parse_admin_groups(
            admin_groups="Domain Admins, OKD-Admins , IT-Ops"
        ) == ["Domain Admins", "OKD-Admins", "IT-Ops"]
        assert config.parse_admin_groups(admin_groups="[not-json, Team B") == ["[not-json", "Team B"]

        # Empty admin_groups string falls back to legacy admin_group (for 1.0.2 upgrades)
        assert config.parse_admin_groups(admin_groups="", admin_group="Legacy Admins") == ["Legacy Admins"]
        assert config.parse_admin_groups(admin_groups="", admin_group="") == []
        assert config.parse_admin_groups(admin_groups="") == []

        # Single admin_group backwards compatibility
        assert config.parse_admin_groups(admin_group="Domain Admins") == ["Domain Admins"]
        assert config.parse_admin_groups(admin_group="") == []

        with pytest.raises(TypeError):
            config.parse_admin_groups(admin_groups=123)  # type: ignore[arg-type]

    def test_render_manifests_multi_group_rbac(self, tmp_path: Path) -> None:
        # Multiple groups including spaces, quotes, and special chars
        config.render_manifests(
            state_dir=tmp_path,
            ingress_http_port=20003,
            admin_email="admin@okd.example.com",
            admin_groups=["Domain Admins", "OKD-Admins", 'Ops: "Core" \\ Team', "Domain Admins"],
            nfs_enabled=False,
            wg_ip="10.5.4.1",
            nfs_port=20004,
            ingress_https_port=20005,
        )
        rbac_path = tmp_path / "k3s/server/manifests/30-rbac.yaml"
        raw = rbac_path.read_bytes()
        assert b"\r" not in raw
        docs = list(yaml.safe_load_all(raw.decode("utf-8")))
        assert len(docs) == 2
        assert docs[0]["metadata"]["name"] == "ns8-okd-local-admin"
        assert docs[1]["metadata"]["name"] == "ns8-okd-ldap-admin-group"
        assert docs[1]["subjects"] == [
            {"kind": "Group", "apiGroup": "rbac.authorization.k8s.io", "name": "Domain Admins"},
            {"kind": "Group", "apiGroup": "rbac.authorization.k8s.io", "name": "OKD-Admins"},
            {"kind": "Group", "apiGroup": "rbac.authorization.k8s.io", "name": 'Ops: "Core" \\ Team'},
        ]

        # Explicit empty admin_groups=[] omits group binding even if admin_group is passed
        config.render_manifests(
            state_dir=tmp_path,
            ingress_http_port=20003,
            admin_email="admin@okd.example.com",
            admin_group="Domain Admins",
            admin_groups=[],
            nfs_enabled=False,
            wg_ip="10.5.4.1",
            nfs_port=20004,
            ingress_https_port=20005,
        )
        docs_empty = list(yaml.safe_load_all(rbac_path.read_text(encoding="utf-8")))
        assert len(docs_empty) == 1
        assert docs_empty[0]["metadata"]["name"] == "ns8-okd-local-admin"

    def test_render_manifests_custom_ingress_bind_ip(self, tmp_path: Path) -> None:
        config.render_manifests(
            state_dir=tmp_path,
            ingress_http_port=20003,
            admin_email="admin@okd.example.com",
            nfs_enabled=False,
            ingress_https_port=20005,
            ingress_bind_ip="10.5.4.2",
        )
        ingress_text = (tmp_path / "k3s/server/manifests/10-ingress-nginx.yaml").read_text(encoding="utf-8")
        assert 'bind-address-ipv4: "10.5.4.2"' in ingress_text
        assert 'healthCheckHost: "127.0.0.1"' in ingress_text

        with pytest.raises(ValueError):
            config.render_manifests(
                state_dir=tmp_path,
                ingress_http_port=20003,
                admin_email="admin@okd.example.com",
                ingress_bind_ip="",
            )

    def test_render_manifests_validation(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):
            config.render_manifests(tmp_path, 0, "a@b.c", None, False, "10.5.4.1", 20004)
        with pytest.raises(ValueError):
            config.render_manifests(tmp_path, 80, "a@b.c", None, False, "10.5.4.1", 20004)
        with pytest.raises(ValueError):
            config.render_manifests(tmp_path, 20003, "a@b.c", None, False, "10.5.4.1", 20004, ingress_https_port=443)
        with pytest.raises(ValueError):
            config.render_manifests(tmp_path, 20003, "a@b.c", None, False, "10.5.4.1", 20004, ingress_https_port=20003)
        with pytest.raises(ValueError):
            config.render_manifests(tmp_path, 20003, "", None, False, "10.5.4.1", 20004)
        with pytest.raises(ValueError):
            config.render_manifests(tmp_path, 20003, "a@b.c", None, True, "", 20004)
        with pytest.raises(ValueError):
            config.render_manifests(tmp_path, 20003, "a@b.c", None, True, "10.5.4.1", 99999)


class TestAtomicWritersAndYamlFallback:
    def test_write_text_atomic_normalizes_crlf(self, tmp_path: Path) -> None:
        target = tmp_path / "nested" / "file.txt"
        config.write_text_atomic(target, "line1\r\nline2\rline3\n")
        assert target.read_bytes() == b"line1\nline2\nline3\n"

    def test_write_yaml_atomic_and_fallback_roundtrip(
        self,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        sample = {
            "node-ip": "10.5.4.1",
            "enabled": True,
            "disabled": False,
            "count": 5,
            "empty_dict": {},
            "empty_list": [],
            "disable": ["traefik", "servicelb"],
            "nested": {
                "url": "https://okd.example.com:6443",
                "items": [
                    {"name": "default", "cluster": {"server": "https://127.0.0.1:6443"}},
                ],
            },
        }
        p1 = tmp_path / "native.yaml"
        config.write_yaml_atomic(p1, sample)
        assert b"\r" not in p1.read_bytes()
        assert yaml.safe_load(p1.read_text(encoding="utf-8")) == sample

        monkeypatch.setattr(config, "_yaml", None)
        p2 = tmp_path / "fallback.yaml"
        config.write_yaml_atomic(p2, sample)
        raw_text = p2.read_text(encoding="utf-8")
        assert "\r" not in raw_text
        assert yaml.safe_load(raw_text) == sample
        assert config.load_yaml(raw_text) == sample
