#!/usr/bin/env python3
"""Run the Arabic QA kit on a Ramz Mono build and write dist/qa/report.html.

Tools: FontBakery and Hyperglot (.venv-qa), Shaperglot (.venv-qa/bin/shaperglot, from cargo), Core
Text (tools/qa/coretext.swift, compiled with swiftc), and check.py. FontBakery also runs on Fira
Code and Cascadia Code, so each finding says whether Ramz Mono inherited it.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import uharfbuzz as hb

import build
import fixes
from fontTools.ttLib import TTFont

QA = build.DIST / "qa"
TOOLS = build.ROOT / "tools" / "qa"
QA_ENV = build.ROOT / ".venv-qa"
SHAPERGLOT = {"ar_Arab": "Arabic", "fa_Arab": "Persian", "ur_Arab": "Urdu"}
HYPERGLOT = {"arb": "Arabic", "pes": "Persian", "urd": "Urdu"}
INVISIBLE = {"uni200C", "uni200D", "uni200E", "uni200F", "space"}
STATUS_ORDER = ("FATAL", "ERROR", "FAIL", "WARN")
ACCEPTED = json.loads((build.ROOT / "data" / "qa-accepted.json").read_text(encoding="utf-8"))


def accepted_finding(check_id: str, finding: dict, fira_glyphs: set[str]) -> str | None:
    """The reason a finding is accepted, if a rule in data/qa-accepted.json covers all of it."""
    messages = finding["messages"]
    for rule in ACCEPTED["fontbakery"]:
        if rule["check"] != check_id or finding["result"] not in rule.get("levels", ["WARN"]):
            continue
        if rule.get("only_fira_glyphs"):
            flagged = {g for m in messages for g in re.findall(r"Glyph name: (\S+)", m)}
            if not flagged or flagged - fira_glyphs:
                continue
        if "only_if" in rule and not all(rule["only_if"] in m for m in messages):
            continue
        if "unless" in rule and any(re.search(rule["unless"], m) for m in messages):
            continue
        return rule["reason"]
    return None


def accepted_shaping(text: str) -> str | None:
    return next((r["reason"] for r in ACCEPTED["coretext"] if re.search(r["pattern"], text)), None)


def run(command: list, cwd: Path = QA) -> subprocess.CompletedProcess:
    return subprocess.run([str(c) for c in command], capture_output=True, text=True, cwd=cwd)


def baselines(work: Path, weight: str) -> dict[str, Path]:
    fira = build.extract(build.FIRA, build.fira_member(weight), work)
    cascadia = work / f"CascadiaCode-{weight}.ttf"
    build.cascadia_instance(build.extract(build.CASCADIA, build.CASCADIA_MEMBER, work), weight).save(cascadia)
    return {"Fira Code": fira, "Cascadia Code": cascadia}


# FontBakery


def fontbakery(font: Path, label: str) -> dict[str, dict]:
    report = QA / f"fontbakery-{label}.json"
    report.unlink(missing_ok=True)
    result = run([QA_ENV / "bin" / "fontbakery", "check-universal", font, "--loglevel", "WARN", "--no-progress", "--full-lists", "--json", report])
    if not report.exists():
        # A missing report is a failure, never a clean run.
        return {"fontbakery": {"result": "ERROR", "description": "FontBakery did not run", "messages": [result.stderr[-2000:]]}}
    findings = {}
    for section in json.loads(report.read_text())["sections"]:
        for check in section["checks"]:
            if check["result"] in STATUS_ORDER:
                check_id = re.sub(r"^<FontBakeryCheck:|>$", "", check["key"][1])
                messages = [log["message"]["message"] for log in check["logs"] if log["status"] in STATUS_ORDER]
                findings[check_id] = {"result": check["result"], "description": check["description"], "messages": messages}
    return findings


def fontbakery_section(ours: dict, others: dict[str, dict], fira_glyphs: set[str]) -> str:
    rows, open_findings, accepted = [], 0, 0
    for check_id, finding in sorted(ours.items(), key=lambda kv: (STATUS_ORDER.index(kv[1]["result"]), kv[0])):
        inherited = [name for name, findings in others.items() if check_id in findings]
        origin = "also in " + " and ".join(inherited) if inherited else "<b>new in Ramz Mono</b>"
        reason = accepted_finding(check_id, finding, fira_glyphs)
        accepted += bool(reason)
        open_findings += not reason
        detail = "<br>".join(html.escape(m[:400]) for m in finding["messages"][:3])
        verdict = f"<br><b>Accepted:</b> {html.escape(reason)}" if reason else ""
        rows.append(
            f'<tr class="{"accepted" if reason else finding["result"].lower()}"><td>{"accepted" if reason else finding["result"]}</td>'
            f'<td><code>{html.escape(check_id)}</code><br><small>{html.escape(finding["description"])}</small></td>'
            f"<td>{origin}</td><td><small>{detail}{verdict}</small></td></tr>"
        )
    status = "ok" if open_findings == 0 else "attention"
    summary = f"{open_findings} open findings; {accepted} accepted with a reason in data/qa-accepted.json"
    table = "<table><tr><th>Result</th><th>Check</th><th>Origin</th><th>Details</th></tr>" + "".join(rows) + "</table>"
    return card("FontBakery, universal profile", status, summary, table)


# Shaperglot and Hyperglot


def shaperglot_section(font: Path) -> str:
    result = run([QA_ENV / "bin" / "shaperglot", "check", "--fix", font, *SHAPERGLOT])
    text = (result.stdout + result.stderr).strip()
    complete = len(re.findall(r"complete support", text))
    status = "ok" if complete == len(SHAPERGLOT) else "attention"
    summary = f"complete support for {complete} of {len(SHAPERGLOT)}: {', '.join(SHAPERGLOT.values())}"
    return card("Shaperglot, language support by shaping", status, summary, f"<pre>{html.escape(text)}</pre>")


def hyperglot_section(font: Path) -> str:
    result = run([QA_ENV / "bin" / "python", TOOLS / "hyperglot_check.py", font, *HYPERGLOT])
    if result.returncode or not result.stdout.strip():
        return card("Hyperglot, orthography and shaping", "attention", "Hyperglot did not run", f"<pre>{html.escape(result.stderr[-3000:])}</pre>")
    data = json.loads(result.stdout)
    checks = list(next(iter(data.values()), {}))
    head = "".join(f"<th>{html.escape(c)}</th>" for c in checks)
    rows, failed = [], 0
    for iso, language in HYPERGLOT.items():
        cells = []
        for check in checks:
            entry = data[iso][check]
            failed += not entry["ok"]
            note = "<br>".join(html.escape(n) for n in entry["notes"][:3])
            cells.append(f'<td class="{"pass" if entry["ok"] else "fail"}">{"pass" if entry["ok"] else "fail"}<br><small>{note}</small></td>')
        rows.append(f"<tr><td>{language}</td>{''.join(cells)}</tr>")
    status = "ok" if failed == 0 else "attention"
    summary = f"{failed} failed checks across {len(HYPERGLOT)} languages"
    table = f"<table><tr><th>Language</th>{head}</tr>{''.join(rows)}</table>"
    return card("Hyperglot, orthography and shaping", status, summary, table)


# Core Text against HarfBuzz


def test_strings() -> dict[str, list[str]]:
    samples = json.loads((build.ROOT / "data" / "samples.json").read_text(encoding="utf-8"))
    import check

    grid = [form.format(letter, mark) for mark in check.MARKS for form in check.FORMS for letter in check.LETTERS]
    # HarfBuzz here shapes without bidi, so mixed-direction lines are left to the rendering.
    arabic_only = [t for t in samples["arabic"] + samples["playground"] if not re.search(r"[0-9A-Za-z٠-٩۰-۹]", t)]
    return {
        "samples": arabic_only,
        "Allah": [t for t, _ in samples["allah"]],
        "lam-alef": [t for t, _ in samples["lam_alef"]] + samples["alef_marks"],
        "letters with vowels": grid,
    }


def harfbuzz_glyphs(font: hb.Font, text: str) -> list:
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(font, buffer, {})
    x, glyphs = 0, []
    for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions):
        name = font.glyph_to_string(info.codepoint)
        if not (name in INVISIBLE and pos.x_advance == 0):
            glyphs.append((name, x + pos.x_offset, pos.y_offset))
        x += pos.x_advance
    return sorted(glyphs, key=lambda g: (round(g[1] / 4), g[0], g[2]))


def coretext_section(font_path: Path) -> str:
    binary = QA / "coretext"
    compiled = run(["swiftc", "-O", TOOLS / "coretext.swift", "-o", binary])
    if compiled.returncode:
        return card("Core Text (Apple) against HarfBuzz", "attention", "could not compile the Core Text tool", f"<pre>{html.escape(compiled.stderr)}</pre>")
    groups = test_strings()
    samples = json.loads((build.ROOT / "data" / "samples.json").read_text(encoding="utf-8"))
    (QA / "coretext-in.json").write_text(json.dumps([t for g in groups.values() for t in g], ensure_ascii=False), encoding="utf-8")
    (QA / "coretext-lines.json").write_text(json.dumps(samples["playground"], ensure_ascii=False), encoding="utf-8")
    for stale in (QA / "coretext-out.json", QA / "coretext-render.png"):
        stale.unlink(missing_ok=True)
    shaped_run = run([binary, font_path, QA / "coretext-in.json", QA / "coretext-out.json", QA / "coretext-render.png", QA / "coretext-lines.json"])
    if shaped_run.returncode or not (QA / "coretext-out.json").exists():
        return card("Core Text (Apple) against HarfBuzz", "attention", "the Core Text tool failed", f"<pre>{html.escape(shaped_run.stderr[-3000:])}</pre>")
    shaped = {e["text"]: e for e in json.loads((QA / "coretext-out.json").read_text(encoding="utf-8"))}
    font = hb.Font(hb.Face(hb.Blob.from_file_path(str(font_path))))

    rows, total_diff, total_accepted, examples = [], 0, 0, []
    for group, texts in groups.items():
        differ = accepted = 0
        for text in texts:
            a = harfbuzz_glyphs(font, text)
            b = sorted(
                ((g["name"], g["x"], g["y"]) for g in shaped[text]["glyphs"] if not (g["name"] in INVISIBLE and g["advance"] == 0)),
                key=lambda g: (round(g[1] / 4), g[0], g[2]),
            )
            same = [g[0] for g in a] == [g[0] for g in b] and all(
                abs(p[1] - q[1]) <= 2 and abs(p[2] - q[2]) <= 2 for p, q in zip(a, b)
            )
            if same:
                continue
            if accepted_shaping(text):
                accepted += 1
                continue
            differ += 1
            if len(examples) < 12:
                examples.append((text, a, b))
        total_diff += differ
        total_accepted += accepted
        note = f", {accepted} accepted" if accepted else ""
        rows.append(f'<tr class="{"pass" if not differ else "warn"}"><td>{group}</td><td>{len(texts) - differ - accepted} of {len(texts)}{note}</td></tr>')
    detail = "".join(
        f"<tr><td dir=\"rtl\" class=\"sample\">{html.escape(t)}</td><td><small>{html.escape(fmt(a))}</small></td><td><small>{html.escape(fmt(b))}</small></td></tr>"
        for t, a, b in examples
    )
    image = base64.b64encode((QA / "coretext-render.png").read_bytes()).decode()
    body = (
        "<table><tr><th>Strings</th><th>Same glyphs and positions</th></tr>" + "".join(rows) + "</table>"
        + (f"<h4>Differences</h4><table><tr><th>Text</th><th>HarfBuzz</th><th>Core Text</th></tr>{detail}</table>" if detail else "")
        + f'<h4>Rendered by Core Text</h4><img alt="Core Text rendering" src="data:image/png;base64,{image}">'
    )
    reasons = "".join(f"<li>{html.escape(r['reason'])}</li>" for r in ACCEPTED["coretext"])
    body += f"<h4>Accepted differences</h4><ul>{reasons}</ul>"
    status = "ok" if total_diff == 0 else "attention"
    summary = f"{total_diff} strings shape differently; {total_accepted} accepted differences"
    return card("Core Text (Apple) against HarfBuzz", status, summary, body)


def fmt(glyphs: list) -> str:
    return " ".join(f"{n}@{round(x)},{round(y)}" for n, x, y in glyphs[:8])


# check.py


def check_section(directory: Path) -> str:
    result = subprocess.run([sys.executable, build.ROOT / "check.py", "--dir", directory], capture_output=True, text=True)
    lines = result.stdout.strip().splitlines()
    status = "ok" if result.returncode == 0 and any(".ttf:" in l for l in lines) else "attention"
    summary = f"{sum(' ok;' in l for l in lines)} of {sum('.ttf:' in l for l in lines)} weights pass"
    return card("check.py, this repo's own checks", status, summary, f"<pre>{html.escape(result.stdout + result.stderr)}</pre>")


# Report


def card(title: str, status: str, summary: str, body: str) -> str:
    return (
        f'<section class="{status}"><h2>{html.escape(title)} <span>{"ok" if status == "ok" else "needs a look"}</span></h2>'
        f"<p>{html.escape(summary)}</p><details{' open' if status != 'ok' else ''}><summary>Details</summary>{body}</details></section>"
    )


PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>Ramz Mono QA</title><style>
body {{ font: 14px/1.5 -apple-system, system-ui, sans-serif; margin: 0 auto; max-width: 1150px; padding: 20px 24px; color: #1d1d1b; }}
h1 {{ font-size: 22px; margin: 0 0 4px; }} h2 {{ font-size: 16px; margin: 0; }} h2 span {{ font-size: 12px; padding: 2px 8px; border-radius: 10px; margin-left: 8px; }}
section {{ border: 1px solid #e2e2dc; border-left: 5px solid #2e9e5b; border-radius: 8px; padding: 12px 16px; margin: 14px 0; }}
section.attention {{ border-left-color: #d98a00; }} section h2 span {{ background: #e3f4ea; }} section.attention h2 span {{ background: #fdf0d8; }}
table {{ border-collapse: collapse; width: 100%; margin: 8px 0; }} th, td {{ border-bottom: 1px solid #eee; padding: 5px 8px; text-align: left; vertical-align: top; }}
tr.accepted td:first-child {{ color: #5b6b8a; }} tr.fail td:first-child, td.fail {{ color: #b3261e; }} tr.warn td:first-child {{ color: #a66700; }} td.pass, tr.pass td:first-child {{ color: #2e7d4f; }}
pre {{ background: #f6f6f4; padding: 10px; overflow-x: auto; font-size: 12px; }} img {{ max-width: 100%; border: 1px solid #eee; }}
.sample {{ font-family: "Ramz Mono", monospace; font-size: 18px; }} p {{ color: #555; margin: 6px 0; }}
</style></head><body><h1>Ramz Mono QA: {weight}</h1><p>{meta}</p>{sections}</body></html>"""


