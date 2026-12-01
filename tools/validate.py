#!/usr/bin/env python3
"""Check the icon theme the way `openidea-plugin check` does.

Mirrors crates/ide-host/src/plugins/icons.rs and icon_extensions.rs:
field allow-list, icon id rules, reference integrity, mapping limits,
SVG size and SVG sanitisation.

Usage:
    python tools/validate.py [plugin-root]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover
    tomllib = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
from generate import MAX_ICONS, MAX_MAPPINGS, MAX_SVG, ICON_ID_RE, sanitize_svg  # noqa: E402

THEME_FIELDS = {
    "iconDefinitions", "file", "folder", "folderExpanded", "folderOpen",
    "fileExtensions", "fileNames", "folderNames", "patterns", "overrides",
    "groups", "choices", "accent", "settings",
}

errors: list[str] = []
warnings: list[str] = []


def err(msg: str) -> None:
    errors.append(msg)


def check(root: Path) -> None:
    manifest_path = root / "plugin.toml"
    if not manifest_path.exists():
        return err(f"missing {manifest_path}")
    if tomllib is None:
        return err("python 3.11+ is required to read plugin.toml")
    manifest = tomllib.loads(manifest_path.read_text(encoding="utf-8"))

    for key in ("id", "name", "version", "engines"):
        if key not in manifest:
            err(f"manifest: missing {key}")
    icon_themes = manifest.get("contributes", {}).get("iconThemes", [])
    if not icon_themes:
        return err("manifest: no contributes.iconThemes")
    if "icon-themes" not in (manifest.get("categories") or []):
        warnings.append("manifest: categories should contain 'icon-themes'")

    # plugin icons
    for key in ("icon", "icon-dark"):
        rel = manifest.get(key)
        if not rel:
            continue
        p = (root / rel).resolve()
        if root.resolve() not in p.parents:
            err(f"{key}: path escapes the package")
        elif not p.exists():
            err(f"{key}: missing file {rel}")
        else:
            try:
                sanitize_svg(p.read_text(encoding="utf-8"), where=str(p))
            except Exception as e:  # noqa: BLE001
                err(f"{key}: {e}")

    for decl in icon_themes:
        for key in ("id", "label", "path"):
            if not decl.get(key):
                err(f"iconTheme: missing {key}")
        theme_path = (root / decl["path"]).resolve()
        if root.resolve() not in theme_path.parents:
            err(f"iconTheme {decl.get('id')}: path escapes the package")
            continue
        if not theme_path.exists():
            err(f"iconTheme {decl.get('id')}: missing {decl['path']}")
            continue
        theme = json.loads(theme_path.read_text(encoding="utf-8"))
        check_theme(root, theme_path, theme)


def check_theme(root: Path, theme_path: Path, theme: dict) -> None:
    unknown = set(theme) - THEME_FIELDS
    if unknown:
        err(f"{theme_path.name}: unknown fields {sorted(unknown)}")

    defs: dict = theme.get("iconDefinitions") or {}
    if len(defs) > MAX_ICONS:
        err(f"{theme_path.name}: {len(defs)} icons exceeds {MAX_ICONS}")
    for icon_id, decl in defs.items():
        if not ICON_ID_RE.match(icon_id):
            err(f"icon id {icon_id!r} is invalid")
        if icon_id.endswith("_dark"):
            err(f"icon id {icon_id!r} uses the reserved _dark suffix")
        paths = [decl] if isinstance(decl, str) else list(decl.values())
        for rel in paths:
            p = (root / rel).resolve()
            if root.resolve() not in p.parents:
                err(f"icon {icon_id}: path escapes the package")
                continue
            if not p.exists():
                err(f"icon {icon_id}: missing {rel}")
                continue
            if p.stat().st_size > MAX_SVG:
                err(f"icon {icon_id}: larger than {MAX_SVG >> 10} KiB")
                continue
            try:
                clean = sanitize_svg(p.read_text(encoding="utf-8"), where=str(p))
            except Exception as e:  # noqa: BLE001
                err(f"icon {icon_id}: {e}")
                continue
            if clean != p.read_text(encoding="utf-8"):
                warnings.append(f"icon {icon_id}: not sanitised ({p.name})")

    wanted = defs.keys()
    for key in ("file", "folder", "folderExpanded", "folderOpen"):
        icon = theme.get(key)
        if icon and icon not in wanted:
            err(f"{theme_path.name}: {key} references unknown icon {icon!r}")

    mappings = 0
    for key in ("fileExtensions", "fileNames", "folderNames"):
        table = theme.get(key) or {}
        mappings += len(table)
        seen: set[str] = set()
        for raw, icon in table.items():
            if icon not in wanted:
                err(f"{key}: {raw!r} references unknown icon {icon!r}")
            k = raw.strip()
            k = k.lstrip(".") if key == "fileExtensions" else k
            k = k.lower()
            if not k or "/" in k or "\\" in k:
                err(f"{key}: invalid key {raw!r}")
            if k in seen:
                warnings.append(f"{key}: duplicate key after lowercasing {raw!r}")
            seen.add(k)
    if mappings > MAX_MAPPINGS:
        err(f"{theme_path.name}: {mappings} mappings exceeds {MAX_MAPPINGS}")

    svgs = {p for p in (root / "icons" / "files").glob("*.svg")} if (root / "icons" / "files").exists() else set()
    print(f"theme {theme_path.relative_to(root)}: icons={len(defs)} "
          f"extensions={len(theme.get('fileExtensions') or {})} "
          f"fileNames={len(theme.get('fileNames') or {})} "
          f"folderNames={len(theme.get('folderNames') or {})} mappings={mappings}")
    if svgs:
        print(f"  svg files on disk: {len(svgs)}")


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
    check(root)
    for w in warnings[:20]:
        print(f"warn  {w}")
    if len(warnings) > 20:
        print(f"warn  … {len(warnings) - 20} more")
    for e in errors[:40]:
        print(f"ERROR {e}")
    if len(errors) > 40:
        print(f"ERROR … {len(errors) - 40} more")
    print(f"\n{'FAIL' if errors else 'OK'} — {len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
