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
  * `_light` siblings become `{ "light": …, "dark": … }` icon variants, so the
    IDE picks the right one for the current colour theme,
  * icon paths become `icons/files/<name>.svg` inside the package,
  * keys containing `/` become `patterns` with `path: true` (OpenIDEA rejects
    such keys but matches paths with a regex), so `.config/releaserc.yml` and
    `github/workflows` keep their icons,
  * `tools/extra.json` adds file types upstream has no mapping for
    (uni-app, WeChat mini programs, HarmonyOS, …) and a few family rules,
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
k1 k2 k3 k4 filterunits primitiveunits vector-effect shape-rendering isolation mix-blend-mode
""".split())
UNSAFE = ("javascript:", "expression(", "@import", "image(", "image-set(", "src(")
# A `&` that is not one of the five XML entities or a numeric reference makes the
# document unparseable; OpenIDEA's XML reader fails on it rather than guessing.
BARE_AMP = re.compile(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)")

TAG_RE = re.compile(r"<([A-Za-z][\w:.-]*)((?:[^>\"']|\"[^\"]*\"|'[^']*')*?)(/?)>", re.S)
ATTR_RE = re.compile(r"([A-Za-z_:][\w:.-]*)\s*=\s*(?:\"([^\"]*)\"|'([^']*)')")


class SanitizeError(Exception):
    pass


DROPPED_ATTRS: dict[str, int] = {}


def _attr_ok(name: str, value: str) -> bool:
    key = name.lower()
    if key.startswith("on"):
        raise SanitizeError(f"event handler {name} is not allowed")
    if key in ("href", "xlink:href"):
        # An external reference is refused by OpenIDEA and dropping it would leave
        # a <use> pointing at nothing, so the icon would silently lose artwork.
        if not value.startswith("#"):
            raise SanitizeError(f"{name} may only reference a local fragment")
        return True
    if key in ("xmlns", "xmlns:xlink"):
        return True
    if key not in ATTRIBUTES and not key.startswith(("data-", "aria-")):
        # OpenIDEA refuses an unknown attribute, so it cannot be emitted. Count it
        # instead of dropping it silently: `image-rendering` and friends are real
        # upstream attributes that simply have no place in the target format.
        DROPPED_ATTRS[name] = DROPPED_ATTRS.get(name, 0) + 1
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
                if BARE_AMP.search(text):
                    raise SanitizeError("a bare '&' in text is not valid XML")
                out.append(text)
            break
        if lt > pos:
            text = src[pos:lt]
            if text.strip() and not stack:
                raise SanitizeError("text outside the <svg> element")
            if not skip:
                if BARE_AMP.search(text):
                    raise SanitizeError("a bare '&' in text is not valid XML")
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
        seen_attrs: set[str] = set()
        for attr in ATTR_RE.finditer(body):
            key = attr.group(1)
            value = attr.group(2) if attr.group(2) is not None else attr.group(3)
            low = key.lower()
            if low in seen_attrs:
                raise SanitizeError(f"duplicate attribute {key}")
            seen_attrs.add(low)
            if ":" in key and low not in ("xlink:href", "xmlns:xlink"):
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
MAX_PATTERN_LEN = 512
ICON_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
LIGHT_SUFFIX = "_light"

# Fields OpenIDEA's `ThemeFile` accepts (serde deny_unknown_fields).
DROP_TOP_LEVEL = {
    "folderNamesExpanded", "rootFolderNames", "rootFolderNamesExpanded",
    "languageIds", "light", "highContrast", "hidesExplorerArrows",
    "rootFolder", "rootFolderExpanded",
}

# OpenIDEA refused patterns: lookaround, inline flags, named groups, \A/\z,
# Unicode/POSIX classes and class set operations.
UNSUPPORTED_PATTERN = ("\\A", "\\z", "\\Z", "\\p", "\\P", "[[:", "&&", "~~")
RE_SPECIAL = re.compile(r"([.^$*+?()\[\]{}|\\])")


def re_escape(text: str) -> str:
    return RE_SPECIAL.sub(r"\\\1", text)


# OpenIDEA scores a pattern by how many ways one name can match it
# (crates/ide-host/src/plugins/icon_patterns.rs). A `*`/`+` over something that
# is not a single literal or class counts as NAME_LEN, a bounded repeat counts
# as (cost + 1) ** max, and anything above MAX_PATTERN_COST is refused because
# it lets the matcher blow up on one file name.
NAME_LEN = 256
MAX_PATTERN_COST = 4 * NAME_LEN * NAME_LEN


class RepeatedGroup(Exception):
    """Raised for `(…)*` / `(…)+`, which OpenIDEA refuses outright."""


def _pattern_cost(pattern: str) -> int:
    from re import _parser as sre

    def is_atom(item) -> bool:
        # regex_syntax compiles `.` into a character class, so `.*` is accepted.
        return item[0] in (sre.LITERAL, sre.NOT_LITERAL, sre.IN, sre.ANY)

    def seq(items) -> int:
        total = 1
        for op, av in items:
            total *= node(op, av)
        return total

    def node(op, av) -> int:
        if op in (sre.LITERAL, sre.NOT_LITERAL, sre.IN, sre.ANY, sre.AT):
            return 1
        if op is sre.SUBPATTERN:
            return seq(av[-1])
        if op is sre.BRANCH:
            return sum(seq(branch) for branch in av[1])
        if op in (sre.MAX_REPEAT, sre.MIN_REPEAT):
            _, high, sub = av
            if high is sre.MAXREPEAT:
                if len(sub) == 1 and is_atom(sub[0]):
                    return NAME_LEN
                raise RepeatedGroup(pattern)
            return (seq(sub) + 1) ** min(high, 64)
        raise ValueError(f"unsupported construct {op}")

    return seq(list(sre.parse(pattern, 0)))


def path_pattern(literal: str) -> str:
    """Build a path regex that OpenIDEA's bucketed matcher will actually consult.

    `src/ui/patternIndex.ts` files every pattern under a bucket key derived from
    the last top-level `\\.` in its source, and `find()` only looks that bucket up
    by the name's own extension. A subject whose basename has no dot
    (`.github/workflows`, `.config/releaserc`) would be filed under `workflows` /
    `releaserc` and never tested, so its icon would vanish silently. Writing
    `[.]` keeps the dot out of the top-level scan, which drops the pattern into
    the generic bucket that is always consulted.
    """
    body = re_escape(literal)
    if "." not in literal.rsplit("/", 1)[-1]:
        body = body.replace("\\.", "[.]")
    return f"(?:^|/){body}$"


def pattern_error(pattern: str) -> str | None:
    """Return why OpenIDEA would refuse this pattern, or None."""
    if len(pattern) > MAX_PATTERN_LEN:
        return "too long"
    for m in re.finditer(r"\(\?", pattern):
        if not pattern[m.start() + 2:].startswith(":"):
            return "inline flag, lookaround or named group"
    for token in UNSUPPORTED_PATTERN:
        if token in pattern:
            return f"{token} is not supported"
    try:
        cost = _pattern_cost(pattern)
    except RepeatedGroup:
        return "a repeated group (`(…)*`, `(…)+`) is not supported"
    except (ValueError, re.error) as exc:
        return f"cannot be parsed: {exc}"
    if cost > MAX_PATTERN_COST:
        return "too complex: too many ways to match one name"
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="unpacked vsix 'extension' directory")
    ap.add_argument("--out", default=Path(__file__).resolve().parent.parent, help="plugin root")
    ap.add_argument("--extra", default=Path(__file__).resolve().parent / "extra.json",
                    help="hand-maintained additions (default: tools/extra.json)")
    args = ap.parse_args()

    src = Path(args.src)
    out = Path(args.out)
    theme_src = src / "dist" / "material-icons.json"
    icons_src = src / "icons"
    if not theme_src.exists():
        print(f"missing {theme_src}", file=sys.stderr)
        return 1

    data = json.loads(theme_src.read_text(encoding="utf-8"))
    defs_src: dict[str, object] = data["iconDefinitions"]
    extra = json.loads(Path(args.extra).read_text(encoding="utf-8")) if Path(args.extra).exists() else {}

    files_dir = out / "icons" / "files"
    if files_dir.exists():
        shutil.rmtree(files_dir)
    files_dir.mkdir(parents=True)

    # `_light` siblings become the light half of a {light, dark} variant.
    light_of = {
        icon[:-len(LIGHT_SUFFIX)]: icon
        for icon in defs_src
        if icon.endswith(LIGHT_SUFFIX) and icon[:-len(LIGHT_SUFFIX)] in defs_src
    }

    def write_svg(decl: object) -> str | None:
        path = decl["iconPath"] if isinstance(decl, dict) else decl
        svg_path = (icons_src / Path(path).name).resolve()
        if not svg_path.exists():
            print(f"missing svg: {svg_path}", file=sys.stderr)
            return None
        clean = sanitize_svg(svg_path.read_text(encoding="utf-8"), where=str(svg_path))
        (files_dir / svg_path.name).write_text(clean, encoding="utf-8", newline="")
        return f"icons/files/{svg_path.name}"

    defs: dict[str, object] = {}
    variants = 0
    for icon_id, decl in defs_src.items():
        if icon_id.endswith(LIGHT_SUFFIX) and icon_id[:-len(LIGHT_SUFFIX)] in defs_src:
            continue  # merged into its base icon
        if not ICON_ID_RE.match(icon_id):
            print(f"skip invalid icon id: {icon_id}", file=sys.stderr)
            continue
        dark = write_svg(decl)
        if dark is None:
            continue
        light_id = light_of.get(icon_id)
        if light_id:
            light = write_svg(defs_src[light_id])
            if light and light != dark:
                defs[icon_id] = {"light": light, "dark": dark}
                # Keep upstream's `_light` id as its own definition: the ids stay
                # stable for anyone referencing them, and the icon count matches
                # the upstream theme.
                defs[light_id] = light
                variants += 1
                continue
        defs[icon_id] = dark

    path_patterns: list[dict[str, object]] = []
    dropped = {"key": 0, "icon": 0}

    def lower_map(raw: dict[str, str], what: str, strip_dot: bool = False,
                  target: str = "file") -> dict[str, str]:
        kept: dict[str, str] = {}
        for key, icon in raw.items():
            key = key.strip()
            if strip_dot:
                key = key.lstrip(".")
            if icon not in defs:
                dropped["icon"] += 1
                continue
            if "/" in key or "\\" in key:
                # OpenIDEA rejects path keys; match the same literal path instead.
                literal = key.replace("\\", "/").strip("/").lower()
                if literal:
                    path_patterns.append({
                        "pattern": path_pattern(literal),
                        "icon": icon,
                        "target": target,
                        "path": True,
                        "ignoreCase": True,
                    })
                dropped["key"] += 1
                continue
            key = key.lower()
            if not key:
                dropped["key"] += 1
                continue
            kept[key] = icon
        return kept

    theme: dict[str, object] = {
        "iconDefinitions": defs,
        "file": data.get("file"),
        "folder": data.get("folder"),
        "folderExpanded": data.get("folderExpanded"),
        "folderOpen": "folder-open" if "folder-open" in defs else None,
        "fileExtensions": lower_map(data.get("fileExtensions", {}), "fileExtensions", strip_dot=True),
        "fileNames": lower_map(data.get("fileNames", {}), "fileNames"),
        "folderNames": lower_map(data.get("folderNames", {}), "folderNames", target="folder"),
    }

    # Hand-maintained additions; upstream mappings always win.
    added = {"ext": 0, "name": 0, "folder": 0}
    refused: list[str] = []

    def add_extra(section: str, bucket: str, table: dict, target: dict) -> None:
        for key, icon in table.items():
            if icon not in defs:
                refused.append(f"extra.{section} {key!r}: unknown icon {icon!r}")
                continue
            if key.lower() not in target:
                target[key.lower()] = icon
                added[bucket] += 1

    add_extra("fileExtensions", "ext", extra.get("fileExtensions") or {}, theme["fileExtensions"])
    add_extra("fileNames", "name", extra.get("fileNames") or {}, theme["fileNames"])
    add_extra("folderNames", "folder", extra.get("folderNames") or {}, theme["folderNames"])

    patterns: list[dict[str, object]] = []
    seen: set[tuple[str, str, bool]] = set()

    def add_pattern(rule: dict[str, object], *, strict: bool = False) -> bool:
        pattern = str(rule.get("pattern", ""))
        icon = str(rule.get("icon", ""))
        if not pattern or icon not in defs:
            print(f"skip pattern (bad icon): {pattern}", file=sys.stderr)
            return False
        reason = pattern_error(pattern)
        if reason:
            print(f"skip pattern ({reason}): {pattern}", file=sys.stderr)
            if strict:
                refused.append(f"{reason}: {pattern}")
            return False
        target = str(rule.get("target", "file"))
        path = bool(rule.get("path", False))
        key = (pattern, target, path)
        if key in seen:
            return False
        seen.add(key)
        clean_rule: dict[str, object] = {"pattern": pattern, "icon": icon}
        if target != "file":
            clean_rule["target"] = target
        if path:
            clean_rule["path"] = True
        if rule.get("ignoreCase"):
            clean_rule["ignoreCase"] = True
        open_icon = rule.get("openIcon")
        if open_icon:
            if str(open_icon) not in defs:
                print(f"skip pattern (bad openIcon): {pattern}", file=sys.stderr)
                return False
            clean_rule["openIcon"] = open_icon
        if rule.get("group"):
            clean_rule["group"] = rule["group"]
        patterns.append(clean_rule)
        return True

    for rule in extra.get("patterns") or []:
        add_pattern(rule, strict=True)
    for rule in sorted(path_patterns, key=lambda r: len(str(r["pattern"])), reverse=True):
        add_pattern(rule)
    if patterns:
        theme["patterns"] = patterns
    if extra.get("settings"):
        theme["settings"] = extra["settings"]

    theme = {k: v for k, v in theme.items() if v is not None}
    for key in DROP_TOP_LEVEL:
        theme.pop(key, None)

    mappings = sum(len(theme[k]) for k in ("fileExtensions", "fileNames", "folderNames")) + len(patterns)
    print(f"icons={len(defs)} (light/dark pairs={variants}) "
          f"extensions={len(theme['fileExtensions'])} fileNames={len(theme['fileNames'])} "
          f"folderNames={len(theme['folderNames'])} patterns={len(patterns)} mappings={mappings}")
    print(f"added: +{added['ext']} extensions, +{added['name']} fileNames, +{added['folder']} folderNames")
    print(f"path keys recovered as patterns: {dropped['key']} (unusable icons: {dropped['icon']})")
    if DROPPED_ATTRS:
        summary = ", ".join(f"{k} x{v}" for k, v in sorted(DROPPED_ATTRS.items(), key=lambda kv: -kv[1]))
        print(f"SVG attributes not in the target allow-list (dropped): {summary}")
    if len(defs) > MAX_ICONS or mappings > MAX_MAPPINGS:
        print("exceeds OpenIDEA limits", file=sys.stderr)
        return 1
    if refused:
        print(f"{len(refused)} hand-written rule(s) in tools/extra.json would be refused by OpenIDEA",
              file=sys.stderr)
        for line in refused:
            print(f"  {line}", file=sys.stderr)
        return 1

    (out / "icons" / "theme.json").write_text(
        json.dumps(theme, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
    )
    print(f"wrote {out / 'icons' / 'theme.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
