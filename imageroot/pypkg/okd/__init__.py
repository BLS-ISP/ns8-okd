"""Core Python library for the NethServer 8 OKD module (ns8-okd)."""

from __future__ import annotations

__version__ = "1.1.0"

DEFAULT_IMAGES: dict[str, str] = {
    "k3s": "docker.io/rancher/k3s:v1.37.3-k3s1",
    "console": "quay.io/openshift/origin-console:4.22",
    "dex": "ghcr.io/dexidp/dex:v2.46.1-distroless",
    "nfs": "docker.io/izdock/nfs-ganesha:15.12-25",
}

__all__ = [
    "DEFAULT_IMAGES",
    "__version__",
]
