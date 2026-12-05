"""
Door/window labelling (Task 3).

Each opening gets a running ID (D1, D2 ... / W1, W2 ...). The tag written on
the drawing next to it (D3, W1, V1, KW ...) is attached as "schedule tag"
so the result can be checked against the door & window schedule.
"""
import math
import re

DOOR_TAG = re.compile(r"^(D\d+'?|MD|SD\d*|TD|CG)$")
WINDOW_TAG = re.compile(r"^(W\d+|V\d+|KW\d*|SW\d*|RJ\d*)$")  # RJ = jaali opening


def _tag_spans(plan):
    """Collect tag texts. Some tags are split into two spans ('V' + '1')."""
    spans = plan.spans
    used = set()
    tags = []
    for i, s in enumerate(spans):
        if i in used:
            continue
        text = s.text
        if re.fullmatch(r"[A-Z]{1,2}", text):
            # look for a digit written right next to it
            for j, t in enumerate(spans):
                if j == i or j in used or not re.fullmatch(r"\d", t.text):
                    continue
                gap = max(t.bbox.x0 - s.bbox.x1, s.bbox.x0 - t.bbox.x1,
                          t.bbox.y0 - s.bbox.y1, s.bbox.y0 - t.bbox.y1)
                if gap < 0.3 * s.size:
                    text = text + t.text
                    used.add(j)
                    break
        if DOOR_TAG.match(text) or WINDOW_TAG.match(text):
            tags.append((text, s.center))
    return tags


def _opening_center(op):
    mid = (op.start + op.end) / 2
    return (mid, op.center) if op.orient == "H" else (op.center, mid)


def label_openings(plan, openings, scale, max_dist_mm=2000):
    tags = _tag_spans(plan)
    max_dist = max_dist_mm / scale

    # an opening filled with parallel lines is usually a window, but a
    # sliding door looks the same; the tag on the drawing tells them apart
    for op in openings:
        if op.kind != "Window":
            continue
        ox, oy = _opening_center(op)
        near = [(math.hypot(tx - ox, ty - oy), text) for text, (tx, ty) in tags]
        near = [n for n in near if n[0] <= 1000 / scale]  # tag written at the opening
        if near and DOOR_TAG.match(min(near)[1]):
            op.kind = "Door"

    for op in openings:
        pattern = DOOR_TAG if op.kind == "Door" else WINDOW_TAG
        ox, oy = _opening_center(op)
        best = None
        for text, (tx, ty) in tags:
            if not pattern.match(text):
                continue
            d = math.hypot(tx - ox, ty - oy)
            if d <= max_dist and (best is None or d < best[0]):
                best = (d, text)
        op.tag = best[1] if best else ""

    # a door symbol that is not in any wall and has no tag near it is most
    # likely a curved piece of furniture
    openings = [op for op in openings if op.wall is not None or op.tag]

    # running IDs, ordered top-left to bottom-right on the printed sheet
    def reading_order(op):
        x, y = _opening_center(op)
        p = plan.rot_matrix
        px = x * p.a + y * p.c + p.e
        py = x * p.b + y * p.d + p.f
        return (round(py * scale / 1000), px)

    doors = sorted([o for o in openings if o.kind == "Door"], key=reading_order)
    windows = sorted([o for o in openings if o.kind == "Window"], key=reading_order)
    for i, o in enumerate(doors, 1):
        o.id = f"D{i}"
    for i, o in enumerate(windows, 1):
        o.id = f"W{i}"
    return doors + windows
