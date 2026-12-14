#!/usr/bin/env python3
"""Refresh what the overview page serves: docs/ (web fonts, screenshot), fonts/ (the release) and
the release zip in dist/, to attach to the GitHub release the download button opens.

docs/index.html is written by hand; GitHub Pages serves docs/. Run build.py first.
"""

from __future__ import annotations

import re
import shutil
import time
import zipfile
from pathlib import Path

from fontTools.ttLib import TTFont

import build

PAGE = build.ROOT / "docs"
RELEASE = build.ROOT / "fonts"
ARCHIVE = build.DIST / f"{build.FAMILY.replace(' ', '')}-{build.VERSION}.zip"


def built(weight: str) -> Path:
    source = build.DIST / build.output_name(weight)
    if not source.exists():
        raise SystemExit(f"No build at {source}; run build.py first")
    return source


def web_fonts() -> None:
    (PAGE / "fonts").mkdir(parents=True, exist_ok=True)
    for weight in build.WEIGHTS:
        # Keep the build's timestamp, so an unchanged font gives the same file.
        font = TTFont(built(weight), recalcTimestamp=False)
        font.flavor = "woff2"
        font.save(PAGE / "fonts" / built(weight).with_suffix(".woff2").name)
    print(f"Wrote {len(build.WEIGHTS)} web fonts to docs/fonts/")


def release() -> None:
    RELEASE.mkdir(exist_ok=True)
    for weight in build.WEIGHTS:
        shutil.copy(built(weight), RELEASE / build.output_name(weight))
    shutil.copy(build.ROOT / "LICENSE", RELEASE / "OFL.txt")
    print(f"Wrote {len(build.WEIGHTS)} fonts and OFL.txt to fonts/")


def archive() -> None:
    """The six fonts and the licence in one folder, stamped with the release date, so equal fonts give an equal zip."""
    stamp = time.strptime(build.RELEASE_DATE, "%Y-%m-%d")[:6]
    files = [RELEASE / build.output_name(weight) for weight in build.WEIGHTS] + [RELEASE / "OFL.txt"]
    with zipfile.ZipFile(ARCHIVE, "w") as zip_file:
        for path in files:
            info = zipfile.ZipInfo(f"{ARCHIVE.stem}/{path.name}", date_time=stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zip_file.writestr(info, path.read_bytes())
    print(f"Wrote {ARCHIVE.relative_to(build.ROOT)}")


def check_version() -> None:
    """Every version the page and the README name is the one being released."""
    for path in (PAGE / "index.html", build.ROOT / "README.md"):
        text = path.read_text(encoding="utf-8")
        named = set(re.findall(r"(?:Version |Ramz Mono |RamzMono-|\"softwareVersion\": \")(\d+\.\d+)", text))
        if named != {build.VERSION}:
            raise SystemExit(f"{path.name} names versions {sorted(named)}, not only {build.VERSION}")


SCREENSHOTS = {"terminal-sample.png": "terminal.png", "editor-vscode.png": "vscode.png",
               "editor-android-studio.png": "android-studio.png", "social-preview.png": "social.png"}


def screenshot() -> None:
    (PAGE / "images").mkdir(parents=True, exist_ok=True)
    for source, served in SCREENSHOTS.items():
        shutil.copy(build.ROOT / "images" / source, PAGE / "images" / served)


if __name__ == "__main__":
    check_version()
    web_fonts()
    release()
    archive()
    screenshot()