def report_weight(weight: str, directory: Path) -> dict[str, str]:
    font = (directory / build.output_name(weight)).resolve()
    if not font.exists():
        sys.exit(f"No build at {font}; run build.py first")
    sections = []
    with tempfile.TemporaryDirectory() as tmp:
        print(f"{weight}: check.py ...")
        sections.append(check_section(directory))
        print(f"{weight}: FontBakery on Ramz Mono, Fira Code and Cascadia Code ...")
        sources = baselines(Path(tmp), weight)
        others = {name: fontbakery(path, f"{name.replace(' ', '')}-{weight}") for name, path in sources.items()}
        fira_glyphs = {fixes.short_name(n) for n in TTFont(sources["Fira Code"]).getGlyphOrder()}
        sections.append(fontbakery_section(fontbakery(font, f"RamzMono-{weight}"), others, fira_glyphs))
    print(f"{weight}: Shaperglot, Hyperglot, Core Text ...")
    sections += [shaperglot_section(font), hyperglot_section(font), coretext_section(font)]
    meta = f"{font.name}. Raw tool output is beside this page in {QA.relative_to(build.ROOT)}/."
    page = QA / f"report-{weight}.html"
    page.write_text(PAGE.format(weight=weight, meta=html.escape(meta), sections="".join(sections)), encoding="utf-8")
    return {m.group(2): m.group(1) for m in re.finditer(r'<section class="(\w+)"><h2>(.*?) <span>', "".join(sections))}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--weight", choices=[*build.WEIGHTS, "all"], default="Regular")
    parser.add_argument("--dir", type=Path, default=build.DIST)
    args = parser.parse_args()
    QA.mkdir(parents=True, exist_ok=True)
    weights = list(build.WEIGHTS) if args.weight == "all" else [args.weight]
    results = {weight: report_weight(weight, args.dir) for weight in weights}

    tools = list(next(iter(results.values())))
    head = "".join(f"<th>{html.escape(t.split(',')[0])}</th>" for t in tools)
    rows = "".join(
        f'<tr><td><a href="report-{w}.html">{w}</a></td>'
        + "".join(f'<td class="{"pass" if r[t] == "ok" else "fail"}">{"ok" if r[t] == "ok" else "needs a look"}</td>' for t in tools)
        + "</tr>"
        for w, r in results.items()
    )
    green = all(v == "ok" for r in results.values() for v in r.values())
    index = f"<table><tr><th>Weight</th>{head}</tr>{rows}</table>"
    verdict = "All green." if green else "Something needs a look."
    (QA / "report.html").write_text(PAGE.format(weight="summary", meta=verdict, sections=index), encoding="utf-8")
    print(f"{verdict} Wrote {QA / 'report.html'}")
    sys.exit(0 if green else 1)


if __name__ == "__main__":
    main()
