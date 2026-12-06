"""The Saudi Riyal sign (U+20C1), drawn for each weight in a Fira Code cell.

The sign is two stems and four parallel slanted strokes. They are placed from the reference drawing
(y down, 1124.14 units wide), stretched so the lam's top meets the figure height and its base the
baseline, then drawn at the weight of the font's own stems and bars.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pathops
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont

CODEPOINT = 0x20C1
NAME = "uni20C1"

REF_WIDTH = 1124.14
REF_BASELINE = 1161.65
REF_STEM = 132.25
REF_STROKE = 135.2  # vertical thickness of a slanted stroke
REF_SLOPE = 0.2125  # rise of a slanted stroke per unit to the right
REF_LAM, REF_ALEF = 462.815, 727.315  # stem centres
REF_ALEF_TOP = 66.13
# Centres of the slanted strokes where they meet the left edge: the upper stroke across both stems,
# the one joined to the alef, and the dots below the baseline.
REF_UPPER, REF_MIDDLE, REF_DOTS = 788.56, 1058.95, 1329.29
REF_UPPER_TIP = 62.36  # the upper stroke's left end

# Cubic segments, as offsets from their start point.
STEM_CUT = ((-50.67, 28.45), (-95.67, 66.32), (-132.25, 110.99))
STROKE_END = ((20.06, -44.47), (33.32, -92.75), (38.4, -143.37))
# The lam's lower right corner, as offsets from where its edge meets the base's lower edge.
CORNER = ((-153.91, 32.70), (-123.38, 26.35), (-97.14, 8.30), (-80.08, -16.54),
          (-11.30, -118.51), (-4.16, -129.06), (0.0, -141.78), (0.0, -155.50))

INK = 1060  # as wide as Fira Code's widest currency signs
MIN_GAP = 0.55  # the narrowest gap between strokes, as a share of their thickness
MIN_ARM = 0.6  # the shortest arm right of the alef, as a share of the reference's


@dataclass(frozen=True)
class Metrics:
    cell: int
    figure_height: float
    stem: float
    bar: float


def add(font: TTFont) -> None:
    """Adds the sign as a spacing base glyph, at the weight of the font's own Latin."""
    if CODEPOINT in font.getBestCmap():
        return
    metrics = measure(font)
    new = glyph(metrics)
    font.setGlyphOrder(font.getGlyphOrder() + [NAME])
    font["glyf"][NAME] = new
    new.recalcBounds(font["glyf"])
    font["hmtx"][NAME] = (metrics.cell, new.xMin)
    for table in font["cmap"].tables:
        if table.isUnicode():
            table.cmap[CODEPOINT] = NAME
    if "GDEF" in font and font["GDEF"].table.GlyphClassDef:
        font["GDEF"].table.GlyphClassDef.classDefs[NAME] = 1


def measure(font: TTFont) -> Metrics:
    """The cell, the figure height, and the thickness of H's stem and bar."""
    cmap, glyph_set = font.getBestCmap(), font.getGlyphSet()
    h = glyph_path(glyph_set, cmap[ord("H")])
    x_min, _, x_max, cap = h.bounds
    stem = slice_of(h, (x_min - 1, cap * 0.25, x_max + 1, cap * 0.25 + 1))
    bar = slice_of(h, ((x_min + x_max) / 2, -1, (x_min + x_max) / 2 + 1, cap + 1))
    figure_height = glyph_path(glyph_set, cmap[ord("7")]).bounds[3]
    return Metrics(font["hmtx"][cmap[ord("0")]][0], figure_height, stem[2] - stem[0], bar[3] - bar[1])


def glyph_path(glyph_set, name: str) -> pathops.Path:
    path = pathops.Path()
    recording = DecomposingRecordingPen(glyph_set)
    glyph_set[name].draw(recording)
    recording.replay(path.getPen())
    return path


