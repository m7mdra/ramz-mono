"""Hyperglot support per language and check, as JSON. Runs in .venv-qa.

Usage: hyperglot_check.py <font> <iso>...
"""

import json
import logging
import sys

from hyperglot.checker import FontChecker

CHECKS = {
    "letters": {"check": ["base"]},
    "letters and marks": {"check": ["base"], "marks": True},
    "joining and mark attachment": {"check": ["base"], "marks": True, "shaping": True},
    "extended letters": {"check": ["auxiliary"]},
    "punctuation": {"check": ["punctuation"]},
    "numerals": {"check": ["numerals"]},
}


class Collect(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


def main() -> None:
    font, isos = sys.argv[1], sys.argv[2:]
    collect = Collect()
    logging.getLogger().addHandler(collect)
    logging.getLogger().setLevel(logging.WARNING)
    checker = FontChecker(font)
    result = {}
    for iso in isos:
        result[iso] = {}
        for label, options in CHECKS.items():
            collect.messages.clear()
            ok = checker.supports_language(iso, report_missing=50, report_marks=50, report_joining=50, **options)
            result[iso][label] = {"ok": bool(ok), "notes": list(collect.messages)}
    json.dump(result, sys.stdout, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
