"""Unit tests for okd.traefik."""

from __future__ import annotations

import pytest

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

    def test_build_dex_route(self) -> None:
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
            "lets_encrypt": True,
            "http2https": True,
        }

    def test_build_apps_wildcard_route(self) -> None:
        route = traefik.build_apps_wildcard_route(
            module_id="okd1",
            apps_domain="apps.okd.example.com",
            ingress_port=20003,
            http2https=True,
        )
        assert route["instance"] == "okd1-apps"
        assert route["url"] == "http://127.0.0.1:20003"
        assert route["lets_encrypt"] is False
        assert route["http2https"] is True
        assert route["rule"] == r"HostRegexp(`^.+\.apps\.okd\.example\.com$`)"

    def test_route_builder_validation_errors(self) -> None:
        with pytest.raises(ValueError):
            traefik.route_instance_names("")
        with pytest.raises(ValueError):
            traefik.build_console_route("okd1", "bad_host", 20001, True, True)
        with pytest.raises(ValueError):
            traefik.build_dex_route("okd1", "okd.example.com", 0, True, True)
        with pytest.raises(ValueError):
            traefik.build_apps_wildcard_route("okd1", "*.apps.example.com", 20003, True)
