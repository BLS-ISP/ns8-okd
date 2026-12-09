"""Regression tests for NS8 UI module logo discovery and asset integrity."""

from __future__ import annotations

import struct
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


def _read_png_dimensions(path: Path) -> tuple[int, int]:
    raw = path.read_bytes()
    assert len(raw) >= 24, f"{path} is too small to be a valid PNG"
    assert raw[:8] == _PNG_MAGIC, f"{path} does not start with PNG magic bytes"
    assert raw[12:16] == b"IHDR", f"{path} is missing PNG IHDR chunk"
    width, height = struct.unpack(">II", raw[16:24])
    return width, height


class TestNs8ModuleLogoAssets:
    def test_ns8_app_list_logo_glob_and_dimensions(self) -> None:
        """NS8 Core cluster.modules._get_downloaded_logos() globs ui/img/*logo*png."""
        public_img_dir = _REPO_ROOT / "ui" / "public" / "img"
        matches = sorted(public_img_dir.glob("*logo*png"))
        expected = public_img_dir / "module_default_logo.png"

        assert expected.is_file(), (
            "Missing ui/public/img/module_default_logo.png required by NS8 Core "
            "cluster.modules._get_downloaded_logos() (glob: img/*logo*png)"
        )
        assert expected in matches
        assert _read_png_dimensions(expected) == (256, 256)

    def test_src_and_public_logos_match_256x256_png(self) -> None:
        src_logo = _REPO_ROOT / "ui" / "src" / "assets" / "module_default_logo.png"
        public_img_logo = _REPO_ROOT / "ui" / "public" / "img" / "module_default_logo.png"

        assert src_logo.is_file(), "Missing ui/src/assets/module_default_logo.png"
        assert public_img_logo.is_file(), "Missing ui/public/img/module_default_logo.png"
        assert _read_png_dimensions(src_logo) == (256, 256)
        assert src_logo.read_bytes() == public_img_logo.read_bytes()
