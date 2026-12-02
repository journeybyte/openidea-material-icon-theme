#!/usr/bin/env python3
"""Resolve sample paths the way OpenIDEA actually does.

OpenIDEA does not test every pattern against every name. `src/ui/patternIndex.ts`
files each pattern into one of three buckets and `find()` only touches the
buckets a given name can reach:

    generic        always consulted
    byExt[key]     consulted when the name's last dot is followed by `key`
    byFirst[key]   consulted when the name starts with `key` (non-path patterns only)

A pattern filed under a bucket the name can never reach is dead code: the icon
silently disappears. This is exactly how 20 derived path patterns were lost
before, so the bucketing is replayed here instead of a naive `re.search` loop.

Usage:
    python tools/test_matching.py [-v]
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THEME = json.loads((ROOT / "icons" / "theme.json").read_text(encoding="utf-8"))

MAX_STRINGS = 64
SPECIAL = set(".*+?{}()[]|^$\\")
ESCAPED = set(".-_/+()[]{}^$|?*\\")


class _Cur:
    __slots__ = ("src", "at")

    def __init__(self, src: str) -> None:
        self.src = src
        self.at = 0

    def peek(self) -> str | None:
        return self.src[self.at] if self.at < len(self.src) else None


def _product(a: list[str], b: list[str]) -> list[str] | None:
    if len(a) * len(b) > MAX_STRINGS:
        return None
    return [x + y for x in a for y in b]


def _parse_class(c: _Cur) -> list[str] | None:
    chars: list[str] = []
    c.at += 1
    while c.at < len(c.src) and c.src[c.at] != "]":
        ch = c.src[c.at]
        if ch in "^[" :
            return None
        if ch == "-" and chars and c.at + 1 < len(c.src) and c.src[c.at + 1] != "]":
            return None
        if ch == "\\":
            nxt = c.src[c.at + 1] if c.at + 1 < len(c.src) else None
            if not nxt or nxt not in ESCAPED:
                return None
            chars.append(nxt)
            c.at += 2
            continue
        chars.append(ch)
        c.at += 1
    if c.peek() != "]":
        return None
    c.at += 1
    return chars or None


def _parse_atom(c: _Cur) -> list[str] | None:
    ch = c.peek()
    if ch is None:
        return None
    if ch == "(":
        c.at += 3 if c.src.startswith("(?:", c.at) else 1
        if c.peek() == "?":
            return None
        inner = _parse_alternation(c)
        if inner is None or c.peek() != ")":
            return None
        c.at += 1
        return inner
    if ch == "[":
        return _parse_class(c)
    if ch == "\\":
        nxt = c.src[c.at + 1] if c.at + 1 < len(c.src) else None
        if not nxt or nxt not in ESCAPED:
            return None
        c.at += 2
        return [nxt]
    if ch in SPECIAL:
        return None
    c.at += 1
    return [ch]


def _parse_concat(c: _Cur) -> list[str] | None:
    out = [""]
    while c.at < len(c.src) and c.src[c.at] not in "|)":
        atom = _parse_atom(c)
        if atom is None:
            return None
        quantifier = c.peek()
        if quantifier in ("*", "+", "{"):
            return None
        options = atom + [""] if quantifier == "?" else atom
        if quantifier == "?":
            c.at += 1
        nxt = _product(out, options)
        if nxt is None:
            return None
        out = nxt
    return out


def _parse_alternation(c: _Cur) -> list[str] | None:
    out: list[str] = []
    while True:
        branch = _parse_concat(c)
        if branch is None:
            return None
        out.extend(branch)
        if len(out) > MAX_STRINGS:
            return None
        if c.peek() != "|":
            return out
        c.at += 1


def _finite_strings(src: str) -> list[str] | None:
    c = _Cur(src)
    out = _parse_alternation(c)
    return out if out is not None and c.at == len(src) else None


def _scan_top_level(src: str) -> tuple[bool, int]:
    depth = 0
    in_class = False
    last_dot = -1
    alternation = False
    i = 0
    while i < len(src):
        ch = src[i]
        if ch == "\\":
            if not in_class and depth == 0 and i + 1 < len(src) and src[i + 1] == ".":
                last_dot = i
            i += 2
            continue
        if in_class:
            if ch == "]":
                in_class = False
        elif ch == "[":
            in_class = True
        elif ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        elif ch == "|" and depth == 0:
            alternation = True
        i += 1
    return alternation, last_dot


def extension_keys(src: str) -> list[str] | None:
    if not src.endswith("$") or src.endswith("\\$"):
        return None
    alternation, last_dot = _scan_top_level(src)
    if alternation or last_dot < 0:
        return None
    tail = _finite_strings(src[last_dot + 2:-1])
    if tail is None:
        return None
    return list(dict.fromkeys(s[s.rfind(".") + 1:] for s in tail))


def first_char_keys(src: str) -> list[str] | None:
    if not src.startswith("^") or _scan_top_level(src)[0] or len(src) < 2:
        return None
    c = _Cur(src)
    c.at = 1
    atom = _parse_atom(c)
    quantifier = c.peek()
    if atom is None or quantifier in ("?", "*", "+", "{"):
        return None
    if any(s == "" for s in atom):
        return None
    return list(dict.fromkeys(s[0] for s in atom))


_LITERAL_BODY = re.compile(r"^(?:\\.|\[\.\]|[^\\\[\]().*+?{}|^$])+$")


def literal_subject(pattern: str) -> str | None:
    """Recover the path a derived `(?:^|/)<literal>$` pattern was built from."""
    m = re.fullmatch(r"\(\?:\^\|/\)(.*)\$", pattern)
    if not m:
        return None
    body = m.group(1)
    if not _LITERAL_BODY.fullmatch(body):
        return None
    return re.sub(r"\\(.)", r"\1", body.replace("[.]", "."))


class PatternIndex:
    """Mirror of createPatternIndex() from src/ui/patternIndex.ts."""

    def __init__(self, rules: list[dict]) -> None:
        self.by_ext: dict[str, list[dict]] = {}
        self.by_first: dict[str, list[dict]] = {}
        self.generic: list[dict] = []
        for order, rule in enumerate(rules):
            item = dict(rule, order=order, re=self._compile(rule), path=bool(rule.get("path")))
            ext = extension_keys(rule["pattern"])
            if ext:
                for key in dict.fromkeys(k.lower() for k in ext):
                    self.by_ext.setdefault(key, []).append(item)
                continue
            first = None if item["path"] else first_char_keys(rule["pattern"])
            if first:
                for key in dict.fromkeys(k.lower() for k in first):
                    self.by_first.setdefault(key, []).append(item)
            else:
                self.generic.append(item)
        self.dead = [r for r in rules if self._is_dead(r)]

    @staticmethod
    def _compile(rule: dict) -> re.Pattern:
        flags = re.IGNORECASE if rule.get("ignoreCase") else 0
        return re.compile(rule["pattern"], flags)

    @staticmethod
    def _is_dead(rule: dict) -> bool:
        """True when the pattern's own subject can never reach its bucket."""
        subject = literal_subject(rule["pattern"])
        if subject is None:
            return False
        name = subject.rsplit("/", 1)[-1]
        ext = extension_keys(rule["pattern"])
        if ext:
            dot = name.rfind(".")
            return dot < 0 or name[dot + 1:].lower() not in {k.lower() for k in ext}
        if rule.get("path"):
            return False
        first = first_char_keys(rule["pattern"])
        return bool(first) and name[:1].lower() not in {k.lower() for k in first}

    def find(self, name: str, path: str | None) -> dict | None:
        dot = name.rfind(".")
        lists = [
            self.generic,
            self.by_ext.get(name[dot + 1:].lower(), []) if dot >= 0 else [],
            self.by_first.get(name[:1].lower(), []),
        ]
        cursor = [0, 0, 0]
        while True:
            pick = -1
            for i in range(3):
                item = lists[i][cursor[i]] if cursor[i] < len(lists[i]) else None
                if item and (pick < 0 or item["order"] < lists[pick][cursor[pick]]["order"]):
                    pick = i
            if pick < 0:
                return None
            item = lists[pick][cursor[pick]]
            cursor[pick] += 1
            subject = path if item["path"] else name
            if subject is not None and item["re"].search(subject):
                return item


