#!/usr/bin/env python3
"""Refresh what the overview page serves: docs/ (web fonts, screenshot) and fonts/ (the release).

docs/index.html is written by hand; GitHub Pages serves docs/. Its download button zips fonts/ in
the browser through download-directory.github.io. Run build.py first.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from fontTools.ttLib import TTFont

import build

PAGE = build.ROOT / "docs"
RELEASE = build.ROOT / "fonts"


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


def screenshot() -> None:
    (PAGE / "images").mkdir(parents=True, exist_ok=True)
    shutil.copy(build.ROOT / "images" / "terminal-sample.png", PAGE / "images" / "terminal.png")


if __name__ == "__main__":
    web_fonts()
    release()
    screenshot()
