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
        ]

    def test_build_console_route(self) -> None:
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

    def test_build_dex_route_always_disables_lets_encrypt(self) -> None:
        route = traefik.build_dex_route(
            module_id="okd1",
            host="okd.example.com",
            dex_port=20002,
            lets_encrypt=True,
            http2https=True,
        )
        assert route == {
            "instance": "okd1-dex",
            "url": "http://127.0.0.1:20002",
            "host": "okd.example.com",
            "path": "/dex",
            "strip_prefix": False,
            "lets_encrypt": False,
            "http2https": True,
        }

    def test_build_apps_dynamic_config_with_and_without_http2https(self) -> None:
        yml_redirect = traefik.build_apps_dynamic_config(
            module_id="okd1",
            apps_domain="Apps.OKD.Example.COM",
            ingress_http_port=20003,
            http2https=True,
        )
        assert "\r" not in yml_redirect
        parsed = yaml.safe_load(yml_redirect)
        routers = parsed["http"]["routers"]
        assert routers["okd1-apps-http"]["entryPoints"] == ["http"]
        assert routers["okd1-apps-http"]["middlewares"] == ["http2https-redirectscheme"]
        assert routers["okd1-apps-http"]["rule"] == r"HostRegexp(`^.+\.apps\.okd\.example\.com$`)"
        assert routers["okd1-apps-https"]["entryPoints"] == ["https"]
        assert routers["okd1-apps-https"]["tls"] == {}
        assert parsed["http"]["services"]["okd1-apps"]["loadBalancer"]["servers"] == [
            {"url": "http://127.0.0.1:20003"}
        ]

        yml_no_redirect = traefik.build_apps_dynamic_config(
            module_id="okd1",
            apps_domain="apps.okd.example.com",
            ingress_http_port=20003,
            http2https=False,
        )
        parsed_no_redirect = yaml.safe_load(yml_no_redirect)
        assert "middlewares" not in parsed_no_redirect["http"]["routers"]["okd1-apps-http"]

    def test_write_and_remove_apps_dynamic_config(self, tmp_path: Path) -> None:
        written = traefik.write_apps_dynamic_config(
            traefik_instance="module/traefik1",
            module_id="okd1",
            apps_domain="apps.okd.example.com",
            ingress_http_port=20003,
            http2https=True,
            base_dir=tmp_path,
        )
        expected = tmp_path / "traefik1" / ".config" / "state" / "configs" / "okd1-apps.yml"
        assert written == expected
        assert expected.is_file()
        assert b"\r" not in expected.read_bytes()
        assert yaml.safe_load(expected.read_text(encoding="utf-8"))["http"]["services"]["okd1-apps"]

        assert traefik.remove_apps_dynamic_config("traefik1", "okd1", base_dir=tmp_path) is True
        assert not expected.exists()
        assert traefik.remove_apps_dynamic_config("traefik1", "okd1", base_dir=tmp_path) is False

    def test_route_builder_validation_errors(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError):
            traefik.route_instance_names("")
        with pytest.raises(ValueError):
            traefik.build_console_route("okd1", "bad_host", 20001, True, True)
        with pytest.raises(ValueError):
            traefik.build_dex_route("okd1", "okd.example.com", 0, True, True)
        with pytest.raises(ValueError):
            traefik.build_apps_dynamic_config("okd1", "*.apps.example.com", 20003, True)
        with pytest.raises(ValueError):
            traefik.write_apps_dynamic_config("../bad", "okd1", "apps.okd.example.com", 20003, True, base_dir=tmp_path)
