#!/usr/bin/env python3
"""Package the add-on into dist/dabloon-tokens-<version>.zip for sharing or AMO."""

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"

FILES = [
    "manifest.json",
    "sites.js",
    "content.js",
    "popup.html",
    "popup.css",
    "popup.js",
    "icons/icon.svg",
    "icons/icon-16.png",
    "icons/icon-32.png",
    "icons/icon-48.png",
    "icons/icon-128.png",
    "README.md",
]


def main() -> None:
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    DIST.mkdir(exist_ok=True)
    output = DIST / f"dabloon-tokens-{version}.zip"

    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for relative in FILES:
            source = ROOT / relative
            if not source.is_file():
                raise FileNotFoundError(f"Missing file needed for the package: {relative}")
            archive.write(source, arcname=relative)

    size_kb = output.stat().st_size / 1024
    print(f"Built {output.relative_to(ROOT)} ({size_kb:.1f} KiB)")


if __name__ == "__main__":
    main()