FILE_RULES = [r for r in THEME.get("patterns", []) if r.get("target") != "folder"]
FOLDER_RULES = [r for r in THEME.get("patterns", []) if r.get("target") == "folder"]
FILE_INDEX = PatternIndex(FILE_RULES)
FOLDER_INDEX = PatternIndex(FOLDER_RULES)


def _extensions(name: str) -> list[str]:
    rest = name
    out = []
    while "." in rest:
        rest = rest[rest.index(".") + 1:]
        out.append(rest.lower())
    return out


def match_file(path: str, name: str | None = None, check_path: str | None = None) -> str:
    name = name or path.rsplit("/", 1)[-1]
    hit = FILE_INDEX.find(name, check_path if check_path is not None else path)
    if hit:
        return hit["icon"]
    icon = THEME["fileNames"].get(name.lower())
    if icon:
        return icon
    for ext in _extensions(name):
        icon = THEME["fileExtensions"].get(ext)
        if icon:
            return icon
    return THEME["file"]


def match_folder(path: str, name: str | None = None, expanded: bool = False,
                 holds_open: bool = False) -> str:
    name = name or path.rsplit("/", 1)[-1]
    hit = FOLDER_INDEX.find(name, path)
    if hit:
        open_icon = hit.get("openIcon")
        if holds_open and open_icon:
            return open_icon
        return hit["icon"]
    icon = THEME["folderNames"].get(name.lower())
    if icon:
        return icon
    if holds_open and THEME.get("folderOpen"):
        return THEME["folderOpen"]
    if expanded:
        return THEME.get("folderExpanded") or THEME["folder"]
    return THEME["folder"]


