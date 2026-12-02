#!/usr/bin/env python3
"""Build the signed `.oiplugin` package.

Mirrors `openidea-plugin pack`: a BLAKE3 digest over the files the plugin
references (sorted, `rel + \\0 + content + \\0`), an Ed25519 signature over
`openidea-plugin/1\\n<id>\\n<version>\\n<digest>`, and a `SIGNATURE.json` entry.

Usage:
    python tools/pack.py [--key <ed25519-private-key>] [--out <file>]
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import tomllib
import zipfile
from pathlib import Path

import blake3
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_KEY = ROOT.parent / "openidea-dracula-publish" / "journeybyte.key"
EXTRA = [Path("LICENSE"), Path("README.md"), Path("README.zh-CN.md")]


def referenced_files(manifest: dict) -> list[Path]:
    files = [Path("plugin.toml")]
    for key in ("icon", "icon-dark"):
        if manifest.get(key):
            files.append(Path(manifest[key]))
    for decl in manifest.get("contributes", {}).get("iconThemes", []):
        theme_path = Path(decl["path"])
        files.append(theme_path)
        theme = json.loads((ROOT / theme_path).read_text(encoding="utf-8"))
        for icon in (theme.get("iconDefinitions") or {}).values():
            for rel in ([icon] if isinstance(icon, str) else icon.values()):
                files.append(Path(rel))
    return sorted(set(files))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--key", default=DEFAULT_KEY, help="Ed25519 private key (base64 seed)")
    ap.add_argument("--out", help="output file (default: build/<id>-<version>.oiplugin)")
    args = ap.parse_args()

    manifest = tomllib.loads((ROOT / "plugin.toml").read_text(encoding="utf-8"))
    plugin_id, version = manifest["id"], manifest["version"]
    publisher = plugin_id.split(".", 1)[0]
    out = Path(args.out) if args.out else ROOT / "build" / f"{plugin_id}-{version}.oiplugin"
    out.parent.mkdir(parents=True, exist_ok=True)

    digest_files = referenced_files(manifest)
    missing = [str(p) for p in digest_files + EXTRA if not (ROOT / p).exists()]
    if missing:
        print(f"missing files: {missing}", file=sys.stderr)
        return 1

    h = blake3.blake3()
    for rel in digest_files:
        h.update(rel.as_posix().encode("utf-8"))
        h.update(b"\x00")
        h.update((ROOT / rel).read_bytes())
        h.update(b"\x00")
    digest = h.hexdigest()

    seed = base64.b64decode(Path(args.key).read_text(encoding="ascii").strip())
    private = Ed25519PrivateKey.from_private_bytes(seed)
    public = private.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    message = f"openidea-plugin/1\n{plugin_id}\n{version}\n{digest}".encode("utf-8")
    signature = {
        "publisher": publisher,
        "key": base64.b64encode(public).decode("ascii"),
        "signature": base64.b64encode(private.sign(message)).decode("ascii"),
    }

    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in sorted(set(digest_files + EXTRA)):
            z.write(ROOT / rel, rel.as_posix())
        z.writestr("SIGNATURE.json", json.dumps(signature, indent=2) + "\n")

    print(f"package: {out}")
    print(f"files:   {len(set(digest_files + EXTRA)) + 1}")
    print(f"digest:  {digest}")
    print(f"sha256:  {hashlib.sha256(out.read_bytes()).hexdigest()}")
    print(f"bytes:   {out.stat().st_size}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
