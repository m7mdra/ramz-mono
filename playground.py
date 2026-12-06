#!/usr/bin/env python3
"""Write dist/playground.html: one offline page that compares the built fonts."""

from __future__ import annotations

import argparse
import base64
import html
import json
from pathlib import Path

import build

DOCS = build.ROOT / "images"

# Embedded builds: CSS alias, label and dist folder.
EMBEDDED = (
    ("ramz", "Ramz Mono", build.DIST),
)
# Installed fonts, shown for comparison when present.
INSTALLED = (
    ("Cascadia Code", "Cascadia Code (installed)"),
    ("Fira Code", "Fira Code (installed, no Arabic)"),
)
SHOTS = (
    ("terminal-ramz-mono.png", "Ramz Mono"),
    ("terminal-cascadia-code.png", "Cascadia Code"),
)

SAMPLE = "\n".join(json.loads((build.ROOT / "data" / "samples.json").read_text(encoding="utf-8"))["playground"])

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Ramz Mono playground</title>
<style>
__FONT_FACES__
:root { color-scheme: light dark; --bg: #f6f6f4; --card: #ffffff; --ink: #1d1d1b; --muted: #6b6b66; --line: #e2e2dc;
  --stripe: rgba(40, 120, 200, 0.08); --cell: rgba(0, 0, 0, 0.06); }
:root.dark { --bg: #161615; --card: #1f1f1d; --ink: #ecece6; --muted: #9a9a93; --line: #34342f;
  --stripe: rgba(90, 160, 240, 0.12); --cell: rgba(255, 255, 255, 0.07); }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 14px/1.5 -apple-system, system-ui, sans-serif; }
header, main { max-width: 1100px; margin: 0 auto; padding: 20px 24px; }
h1 { font-size: 20px; margin: 0 0 4px; }
h2 { font-size: 15px; margin: 28px 0 10px; }
p { margin: 0 0 8px; color: var(--muted); max-width: 72ch; }
.controls { display: grid; grid-template-columns: 1fr auto; gap: 16px; align-items: start; }
textarea { width: 100%; min-height: 150px; padding: 10px; border: 1px solid var(--line); border-radius: 8px;
  background: var(--card); color: var(--ink); font: 14px/1.5 ramz, monospace; resize: vertical;
  unicode-bidi: plaintext; }
.knobs { display: grid; gap: 8px; min-width: 230px; }
.knobs label { display: flex; justify-content: space-between; gap: 10px; align-items: center; color: var(--muted); }
.knobs select, .knobs input[type=range] { width: 120px; }
.card { background: var(--card); border: 1px solid var(--line); border-radius: 10px; margin: 0 0 14px; overflow: hidden; }
.card h3 { margin: 0; padding: 8px 12px; font-size: 12px; font-weight: 600; color: var(--muted);
  border-bottom: 1px solid var(--line); }
.card.missing h3::after { content: " - not installed"; font-weight: 400; }
pre { margin: 0; padding: 12px; white-space: pre; overflow-x: auto; unicode-bidi: plaintext; text-align: left;
  font-synthesis: none; line-height: normal; }
