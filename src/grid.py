"""
Grid line detection and drawing scale.

Grid lines are long dashed lines that cross each other and end in a
circled label (A, B, C ... or 1, 2, 3 ...). Nothing here depends on the
grid colour or on the paper size: the grid layer is found as the colour
whose dashed lines carry the labels, and all distances are measured
relative to the label text size.

The scale (mm per PDF point) is found by comparing the dimension numbers
written between neighbouring grid lines with the measured distance between
those lines.
"""
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

import numpy as np

LABEL_RE = re.compile(r"^([A-Z]|\d{1,2})$")
NUMBER_RE = re.compile(r"^\d{2,5}$")


@dataclass
class GridLine:
    label: str
    orientation: str   # 'V' = constant x, 'H' = constant y (unrotated page)
    pos: float         # x for V lines, y for H lines
    start: float
    end: float

    @property
    def kind(self):
        return "Numbered" if self.label.isdigit() else "Alphabetical"


def _line_groups(plan, tol=0.3):
    """Group axis-aligned segments of one colour lying on the same line.
    A dashed line becomes one group with many pieces; a solid one, one piece."""
    pieces = defaultdict(list)
    for s in plan.segments:
        color = tuple(round(c, 2) for c in s.color)
        if s.is_vertical:
            pieces[("V", color)].append(((s.x0 + s.x1) / 2, min(s.y0, s.y1), max(s.y0, s.y1)))
        elif s.is_horizontal:
            pieces[("H", color)].append(((s.y0 + s.y1) / 2, min(s.x0, s.x1), max(s.x0, s.x1)))

    result = []
    for (orient, color), items in pieces.items():
        items.sort()
        # cluster pieces whose positions are (almost) the same
        clusters = [[items[0]]]
        for it in items[1:]:
            if it[0] - clusters[-1][-1][0] <= tol:
                clusters[-1].append(it)
            else:
                clusters.append([it])
        for parts in clusters:
            lo, hi = min(p[1] for p in parts), max(p[2] for p in parts)
            # a grid line is drawn (dashed or solid) along most of its length;
            # a row of tiny pieces (e.g. the bottoms of label circles) is not
            if sum(p[2] - p[1] for p in parts) < 0.3 * (hi - lo):
                continue
            result.append({"orient": orient, "color": color,
                           "pos": float(np.median([p[0] for p in parts])), "lo": lo, "hi": hi})
    return result


def _labels_near(group, labels):
    """Label texts sitting at either end of a line, in line with it."""
    near = []
    for sp in labels:
        cx, cy = sp.center
        along, across = (cy, cx) if group["orient"] == "V" else (cx, cy)
        side_tol, end_tol = 1.5 * sp.size, 3.0 * sp.size
        if abs(across - group["pos"]) < side_tol and (
                abs(along - group["lo"]) < end_tol or abs(along - group["hi"]) < end_tol):
            near.append(sp)
    return near


def find_grid_lines(plan):
    groups = _line_groups(plan)
    labels = [sp for sp in plan.spans if LABEL_RE.match(sp.text)]

    matched = []
    for g in groups:
        near = _labels_near(g, labels)
        # a grid line is long compared with its label bubble
        near = [sp for sp in near if g["hi"] - g["lo"] > 10 * sp.size]
        if near:
            matched.append((g, near))
    if not matched:
        return []

    # the grid layer = the colour that carries most labelled dashed lines
    # (this drops section lines such as A-A' drawn in another colour)
    grid_color = Counter(g["color"] for g, _ in matched).most_common(1)[0][0]
    plan.grid_color = grid_color
    matched = [(g, near) for g, near in matched if g["color"] == grid_color]

    # grid bubbles all use one text size; smaller numbers near a line end
    # are dimension values, not labels
    typical = np.median([sp.size for _, near in matched for sp in near])
    matched = [(g, [sp for sp in near if sp.size >= 0.9 * typical]) for g, near in matched]
    matched = [(g, near) for g, near in matched if near]

    # a real grid line is long and crosses the grid lines running the other way
    longest = max(g["hi"] - g["lo"] for g, _ in matched)
    matched = [(g, near) for g, near in matched if g["hi"] - g["lo"] > 0.4 * longest]

    def crossings(g):
        return sum(1 for o, _ in matched if o["orient"] != g["orient"]
                   and g["lo"] <= o["pos"] <= g["hi"] and o["lo"] <= g["pos"] <= o["hi"])

    matched = [(g, near) for g, near in matched if crossings(g) >= 2]

    grid = []
    for orient in ("V", "H"):
        lines = sorted(((g["pos"], g["lo"], g["hi"]) for g, _ in matched if g["orient"] == orient))
        label_pos = defaultdict(list)
        for g, near in matched:
            if g["orient"] != orient:
                continue
            for sp in near:
                cx, cy = sp.center
                label_pos[sp.text].append(cx if orient == "V" else cy)
        if not lines:
            continue

        # the same label is printed at both ends - use the mean position
        names = sorted(label_pos, key=lambda t: np.mean(label_pos[t]))
        if len(names) == len(lines):
            pairs = zip(names, lines)
        else:
            pairs = [(min(names, key=lambda t: abs(np.mean(label_pos[t]) - ln[0])), ln) for ln in lines]

        for name, (pos, lo, hi) in pairs:
            grid.append(GridLine(name, orient, pos, lo, hi))

    return grid


def find_scale(plan, grid):
    """Return millimetres per PDF point."""
    numbers = []
    for sp in plan.spans:
        if NUMBER_RE.match(sp.text):
            numbers.append((float(sp.text), sp.center))

    ratios = []
    for orient in ("V", "H"):
        lines = sorted(g.pos for g in grid if g.orientation == orient)
        if len(lines) < 2:
            continue
        min_gap = 0.01 * (lines[-1] - lines[0])
        for a, b in zip(lines, lines[1:]):
            gap = b - a
            if gap < min_gap:
                continue
            for value, (cx, cy) in numbers:
                c = cx if orient == "V" else cy
                if a < c < b:
                    ratios.append(value / gap)

    if not ratios:
        raise RuntimeError("Could not work out the drawing scale: no dimension "
                           "numbers found between neighbouring grid lines")

    ratios = np.array(ratios)
    # the true scale is the ratio that most dimension strings agree on
    support = [np.sum(np.abs(ratios - r) < 0.005 * r) for r in ratios]
    best = ratios[int(np.argmax(support))]
    inliers = ratios[np.abs(ratios - best) < 0.005 * best]
    return float(np.median(inliers))
