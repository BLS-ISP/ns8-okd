"""Cross-file synchronization guard for pinned OCI container images."""

from __future__ import annotations

from pathlib import Path

import pytest

from okd import DEFAULT_IMAGES

_REPO_ROOT = Path(__file__).resolve().parents[2]

_SYNC_FILES: tuple[str, ...] = (
    "Dockerfile",
    "build-images.sh",
    "imageroot/update-module.d/20pull_images",
    ".github/workflows/build-and-test.yml",
    ".github/workflows/release.yml",
)


class TestPinnedImageSync:
    def test_default_images_have_four_pinned_non_latest_refs(self) -> None:
        assert set(DEFAULT_IMAGES.keys()) == {"k3s", "console", "dex", "nfs"}
        for key, ref in DEFAULT_IMAGES.items():
            assert ":" in ref, f"Image {key} must have a pinned tag: {ref}"
            assert not ref.endswith(":latest"), f"Image {key} must never use :latest: {ref}"

    @pytest.mark.parametrize("rel_path", _SYNC_FILES)
    def test_packaging_and_ci_files_match_default_images(self, rel_path: str) -> None:
        file_path = _REPO_ROOT / rel_path
        assert file_path.is_file(), f"Missing expected packaging/CI file: {rel_path}"
        content = file_path.read_text(encoding="utf-8")
        missing = [
            f"{key}={ref}"
            for key, ref in DEFAULT_IMAGES.items()
            if ref not in content
        ]
        assert not missing, (
            f"{rel_path} is out of sync with okd.DEFAULT_IMAGES; missing: {', '.join(missing)}"
        )
