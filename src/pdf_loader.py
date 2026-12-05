"""
Reads a floor plan PDF and pulls out the raw vector data we need:
straight line segments, curves (door swings), filled shapes (columns)
and text spans (grid labels, dimensions, door/window tags).

Everything is kept in the *unrotated* page coordinate system. The page
rotation matrix is stored so that results can be drawn on the rotated
page image later.

No layer colour is assumed here. The other modules work out which colour
is the wall layer, the grid layer, and so on, from the geometry itself.
"""
from dataclasses import dataclass, field

import pymupdf


@dataclass
class Segment:
    x0: float
    y0: float
    x1: float
    y1: float
    color: tuple
    width: float

    # "straight" = within about 0.5 degrees of the axis
    @property
    def is_horizontal(self):
        dx, dy = abs(self.x1 - self.x0), abs(self.y1 - self.y0)
        return dx > 0 and dy <= 0.01 * dx

    @property
    def is_vertical(self):
        dx, dy = abs(self.x1 - self.x0), abs(self.y1 - self.y0)
        return dy > 0 and dx <= 0.01 * dy

    @property
    def length(self):
        return ((self.x1 - self.x0) ** 2 + (self.y1 - self.y0) ** 2) ** 0.5


@dataclass
class Curve:
    points: list  # list of (x, y)
    color: tuple
    path: int = 0   # index of the drawing path the curve belongs to


@dataclass
class Fill:
    rect: pymupdf.Rect
    color: tuple


@dataclass
class Span:
    text: str
    bbox: pymupdf.Rect
    color: int
    size: float
    center: tuple = None  # middle of the written text



def _text_center(span, direction):
    """Middle of a text span, measured from its baseline. The bbox centre is
    not used because the bbox includes the font's ascent/descent, which moves
    the centre when the text is written upside down or sideways."""
    dx, dy = direction
    box = pymupdf.Rect(span["bbox"])
    width = box.width if abs(dx) >= abs(dy) else box.height
    up = (dy, -dx)  # page y points down
    ox, oy = span["origin"]
    half_cap = 0.35 * span["size"]
    return (ox + dx * width / 2 + up[0] * half_cap,
            oy + dy * width / 2 + up[1] * half_cap)


@dataclass
class Plan:
    name: str
    path: str
    rotation: int
    rot_matrix: pymupdf.Matrix
    page_rect: pymupdf.Rect = None
    segments: list = field(default_factory=list)
    curves: list = field(default_factory=list)
    fills: list = field(default_factory=list)
    spans: list = field(default_factory=list)


def load_plan(path, name=None):
    doc = pymupdf.open(path)
    page = doc[0]

    rotation = page.rotation
    rot_matrix = page.rotation_matrix
    # work in unrotated coordinates, drawings and text then agree
    page.set_rotation(0)

    plan = Plan(name=name or path, path=path, rotation=rotation, rot_matrix=rot_matrix,
                page_rect=pymupdf.Rect(page.rect))

    for path_no, d in enumerate(page.get_drawings()):
        stroke = tuple(d["color"]) if d.get("color") else None
        fill = tuple(d["fill"]) if d.get("fill") else None
        width = d.get("width") or 0

        if fill is not None:
            plan.fills.append(Fill(pymupdf.Rect(d["rect"]), fill))

        if stroke is None or d.get("type") == "f":
            continue

        for item in d["items"]:
            kind = item[0]
            if kind == "l":
                a, b = item[1], item[2]
                plan.segments.append(Segment(a.x, a.y, b.x, b.y, stroke, width))
            elif kind == "re":
                r = item[1]
                corners = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
                for i in range(4):
                    (ax, ay), (bx, by) = corners[i], corners[(i + 1) % 4]
                    plan.segments.append(Segment(ax, ay, bx, by, stroke, width))
            elif kind == "qu":
                q = item[1]
                pts = [q.ul, q.ur, q.lr, q.ll]
                for i in range(4):
                    a, b = pts[i], pts[(i + 1) % 4]
                    plan.segments.append(Segment(a.x, a.y, b.x, b.y, stroke, width))
            elif kind == "c":
                pts = [(p.x, p.y) for p in item[1:5]]
                plan.curves.append(Curve(pts, stroke, path_no))

    # geometry outside the visible page (sheet border, clipped parts) is ignored
    area = page.rect
    plan.segments = [s for s in plan.segments
                     if area.contains(pymupdf.Point((s.x0 + s.x1) / 2, (s.y0 + s.y1) / 2))]

    for block in page.get_text("dict")["blocks"]:
        for line in block.get("lines", []):
            for s in line["spans"]:
                text = s["text"].strip()
                if text:
                    plan.spans.append(Span(text, pymupdf.Rect(s["bbox"]), s["color"], s["size"],
                                           _text_center(s, line["dir"])))

    doc.close()
    return plan
