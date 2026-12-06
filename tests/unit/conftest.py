"""Shared pytest fixtures for ns8-okd unit tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

# Ensure imageroot/pypkg is importable even when pytest is invoked without pyproject.toml
_PYPKG_DIR = Path(__file__).resolve().parents[2] / "imageroot" / "pypkg"
if str(_PYPKG_DIR) not in sys.path:
    sys.path.insert(0, str(_PYPKG_DIR))


@pytest.fixture
def sample_server_env() -> dict[str, str]:
    """Return a realistic NS8 server environment dictionary."""
    return {
        "MODULE_ID": "okd1",
        "OKD_HOST": "okd.example.com",
        "WG_IP": "10.5.4.1",
        "TCP_PORT_CONSOLE": "20001",
        "TCP_PORT_DEX": "20002",
        "TCP_PORT_INGRESS_HTTP": "20003",
        "TCP_PORT_NFS": "20004",
        "TCP_PORT_INGRESS_HTTPS": "20005",
        "TCP_PORT_RESERVED": "20005",
        "OKD_NFS_ENABLED": "false",
        "DEX_CLIENT_SECRET": "super-secret-oidc-client-token",
    }


@pytest.fixture
def sample_raw_kubeconfig() -> str:
    """Return a realistic k3s-generated kubeconfig YAML."""
    return """apiVersion: v1
clusters:
- cluster:
    certificate-authority-data: LS0tLS1CRUdJTiBDRVJUSUZJQ0FURS0tLS0tCg==
    server: https://127.0.0.1:6443
  name: default
contexts:
- context:
    cluster: default
    user: default
  name: default
current-context: default
kind: Config
preferences: {}
users:
- name: default
  user:
    client-certificate-data: LS0tLS1CRUdJTiBDTElFTlQtLS0tLQo=
    client-key-data: LS0tLS1CRUdJTiBLRVktLS0tLQo=
"""
