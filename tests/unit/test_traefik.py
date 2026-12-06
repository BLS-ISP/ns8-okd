"""Unit tests for okd.traefik."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from okd import traefik


class TestValidateHostname:
    @pytest.mark.parametrize(
        "host",
        [
            "okd.example.com",
            "apps.okd.example.com",
            "OKD-01.Sub-Domain.Example.ORG",
            "okd.example.com.",
            "a.b",
        ],
    )
    def test_valid_hostnames(self, host: str) -> None:
        assert traefik.validate_hostname(host) is None

    @pytest.mark.parametrize(
        ("host", "expected"),
        [
            ("", "empty"),
            ("   ", "empty"),
            ("*.apps.example.com", "wildcard_not_allowed"),
            ("https://okd.example.com", "scheme_not_allowed"),
            ("okd.example.com/dex", "scheme_not_allowed"),
            ("okd.example.com:8443", "scheme_not_allowed"),
            ("okd example.com", "scheme_not_allowed"),
            ("192.168.1.10", "ip_not_allowed"),
            ("10.5.4.1", "ip_not_allowed"),
            ("localhost", "invalid_hostname"),
            ("-bad.example.com", "invalid_hostname"),
            ("bad-.example.com", "invalid_hostname"),
            ("bad..example.com", "invalid_hostname"),
            ("bad_host.example.com", "invalid_hostname"),
            ("host.123", "invalid_hostname"),
            ("a" * 64 + ".example.com", "invalid_hostname"),
            (("a" * 50 + ".") * 6 + "com", "too_long"),
        ],
    )
    def test_invalid_hostnames(self, host: str, expected: str) -> None:
        assert traefik.validate_hostname(host) == expected

    def test_non_string_hostname(self) -> None:
        assert traefik.validate_hostname(None) == "invalid_hostname"  # type: ignore[arg-type]


class TestRouteBuilders:
    def test_route_instance_names(self) -> None:
        assert traefik.route_instance_names("okd1") == [
            "okd1-console",
            "okd1-dex",
            "okd1-apps",
        ]

    def test_build_console_route_local_and_remote(self) -> None:
        route = traefik.build_console_route(
            module_id="okd1",
            host="OKD.Example.COM",
            console_port=20001,
            lets_encrypt=True,
            http2https=True,
        )
        assert route == {
            "instance": "okd1-console",
            "url": "http://127.0.0.1:20001",
            "host": "okd.example.com",
            "lets_encrypt": True,
            "http2https": True,
        }

        remote_route = traefik.build_console_route(
            module_id="okd1",
            host="okd.example.com",
            console_port=20001,
            lets_encrypt=True,
            http2https=True,
            backend_host="10.5.4.2",
        )
        assert remote_route["url"] == "http://10.5.4.2:20001"

    def test_build_dex_route_always_disables_lets_encrypt(self) -> None:
        route = traefik.build_dex_route(
            module_id="okd1",
            host="okd.example.com",
            dex_port=20002,
            lets_encrypt=True,
            http2https=True,
            backend_host="10.5.4.2",
        )
        assert route == {
            "instance": "okd1-dex",
            "url": "http://10.5.4.2:20002",
            "host": "okd.example.com",
            "path": "/dex",
            "strip_prefix": False,
            "lets_encrypt": False,
            "http2https": True,
        }

    def test_build_apps_host_route(self) -> None:
        route = traefik.build_apps_host_route(
            module_id="okd1",
            apps_domain="Apps.OKD.Example.COM",
            ingress_http_port=20003,
            lets_encrypt=True,
            http2https=True,
            backend_host="10.5.4.2",
        )
        assert route == {
            "instance": "okd1-apps",
            "url": "http://10.5.4.2:20003",
            "host": "apps.okd.example.com",
            "lets_encrypt": True,
            "http2https": True,
        }

    def test_build_apps_dynamic_config_non_https_router_names(self) -> None:
        yml_redirect = traefik.build_apps_dynamic_config(
            module_id="okd1",
            apps_domain="Apps.OKD.Example.COM",
            ingress_http_port=20003,
            http2https=True,
            backend_host="10.5.4.2",
        )
        assert "\r" not in yml_redirect
        parsed = yaml.safe_load(yml_redirect)
        routers = parsed["http"]["routers"]
        # Critical for ns8-traefik list-routes compatibility: NO router name may end with '-https'
        for rname in routers:
            assert not rname.endswith("-https"), f"Router {rname} would trip ns8-traefik list-routes"

        assert routers["okd1-apps-wildcard-plain"]["entryPoints"] == ["http"]
        assert routers["okd1-apps-wildcard-plain"]["middlewares"] == ["http2https-redirectscheme"]
        assert routers["okd1-apps-wildcard-plain"]["rule"] == r"HostRegexp(`^.+\.apps\.okd\.example\.com$`)"
        assert routers["okd1-apps-wildcard-tls"]["entryPoints"] == ["https"]
        assert routers["okd1-apps-wildcard-tls"]["tls"] == {}
        assert parsed["http"]["services"]["okd1-apps"]["loadBalancer"]["servers"] == [
            {"url": "http://10.5.4.2:20003"}
        ]

        yml_no_redirect = traefik.build_apps_dynamic_config(
            module_id="okd1",
            apps_domain="apps.okd.example.com",
            ingress_http_port=20003,
            http2https=False,
        )
        parsed_no_redirect = yaml.safe_load(yml_no_redirect)
        assert "middlewares" not in parsed_no_redirect["http"]["routers"]["okd1-apps-wildcard-plain"]
        assert parsed_no_redirect["http"]["services"]["okd1-apps"]["loadBalancer"]["servers"] == [
            {"url": "http://127.0.0.1:20003"}
        ]

    def test_write_and_remove_apps_dynamic_config_and_legacy_cleanup(self, tmp_path: Path) -> None:
        configs_dir = tmp_path / "traefik1" / ".config" / "state" / "configs"
        configs_dir.mkdir(parents=True)
        legacy = configs_dir / "okd1-apps.yml"
        legacy.write_text("legacy: true\n", encoding="utf-8")

        written = traefik.write_apps_dynamic_config(
            traefik_instance="module/traefik1",
            module_id="okd1",
            apps_domain="apps.okd.example.com",
            ingress_http_port=20003,
            http2https=True,
            base_dir=tmp_path,
        )
        expected = configs_dir / "_okd1-apps.yml"
        assert written == expected
        assert expected.is_file()
        assert not legacy.exists(), "Legacy okd1-apps.yml must be cleaned up on write"
        assert b"\r" not in expected.read_bytes()
        assert yaml.safe_load(expected.read_text(encoding="utf-8"))["http"]["services"]["okd1-apps"]

        # Removing cleans both _okd1-apps.yml and any legacy okd1-apps.yml
        legacy.write_text("legacy: true\n", encoding="utf-8")
        assert traefik.remove_apps_dynamic_config("traefik1", "okd1", base_dir=tmp_path) is True
        assert not expected.exists()
        assert not legacy.exists()
        assert traefik.remove_apps_dynamic_config("traefik1", "okd1", base_dir=tmp_path) is False

    def test_route_builder_validation_errors(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):
            traefik.route_instance_names("")
        with pytest.raises(ValueError):
            traefik.build_console_route("okd1", "bad_host", 20001, True, True)
        with pytest.raises(ValueError):
            traefik.build_console_route("okd1", "okd.example.com", 20001, True, True, backend_host="http://bad")
        with pytest.raises(ValueError):
            traefik.build_dex_route("okd1", "okd.example.com", 0, True, True)
        with pytest.raises(ValueError):
            traefik.build_apps_host_route("okd1", "okd.example.com", 20003, True, True, backend_host="")
        with pytest.raises(ValueError):
            traefik.build_apps_dynamic_config("okd1", "*.apps.example.com", 20003, True)
        with pytest.raises(ValueError):
            traefik.write_apps_dynamic_config("../bad", "okd1", "apps.okd.example.com", 20003, True, base_dir=tmp_path)