.stripes pre span { display: block; }
.stripes pre span:nth-child(odd) { background: var(--stripe); }
.cells pre { background-image: repeating-linear-gradient(to right, var(--cell) 0 1px, transparent 1px 1ch); }
.shots { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
.shots figure { margin: 0; }
.shots img { width: 100%; border: 1px solid var(--line); border-radius: 8px; background: #fff; }
figcaption { color: var(--muted); font-size: 12px; margin-top: 4px; }
</style>
</head>
<body>
<header>
  <h1>Ramz Mono playground</h1>
  <p>A developer font for Arabic and code, built from Fira Code and Cascadia Code's Arabic. Type below; every panel shows the same text.
  A browser lays text out freely, so the gaps a terminal can leave never show here: the terminal screenshots at the end show those.</p>
</header>
<main>
  <div class="controls">
    <textarea id="text" dir="auto" spellcheck="false"></textarea>
    <div class="knobs">
      <label>Size <input id="size" type="range" min="10" max="32" value="16"><span id="sizeValue">16px</span></label>
      <label>Weight <select id="weight">
        <option value="300">Light 300</option><option value="400">Regular 400</option>
        <option value="450">Retina 450</option><option value="500" selected>Medium 500</option>
        <option value="600">SemiBold 600</option><option value="700">Bold 700</option></select></label>
      <label>Line boxes <input id="stripes" type="checkbox" checked></label>
      <label>Cells <input id="cells" type="checkbox"></label>
      <label>Dark <input id="dark" type="checkbox"></label>
    </div>
  </div>
  <h2>Fonts</h2>
  <div id="panels">__PANELS__</div>
  <h2>In a terminal</h2>
  <p>The same lines in a terminal, which gives every character its own cell.</p>
  <div class="shots">__SHOTS__</div>
</main>
<script>
const sample = __SAMPLE__;
const text = document.getElementById("text");
const panels = [...document.querySelectorAll("#panels pre")];
const root = document.documentElement;

function render() {
  const lines = text.value.split("\\n");
  for (const pre of panels) {
    pre.replaceChildren(...lines.map(line => {
      const span = document.createElement("span");
      span.textContent = line || " ";
      return span;
    }));
  }
}

function style() {
  const size = document.getElementById("size").value;
  document.getElementById("sizeValue").textContent = size + "px";
  for (const pre of panels) {
    pre.style.fontSize = size + "px";
    pre.style.fontWeight = document.getElementById("weight").value;
  }
  document.body.classList.toggle("stripes", document.getElementById("stripes").checked);
  document.body.classList.toggle("cells", document.getElementById("cells").checked);
  root.classList.toggle("dark", document.getElementById("dark").checked);
}

// An installed font that is missing falls back to the browser's monospace.
function markMissing() {
  for (const card of document.querySelectorAll(".card[data-local]")) {
    if (!document.fonts.check(`16px "${card.dataset.local}"`)) card.classList.add("missing");
  }
}

text.value = sample;
text.addEventListener("input", render);
document.querySelectorAll(".knobs input, .knobs select").forEach(el => el.addEventListener("input", style));
document.getElementById("dark").checked = matchMedia("(prefers-color-scheme: dark)").matches;
render();
style();
document.fonts.ready.then(markMissing);
</script>
</body>
</html>
"""


def font_faces() -> str:
    faces = []
    for alias, _, folder in EMBEDDED:
        for weight, value in build.WEIGHTS.items():
            path = folder / build.output_name(weight)
            if not path.exists():
                continue
            data = base64.b64encode(path.read_bytes()).decode()
            faces.append(
                f'@font-face {{ font-family: "{alias}"; font-weight: {value}; '
                f'src: url(data:font/ttf;base64,{data}) format("truetype"); }}'
            )
    return "\n".join(faces)


def panels() -> str:
    cards = []
    for alias, label, folder in EMBEDDED:
        if any((folder / build.output_name(w)).exists() for w in build.WEIGHTS):
            cards.append(f'<div class="card"><h3>{html.escape(label)}</h3><pre style="font-family: {alias}"></pre></div>')
    for family, label in INSTALLED:
        cards.append(
            f'<div class="card" data-local="{html.escape(family)}"><h3>{html.escape(label)}</h3>'
            f'<pre style="font-family: \'{family}\', monospace"></pre></div>'
        )
    return "\n".join(cards)


def shots() -> str:
    figures = []
    for name, caption in SHOTS:
        path = DOCS / name
        if path.exists():
            data = base64.b64encode(path.read_bytes()).decode()
            figures.append(
                f'<figure><img alt="{html.escape(caption)} in a terminal" src="data:image/png;base64,{data}">'
                f"<figcaption>{html.escape(caption)}</figcaption></figure>"
            )
    return "\n".join(figures)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=build.DIST / "playground.html")
    args = parser.parse_args()
    page = (
        PAGE.replace("__FONT_FACES__", font_faces())
        .replace("__PANELS__", panels())
        .replace("__SHOTS__", shots())
        .replace("__SAMPLE__", json.dumps(SAMPLE, ensure_ascii=False))
    )
    args.out.write_text(page, encoding="utf-8")
    print(f"Wrote {args.out} ({args.out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