CASES = [
    ("src/App.vue", "vue"),
    ("src/main.ts", "typescript"),
    ("vite.config.ts", "vite"),
    ("package.json", "nodejs"),
    ("README.md", "readme"),
    ("LICENSE", "license"),
    (".eslintrc.cjs", "eslint"),
    (".prettierrc", "prettier"),
    ("tsconfig.build.json", "tsconfig"),
    ("app.min.js", "javascript"),
    ("styles/site.min.css", "css"),
    (".env", "tune"),
    (".env.staging", "tune"),
    (".env.local", "tune"),
    (".env.production.local", "tune"),
    ("config/.env.example", "tune"),
    (".env.sentry-build-plugin", "sentry"),
    (".eslintrc.mjs", "eslint"),
    ("docker-compose.override.yml", "docker"),
    (".github/workflows/ci.yml", "github-actions-workflow"),
    ("repo/.config/releaserc", "semantic-release"),
    ("repo/.config/graphqlrc.json", "graphql"),
    ("repo/src/bashly-strings.yaml", "bashly-strings"),
    ("deploy/nginx.conf", "nginx"),
    ("index.uvue", "vue"),
    ("pages/index.wxml", "html"),
    ("app.wxss", "css"),
    ("unknown.zzz", THEME["file"]),
]

FOLDERS = [
    ("src", "folder-src"),
    ("src/__tests__", "folder-test"),
    ("tests", "folder-test"),
    ("test/__mocks__", "folder-mock"),
    ("prisma/migrations", "folder-migrations"),
    (".github/workflows", "folder-gh-workflows"),
    (".gitea/workflows", "folder-gitea-workflows"),
    ("node_modules", "folder-node"),
    ("whatever", THEME["folder"]),
]


def main() -> int:
    failures = 0
    dead = FILE_INDEX.dead + FOLDER_INDEX.dead
    for rule in dead:
        failures += 1
        print(f"DEAD pattern (bucket unreachable): {rule['pattern']} -> {rule['icon']}")
    for path, want in CASES:
        got = match_file(path)
        if got != want:
            failures += 1
            print(f"FAIL file   {path:36} want {want:24} got {got}")
    for path, want in FOLDERS:
        got = match_folder(path)
        if got != want:
            failures += 1
            print(f"FAIL folder {path:36} want {want:24} got {got}")
    total = len(CASES) + len(FOLDERS)
    print(f"{total - (failures - len(dead))}/{total} matched, {len(dead)} dead patterns")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
