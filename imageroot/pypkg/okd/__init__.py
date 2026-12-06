"""Core Python library for the NethServer 8 OKD module (ns8-okd)."""

from __future__ import annotations

__version__ = "1.0.0"

DEFAULT_IMAGES: dict[str, str] = {
    "k3s": "docker.io/rancher/k3s:v1.31.4-k3s1",
    "console": "quay.io/openshift/origin-console:4.17",
    "dex": "ghcr.io/dexidp/dex:v2.41.1",
    "nfs": "quay.io/nfs-ganesha/nfs-ganesha:v5.9",
}

__all__ = [
    "DEFAULT_IMAGES",
    "__version__",
]
