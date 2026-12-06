#!/usr/bin/env python3
"""Automated NS8 Cockpit UI i18n, metadata, and safety audit for ns8-okd."""
from __future__ import annotations

import json
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UI_DIR = ROOT / "ui"
I18N_DIR = UI_DIR / "public" / "i18n"
SRC_DIR = UI_DIR / "src"
METADATA_FILE = UI_DIR / "public" / "metadata.json"
LOGO_FILE = SRC_DIR / "assets" / "module_default_logo.png"

REQUIRED_NS8_KEYS = [
    "action.list-installed-modules",
    "task.cannot_create_task",
    "error.cannot_retrieve_installed_modules",
    "error.cannot_retrieve_module_info",
]

FORBIDDEN_PATTERNS = [
    (
        "createSuccessNotificationForApp",
        "Forbidden NS8 UI method 'createSuccessNotificationForApp' does not exist in @nethserver/ns8-ui-lib",
    ),
]


def flatten_dict(data: dict, prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for key, value in data.items():
        full_key = f"{prefix}.{key}" if prefix else key
        if isinstance(value, dict):
            flat.update(flatten_dict(value, full_key))
        elif isinstance(value, str):
            flat[full_key] = value
        else:
            raise TypeError(
                f"Expected string or object at i18n key '{full_key}', got {type(value).__name__}"
            )
    return flat


def check_translations() -> tuple[list[str], set[str]]:
    errors: list[str] = []
    en_path = I18N_DIR / "en" / "translation.json"
    de_path = I18N_DIR / "de" / "translation.json"

    for lang_path in (en_path, de_path):
        if not lang_path.is_file():
            errors.append(f"Missing translation file: {lang_path}")
    if errors:
        return errors, set()

    en_flat = flatten_dict(json.loads(en_path.read_text(encoding="utf-8")))
    de_flat = flatten_dict(json.loads(de_path.read_text(encoding="utf-8")))

    en_keys = set(en_flat.keys())
    de_keys = set(de_flat.keys())

    missing_in_de = sorted(en_keys - de_keys)
    missing_in_en = sorted(de_keys - en_keys)

    if missing_in_de:
        errors.append(f"Keys missing in de/translation.json: {missing_in_de}")
    if missing_in_en:
        errors.append(f"Keys missing in en/translation.json: {missing_in_en}")

    for key, val in sorted(en_flat.items()):
        if not val.strip():
            errors.append(f"Empty translation value in en/translation.json for '{key}'")
    for key, val in sorted(de_flat.items()):
        if not val.strip():
            errors.append(f"Empty translation value in de/translation.json for '{key}'")

    for req_key in REQUIRED_NS8_KEYS:
        if req_key not in en_keys:
            errors.append(f"Required NS8 core key missing in en/translation.json: '{req_key}'")
        if req_key not in de_keys:
            errors.append(f"Required NS8 core key missing in de/translation.json: '{req_key}'")

    return errors, en_keys & de_keys


def check_source_files(valid_keys: set[str]) -> list[str]:
    errors: list[str] = []
    t_call_re = re.compile(r"\$t\(\s*['\"]([a-zA-Z0-9_.-]+)['\"]")

    for src_file in sorted(SRC_DIR.rglob("*")):
        if src_file.suffix not in {".vue", ".js"} or not src_file.is_file():
            continue
        content = src_file.read_text(encoding="utf-8")
        rel = src_file.relative_to(ROOT)

        for pattern, message in FORBIDDEN_PATTERNS:
            if pattern in content:
                errors.append(f"{rel}: {message}")

        for match in t_call_re.finditer(content):
            key = match.group(1)
            # Ignore dynamic prefixes ending with a dot like "action."
            if key.endswith("."):
                continue
            if valid_keys and key not in valid_keys:
                errors.append(f"{rel}: Referenced i18n key '{key}' not found in en/de translations")

        # Verify Carbon icon tags in Vue templates are registered in components
        if src_file.suffix == ".vue":
            icon_imports = re.findall(
                r"import\s+([A-Z][A-Za-z0-9_]*(?:16|20|24|32))\s+from\s+['\"]@carbon/icons-vue",
                content,
            )
            template_match = re.search(r"<template>(.*)</template>", content, re.DOTALL)
            script_match = re.search(r"<script>(.*)</script>", content, re.DOTALL)
            if template_match and script_match:
                template_body = template_match.group(1)
                script_body = script_match.group(1)
                comp_match = re.search(r"components\s*:\s*\{([^}]*)\}", script_body, re.DOTALL)
                comp_block = comp_match.group(1) if comp_match else ""
                data_match = re.search(r"data\s*\(\s*\)\s*\{\s*return\s*\{(.*?)\n\s*\};", script_body, re.DOTALL)
                data_block = data_match.group(1) if data_match else ""

                for icon_name in icon_imports:
                    used_as_tag = bool(re.search(rf"<{icon_name}\b", template_body))
                    used_as_prop = bool(re.search(rf":icon\s*=\s*['\"]{icon_name}['\"]", template_body))
                    if used_as_tag and not re.search(rf"\b{icon_name}\b", comp_block):
                        errors.append(
                            f"{rel}: Carbon icon <{icon_name} /> used in template is not registered in components"
                        )
                    if used_as_prop and not re.search(rf"\b{icon_name}\b", data_block):
                        errors.append(
                            f"{rel}: Carbon icon :icon=\"{icon_name}\" is not exposed in data()"
                        )

    main_js = SRC_DIR / "main.js"
    if not main_js.is_file():
        errors.append("Missing ui/src/main.js")
    else:
        main_content = main_js.read_text(encoding="utf-8")
        if 'fallbackLocale: "en"' not in main_content and "fallbackLocale: 'en'" not in main_content:
            errors.append("ui/src/main.js must configure fallbackLocale: 'en'")
        if not re.search(r"messages\s*:\s*\{[^}]*\ben\s*:[^}]*\bde\s*:", main_content, re.DOTALL):
            errors.append("ui/src/main.js must load both 'en' and 'de' messages in VueI18n")

    return errors


def check_metadata() -> list[str]:
    errors: list[str] = []
    if not METADATA_FILE.is_file():
        return [f"Missing metadata file: {METADATA_FILE}"]

    meta = json.loads(METADATA_FILE.read_text(encoding="utf-8"))
    if meta.get("name") != "OKD":
        errors.append(f"metadata.json: expected name 'OKD', got {meta.get('name')!r}")
    if not meta.get("upstream_name"):
        errors.append("metadata.json: missing non-empty 'upstream_name'")
    if meta.get("source") != "ghcr.io/bls-isp/okd":
        errors.append(f"metadata.json: expected source 'ghcr.io/bls-isp/okd', got {meta.get('source')!r}")
    if "license" in meta:
        errors.append("metadata.json: top-level 'license' is non-standard in NS8 schema (use docs.terms_url)")

    categories = meta.get("categories")
    if not isinstance(categories, list) or not {"development", "system_administration"}.issubset(set(categories)):
        errors.append("metadata.json: categories must include 'development' and 'system_administration'")

    desc = meta.get("description")
    required_langs = ("en", "de", "fr", "it", "es")
    if not isinstance(desc, dict) or any(not desc.get(lang) for lang in required_langs):
        errors.append(
            f"metadata.json: description must include non-empty {', '.join(required_langs)} entries"
        )
    elif len(desc["en"]) < 100:
        errors.append(
            f"metadata.json: description.en should be >= 100 chars for ns8-apps quality score (got {len(desc['en'])})"
        )

    if not isinstance(meta.get("authors"), list) or len(meta["authors"]) == 0:
        errors.append("metadata.json: authors must be a non-empty list")

    docs = meta.get("docs")
    required_docs = ("documentation_url", "bug_url", "code_url", "terms_url", "relnotes_url")
    if not isinstance(docs, dict) or any(not docs.get(k) for k in required_docs):
        errors.append(f"metadata.json: docs must include {', '.join(required_docs)}")

    return errors


def check_logo() -> list[str]:
    errors: list[str] = []
    if not LOGO_FILE.is_file():
        return [f"Missing 256x256 PNG logo: {LOGO_FILE}"]

    raw = LOGO_FILE.read_bytes()
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        errors.append(f"{LOGO_FILE.relative_to(ROOT)}: not a valid PNG file")
        return errors

    width, height = struct.unpack("!II", raw[16:24])
    if (width, height) != (256, 256):
        errors.append(
            f"{LOGO_FILE.relative_to(ROOT)}: expected 256x256 PNG, got {width}x{height}"
        )

    return errors


def main() -> int:
    all_errors: list[str] = []
    i18n_errors, valid_keys = check_translations()
    all_errors.extend(i18n_errors)
    all_errors.extend(check_source_files(valid_keys))
    all_errors.extend(check_metadata())
    all_errors.extend(check_logo())

    if all_errors:
        print("UI / i18n verification FAILED:", file=sys.stderr)
        for err in all_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"UI / i18n verification PASSED: {len(valid_keys)} keys verified in en & de, "
        f"all {len(REQUIRED_NS8_KEYS)} NS8 core keys present, metadata & 256x256 PNG logo valid, "
        f"zero forbidden API calls, all Carbon icons registered."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
