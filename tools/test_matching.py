#!/usr/bin/env python3
"""Resolve sample paths the way OpenIDEA's icon theme matcher does.

Patterns first (whole path when `path` is set, otherwise the name), then exact
file names, then the longest extension, then the folder name, then the
generic `file` / `folder` icon.

Usage:
    python tools/test_matching.py
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
THEME = json.loads((ROOT / "icons" / "theme.json").read_text(encoding="utf-8"))

COMPILED = [
    (re.compile(rule["pattern"], re.IGNORECASE if rule.get("ignoreCase") else 0), rule)
    for rule in THEME.get("patterns", [])
]


def match_file(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    for rx, rule in COMPILED:
        if rule.get("target") == "folder":
            continue
        subject = path if rule.get("path") else name
        if rx.search(subject):
            return rule["icon"]
    icon = THEME["fileNames"].get(name.lower())
    if icon:
        return icon
    parts = name.split(".")
    for i in range(1, len(parts)):
        icon = THEME["fileExtensions"].get(".".join(parts[i:]).lower())
        if icon:
            return icon
    return THEME["file"]


def match_folder(path: str) -> str:
    name = path.rsplit("/", 1)[-1]
    for rx, rule in COMPILED:
        if rule.get("target") != "folder":
            continue
        subject = path if rule.get("path") else name
        if rx.search(subject):
            return rule["icon"]
    icon = THEME["folderNames"].get(name.lower())
    if icon:
        return icon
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
    (".eslintrc.mjs", "eslint"),
    ("docker-compose.override.yml", "docker"),
    (".github/workflows/ci.yml", "github-actions-workflow"),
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
    ("node_modules", "folder-node"),
    ("whatever", THEME["folder"]),
]


def main() -> int:
    failures = 0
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
    print(f"{total - failures}/{total} matched")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