def slice_of(path: pathops.Path, rect: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """Bounds of the leftmost, then lowest, piece of the outline inside a thin rectangle."""
    x0, y0, x1, y1 = rect
    window = pathops.Path()
    pen = window.getPen()
    pen.moveTo((x0, y0))
    pen.lineTo((x1, y0))
    pen.lineTo((x1, y1))
    pen.lineTo((x0, y1))
    pen.closePath()
    return min(c.bounds for c in pathops.op(path, window, pathops.PathOp.INTERSECTION).contours)


def glyph(metrics: Metrics):
    path = outline(metrics)
    pen = TTGlyphPen(None)
    path.draw(Cu2QuPen(pen, max_err=1.0, reverse_direction=False))
    return pen.glyph()


def outline(m: Metrics) -> pathops.Path:
    sx, sy = INK / REF_WIDTH, m.figure_height / REF_BASELINE
    left = (m.cell - INK) / 2
    right = left + INK
    slope = REF_SLOPE * sy / sx

    def x_of(x: float) -> float:
        return left + sx * x

    def y_of(y: float) -> float:
        return sy * (REF_BASELINE - y)

    # Heavier stems move apart, into the arms; neither the gaps nor the arms may shrink past a limit.
    pitch = (REF_ALEF - REF_LAM) * sx
    centre = x_of((REF_LAM + REF_ALEF) / 2)
    arm = (REF_WIDTH - REF_ALEF - REF_STEM / 2) * sx
    stem = min(m.stem, (right - centre - MIN_ARM * arm) / (1 + MIN_GAP / 2))
    gap = max(pitch - stem, MIN_GAP * stem)
    band_pitch = (REF_MIDDLE - REF_UPPER) * sy
    stroke = min(m.bar * math.hypot(1, slope), band_pitch / (1 + MIN_GAP))
    lam, alef = centre - (stem + gap) / 2, centre + (stem + gap) / 2
    stem_scale, stroke_scale = stem / (REF_STEM * sx), stroke / (REF_STROKE * sy)

    def band(ref_centre: float):
        mid = y_of(ref_centre)

        def bottom(x: float) -> float:
            return mid + slope * (x - left) - stroke / 2

        def top(x: float) -> float:
            return bottom(x) + stroke

        return bottom, top

    def scaled(offsets, k: float):
        return [(dx * sx * k, -dy * sy * k) for dx, dy in offsets]

    cut = scaled(STEM_CUT, stem_scale)
    end = scaled(STROKE_END, stroke_scale)
    tip = end[-1][0]
    corner = scaled(CORNER, (stem_scale + stroke_scale) / 2)

    def plus(p, d):
        return (p[0] + d[0], p[1] + d[1])

    def minus(p, d):
        return (p[0] - d[0], p[1] - d[1])

    def stroke_ends(pen, bottom, top, start: float):
        """From the lower left corner: lower edge, right end, upper edge, left end."""
        p = (right - tip, bottom(right - tip))
        pen.lineTo(p)
        pen.curveTo(plus(p, end[0]), plus(p, end[1]), (right, top(right)))
        q = (start + tip, top(start + tip))
        pen.lineTo(q)
        pen.curveTo(minus(q, end[0]), minus(q, end[1]), (start, bottom(start)))

    def stem_top(pen, x_right: float, y_top: float):
        p = (x_right, y_top)
        pen.lineTo(p)
        pen.curveTo(plus(p, cut[0]), plus(p, cut[1]), plus(p, cut[2]))

    path = pathops.Path()
    pen = path.getPen()

    def base_bottom(x: float) -> float:
        return slope * (x - left)

    def base_top(x: float) -> float:
        return base_bottom(x) + stroke

    # The lam and its base.
    lam_right = lam + stem / 2
    knee = (lam_right, base_bottom(lam_right))
    pen.moveTo(plus(knee, corner[-1]))
    stem_top(pen, lam_right, m.figure_height)
    pen.lineTo((lam - stem / 2, base_top(lam - stem / 2)))
    q = (left + tip, base_top(left + tip))
    pen.lineTo(q)
    pen.curveTo(minus(q, end[0]), minus(q, end[1]), (left, base_bottom(left)))
    pen.lineTo(plus(knee, corner[0]))
    pen.curveTo(plus(knee, corner[1]), plus(knee, corner[2]), plus(knee, corner[3]))
    pen.lineTo(plus(knee, corner[4]))
    pen.curveTo(plus(knee, corner[5]), plus(knee, corner[6]), plus(knee, corner[7]))
    pen.closePath()

    # The alef and the stroke joined to it.
    middle_bottom, middle_top = band(REF_MIDDLE)
    alef_left, alef_right = alef - stem / 2, alef + stem / 2
    pen.moveTo((alef_right, middle_top(alef_right)))
    stem_top(pen, alef_right, y_of(REF_ALEF_TOP))
    pen.lineTo((alef_left, middle_bottom(alef_left)))
    p = (right - tip, middle_bottom(right - tip))
    pen.lineTo(p)
    pen.curveTo(plus(p, end[0]), plus(p, end[1]), (right, middle_top(right)))
    pen.closePath()

    # The upper stroke across both stems, and the dots.
    for ref_centre, start in ((REF_UPPER, x_of(REF_UPPER_TIP)), (REF_DOTS, alef_left)):
        bottom, top = band(ref_centre)
        pen.moveTo((start, bottom(start)))
        stroke_ends(pen, bottom, top, start)
        pen.closePath()

    path.simplify(fix_winding=True, clockwise=True)
    return path
