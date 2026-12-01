#!/usr/bin/env python3
"""Convert the VS Code Material Icon Theme into an OpenIDEA icon theme.

Upstream: https://github.com/material-extensions/vscode-material-icon-theme (MIT)

Usage:
    python tools/generate.py --src <unpacked-vsix>/extension

`--src` must contain `dist/material-icons.json` and `icons/*.svg`
(that is what the published .vsix ships, no upstream build needed).

What changes compared with the VS Code file:
  * only fields OpenIDEA understands are kept; `folderNamesExpanded`,
    `rootFolder*`, `languageIds`, `light`, `highContrast` and
    `hidesExplorerArrows` are dropped (OpenIDEA has no equivalent),
  * icon paths become `icons/files/<name>.svg` inside the package,
  * keys containing `/` are dropped (OpenIDEA rejects them),
  * every SVG is sanitised with the same allow-list OpenIDEA applies at
    install time, so `openidea-plugin check` cannot reject the package.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path

# --- OpenIDEA sanitiser allow-lists (crates/ide-host/src/plugins/icons.rs) ---

ELEMENTS = {
    "svg", "g", "path", "circle", "ellipse", "line", "polyline", "polygon", "rect",
    "defs", "lineargradient", "radialgradient", "stop", "clippath", "mask", "use",
    "symbol", "pattern", "text", "tspan", "filter", "fegaussianblur", "feoffset",
    "feblend", "fecolormatrix", "feflood", "fecomposite", "femerge", "femergenode",
    "fedropshadow",
}
STRIPPED = {"title", "desc", "metadata"}
ATTRIBUTES = set("""
id class viewbox width height x y x1 y1 x2 y2 cx cy r rx ry fx fy d points transform
fill fill-opacity fill-rule clip-rule clip-path mask stroke stroke-width stroke-linecap
stroke-linejoin stroke-miterlimit stroke-dasharray stroke-dashoffset stroke-opacity
opacity offset stop-color stop-opacity gradientunits gradienttransform spreadmethod
patternunits patterncontentunits patterntransform clippathunits maskunits maskcontentunits
preserveaspectratio style href xlink:href xmlns xmlns:xlink version font-family font-size
font-weight text-anchor dominant-baseline letter-spacing display visibility color filter
in in2 result stddeviation dx dy mode operator values type flood-color flood-opacity
k1 k2 k3 k4
""".split())
UNSAFE = ("javascript:", "expression(", "@import", "image(", "image-set(", "src(")

TAG_RE = re.compile(r"<([A-Za-z][\w:.-]*)((?:[^>\"']|\"[^\"]*\"|'[^']*')*?)(/?)>", re.S)
ATTR_RE = re.compile(r"([A-Za-z_:][\w:.-]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")


class SanitizeError(Exception):
    pass


def _attr_ok(name: str, value: str) -> bool:
    key = name.lower()
    if key.startswith("on"):
        raise SanitizeError(f"event handler {name} is not allowed")
    if key in ("href", "xlink:href"):
        return value.startswith("#")
    if key in ("xmlns", "xmlns:xlink"):
        return True
    if key not in ATTRIBUTES and not key.startswith(("data-", "aria-")):
        return False
    low = value.lower()
    if any(token in low for token in UNSAFE) or "\\" in value:
        raise SanitizeError("unsafe value")
    rest = low
    while "url(" in rest:
        inner = rest[rest.index("url(") + 4:].lstrip().lstrip("\"'")
        if not inner.startswith("#"):
            raise SanitizeError("url() may only reference a local fragment")
        rest = rest[rest.index("url(") + 4:]
    return True


def sanitize_svg(src: str, where: str = "") -> str:
    """Return the SVG with everything OpenIDEA would reject removed."""
    out: list[str] = []
    pos = 0
    stack: list[str] = []
    skip = 0
    seen_root = False
    n = len(src)
    while pos < n:
        lt = src.find("<", pos)
        if lt < 0:
            text = src[pos:]
            if text.strip() and not stack:
                raise SanitizeError("text outside the <svg> element")
            if not skip:
                out.append(text)
            break
        if lt > pos:
            text = src[pos:lt]
            if text.strip() and not stack:
                raise SanitizeError("text outside the <svg> element")
            if not skip:
                out.append(text)
        if src.startswith("<!--", lt):
            end = src.find("-->", lt)
            if end < 0:
                raise SanitizeError("unterminated comment")
            pos = end + 3
            continue
        if src.startswith("<?", lt):
            end = src.find("?>", lt)
            if end < 0:
                raise SanitizeError("unterminated processing instruction")
            pos = end + 2
            continue
        if src.startswith("<!", lt):
            raise SanitizeError("DTDs, entities and CDATA are not allowed")
        if src.startswith("</", lt):
            end = src.find(">", lt)
            if end < 0:
                raise SanitizeError("unterminated closing tag")
            name = src[lt + 2:end].strip().lower()
            pos = end + 1
            if not stack:
                raise SanitizeError(f"unexpected </{name}>")
            opened = stack.pop()
            if opened != name:
                raise SanitizeError(f"</{name}> does not close <{opened}>")
            if skip:
                skip -= 1
            else:
                out.append(f"</{name}>")
            continue

        m = TAG_RE.match(src, lt)
        if not m:
            raise SanitizeError("unterminated tag")
        raw_name, body, slash = m.group(1), m.group(2), m.group(3)
        name = raw_name.lower()
        self_closing = bool(slash) or body.rstrip().endswith("/")
        body = body.rstrip().rstrip("/")
        pos = m.end()

        if not stack:
            if seen_root or name != "svg":
                raise SanitizeError("the file must contain exactly one <svg> element")
            seen_root = True
        if not self_closing:
            stack.append(name)
        if skip:
            if not self_closing:
                skip += 1
            continue
        if name in STRIPPED or ":" in name:
            if not self_closing:
                skip = 1
            continue
        if name not in ELEMENTS:
            raise SanitizeError(f"<{raw_name}> is not allowed")

        kept: list[str] = []
        for attr in ATTR_RE.finditer(body):
            key = attr.group(1)
            value = attr.group(2) if attr.group(2) is not None else attr.group(3)
            if ":" in key and key.lower() not in ("xlink:href", "xmlns:xlink"):
                continue  # inkscape:*, xml:space, sodipodi:*
            if not _attr_ok(key, value):
                continue
            kept.append(f'{key}="{value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace(chr(34), "&quot;")}"')
        out.append("<" + raw_name + (" " + " ".join(kept) if kept else "") + ("/>" if self_closing else ">"))

    if stack:
        raise SanitizeError(f"<{stack[-1]}> is not closed")
    if not seen_root:
        raise SanitizeError("no <svg> element")
    result = "".join(out)
    if where and len(result.encode()) > MAX_SVG:
        raise SanitizeError(f"larger than {MAX_SVG >> 10} KiB")
    return result


MAX_SVG = 64 << 10
MAX_ICONS = 5000
MAX_MAPPINGS = 20_000
ICON_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")

# Fields OpenIDEA's `ThemeFile` accepts (serde deny_unknown_fields).
DROP_TOP_LEVEL = {
    "folderNamesExpanded", "rootFolderNames", "rootFolderNamesExpanded",
    "languageIds", "light", "highContrast", "hidesExplorerArrows",
    "rootFolder", "rootFolderExpanded",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="unpacked vsix 'extension' directory")
    ap.add_argument("--out", default=Path(__file__).resolve().parent.parent, help="plugin root")
    args = ap.parse_args()

    src = Path(args.src)
    out = Path(args.out)
    theme_src = src / "dist" / "material-icons.json"
    icons_src = src / "icons"
    if not theme_src.exists():
        print(f"missing {theme_src}", file=sys.stderr)
        return 1

    data = json.loads(theme_src.read_text(encoding="utf-8"))
    defs_src: dict[str, dict] = data["iconDefinitions"]

    defs: dict[str, str] = {}
    files_dir = out / "icons" / "files"
    if files_dir.exists():
        shutil.rmtree(files_dir)
    files_dir.mkdir(parents=True)

    written = 0
    for icon_id, decl in defs_src.items():
        if not ICON_ID_RE.match(icon_id) or icon_id.endswith("_dark"):
            print(f"skip invalid icon id: {icon_id}", file=sys.stderr)
            continue
        path = decl["iconPath"] if isinstance(decl, dict) else decl
        svg_path = (icons_src / Path(path).name).resolve()
        if not svg_path.exists():
            print(f"missing svg for {icon_id}: {svg_path}", file=sys.stderr)
            continue
        clean = sanitize_svg(svg_path.read_text(encoding="utf-8"), where=str(svg_path))
        (files_dir / svg_path.name).write_text(clean, encoding="utf-8")
        defs[icon_id] = f"icons/files/{svg_path.name}"
        written += 1

    def lower_map(raw: dict[str, str], what: str, strip_dot: bool = False) -> dict[str, str]:
        kept: dict[str, str] = {}
        dropped = 0
        for key, icon in raw.items():
            key = key.strip()
            if strip_dot:
                key = key.lstrip(".")
            key = key.lower()
            if not key or "/" in key or "\\" in key:
                dropped += 1
                continue
            if icon in defs:
                kept[key] = icon
            else:
                dropped += 1
        if dropped:
            print(f"{what}: dropped {dropped} unusable keys", file=sys.stderr)
        return kept

    theme: dict[str, object] = {
        "iconDefinitions": defs,
        "file": data.get("file"),
        "folder": data.get("folder"),
        "folderExpanded": data.get("folderExpanded"),
        "fileExtensions": lower_map(data.get("fileExtensions", {}), "fileExtensions", strip_dot=True),
        "fileNames": lower_map(data.get("fileNames", {}), "fileNames"),
        "folderNames": lower_map(data.get("folderNames", {}), "folderNames"),
    }
    theme = {k: v for k, v in theme.items() if v is not None}
    for key in DROP_TOP_LEVEL:
        theme.pop(key, None)

    mappings = sum(len(theme[k]) for k in ("fileExtensions", "fileNames", "folderNames"))
    print(f"icons={written} extensions={len(theme['fileExtensions'])} "
          f"fileNames={len(theme['fileNames'])} folderNames={len(theme['folderNames'])} "
          f"mappings={mappings}")
    if written > MAX_ICONS or mappings > MAX_MAPPINGS:
        print("exceeds OpenIDEA limits", file=sys.stderr)
        return 1

    (out / "icons" / "theme.json").write_text(
        json.dumps(theme, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print(f"wrote {out / 'icons' / 'theme.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
