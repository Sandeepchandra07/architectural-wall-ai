"""
Wall detection (Task 1) and opening detection (Tasks 3 and 4).

Walls are drawn as two parallel lines. The steps are:

1. find the wall layer: the line colour whose lines pair up best into
   parallel faces at a wall-like spacing (no colour is assumed)
2. pair every horizontal/vertical wall line with the nearest parallel
   wall line 60-320 mm away -> a short wall piece with a known thickness
3. snap the thickness to a standard size (125, 150, 230, 250 ...)
4. walk along each wall centre line and join pieces whose gap is
   - a junction with a crossing wall, or
   - a door or window opening
   A structural column (filled block at a grid crossing) ends the wall.
5. the gaps that were bridged because of a door/window become the
   openings, so the opening width is simply the gap length.

All tolerances are in millimetres and converted with the drawing scale,
so the result does not depend on the paper size the plan was plotted at.
"""
import bisect
from collections import defaultdict
from dataclasses import dataclass, field

from .doors import door_opening, find_doors

STANDARD_THICKNESS = [75, 100, 115, 125, 150, 200, 230, 250, 300]

MIN_THICKNESS_MM = 60
MAX_THICKNESS_MM = 320
MAX_OPENING_MM = 3500
MIN_PIECE_MM = 50


@dataclass
class Piece:
    orient: str     # 'H' or 'V' in unrotated page coords
    center: float   # y for H, x for V
    start: float
    end: float
    thickness: float  # in points


@dataclass
class Opening:
    kind: str       # 'Door' or 'Window'
    orient: str
    center: float
    start: float
    end: float
    thickness: float
    wall: "Wall" = None
    id: str = ""
    tag: str = ""
    double: bool = False


@dataclass
class Wall:
    orient: str
    center: float
    start: float
    end: float
    thickness_mm: int
    thickness_pt: float
    openings: list = field(default_factory=list)
    id: str = ""

    def rect(self):
        """x0, y0, x1, y1 of the wall band in page coordinates."""
        h = self.thickness_pt / 2
        if self.orient == "H":
            return self.start, self.center - h, self.end, self.center + h
        return self.center - h, self.start, self.center + h, self.end


def snap_thickness(mm):
    best = min(STANDARD_THICKNESS, key=lambda t: abs(t - mm))
    if abs(best - mm) <= 20:
        return best
    return int(round(mm / 5.0) * 5)


# ---------------------------------------------------------------------------
# step 1: pair parallel lines

def _color_key(c):
    return tuple(round(v, 2) for v in c)


def _axis_lines(plan, orient, color=None):
    lines = []
    for s in plan.segments:
        if color is not None and _color_key(s.color) != color:
            continue
        if orient == "H" and s.is_horizontal:
            lines.append(((s.y0 + s.y1) / 2, min(s.x0, s.x1), max(s.x0, s.x1)))
        elif orient == "V" and s.is_vertical:
            lines.append(((s.x0 + s.x1) / 2, min(s.y0, s.y1), max(s.y0, s.y1)))
    return lines


def find_wall_color(plan, scale):
    """The wall layer is the colour whose lines pair up into the most
    wall-like bands (two parallel lines a standard wall thickness apart)."""
    by_color = defaultdict(list)
    for s in plan.segments:
        if s.is_horizontal or s.is_vertical:
            by_color[_color_key(s.color)].append(s)

    best, best_score = None, 0.0
    for color, segs in by_color.items():
        drawn = sum(s.length for s in segs)
        if drawn * scale < 10000:  # less than 10 m of lines
            continue
        paired = 0.0
        for orient in ("H", "V"):
            for p in _pair_lines(_axis_lines(plan, orient, color), orient, scale):
                paired += p.end - p.start
        # nearly every wall line has a partner face, so weigh the paired
        # length by the share of the layer that pairs up
        share = min(1.0, 2 * paired / drawn)
        if paired * share > best_score:
            best, best_score = color, paired * share
    return best


def _subtract(intervals, a, b):
    out = []
    for lo, hi in intervals:
        if b <= lo or a >= hi:
            out.append((lo, hi))
            continue
        if lo < a:
            out.append((lo, a))
        if b < hi:
            out.append((b, hi))
    return out


def _pair_lines(lines, orient, scale):
    """Pair each line with the nearest parallel line a wall thickness away.
    lines = [(position, from, to)]; returns wall pieces."""
    tmin = MIN_THICKNESS_MM / scale
    tmax = MAX_THICKNESS_MM / scale
    eps = 10 / scale  # lines closer than 10 mm count as the same line
    lines = sorted(lines)
    positions = [ln[0] for ln in lines]
    pieces = []

    for i, (pos, lo, hi) in enumerate(lines):
        # only lines further on are partners, so every pair is looked at once
        j0 = bisect.bisect_left(positions, pos + tmin)
        j1 = bisect.bisect_right(positions, pos + tmax)
        for opos, olo, ohi in lines[j0:j1]:
            a, b = max(lo, olo), min(hi, ohi)
            if b <= a:
                continue
            # no other line may run between the two faces (checked the same
            # way from both sides, so the drawing direction does not matter)
            if any(pos + eps < p < opos - eps and l < b and h > a
                   for p, l, h in lines[i + 1:j1]):
                continue
            pieces.append(Piece(orient, (pos + opos) / 2, a, b, opos - pos))

    min_len = MIN_PIECE_MM / scale
    pieces = [p for p in pieces if p.end - p.start >= min_len]
    # only keep standard wall sizes
    return [p for p in pieces if snap_thickness(p.thickness * scale) in STANDARD_THICKNESS]


def find_pieces(plan, scale, wall_color):
    pieces = []
    for orient in ("H", "V"):
        pieces += _pair_lines(_axis_lines(plan, orient, wall_color), orient, scale)
    return _drop_shadow_pieces(pieces, scale)


def _drop_shadow_pieces(pieces, scale):
    """A face line can only belong to one wall. When two bands sit against
    each other sharing a face line (e.g. a sunshade, sill or step line drawn
    next to an outer wall) only one of them is the wall:
      - a clearly thicker band wins, otherwise
      - the band whose centre line carries more wall overall wins (it is
        the continuing wall, the other one is a local detail)."""
    tol = 30 / scale

    def line_length(p):
        t = snap_thickness(p.thickness * scale)
        return sum(q.end - q.start for q in pieces
                   if q.orient == p.orient and abs(q.center - p.center) < tol
                   and snap_thickness(q.thickness * scale) == t)

    support = {id(p): line_length(p) for p in pieces}

    def beats(q, p):
        if q.thickness > p.thickness * 1.2:
            return True
        if p.thickness > q.thickness * 1.2:
            return False
        return (support[id(q)], q.thickness) > (support[id(p)], p.thickness)

    keep = []
    for p in pieces:
        shadow = False
        for q in pieces:
            if q is p or q.orient != p.orient:
                continue
            touching = abs(abs(q.center - p.center) - (q.thickness + p.thickness) / 2) < 15 / scale
            overlap = min(p.end, q.end) - max(p.start, q.start)
            if touching and overlap > 0.3 * (p.end - p.start) and beats(q, p):
                shadow = True
                break
        if not shadow:
            keep.append(p)
    return keep


# ---------------------------------------------------------------------------
# helpers to look at what is inside a gap

def _columns(plan, scale, grid):
    """Structural columns: solid filled blocks 150-1000 mm in size sitting
    on a grid crossing. Any fill colour except white."""
    crossings = [(v.pos, h.pos) for v in grid if v.orientation == "V"
                 for h in grid if h.orientation == "H"]
    reach = 600 / scale
    cols = []
    for f in plan.fills:
        if min(f.color) > 0.9:  # white masks
            continue
        w, h = f.rect.width * scale, f.rect.height * scale
        if not (150 <= w <= 1000 and 150 <= h <= 1000) or max(w, h) > 3.5 * min(w, h):
            continue
        cx, cy = (f.rect.x0 + f.rect.x1) / 2, (f.rect.y0 + f.rect.y1) / 2
        if any(abs(cx - gx) < reach and abs(cy - gy) < reach for gx, gy in crossings):
            cols.append(f.rect)
    return cols


def _box(orient, center, a, b, half):
    if orient == "H":
        return a, center - half, b, center + half
    return center - half, a, center + half, b


def _inside(px, py, box):
    return box[0] <= px <= box[2] and box[1] <= py <= box[3]


def _boxes_overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class GapInspector:
    def __init__(self, plan, scale, pieces, grid, wall_color):
        self.scale = scale
        self.columns = _columns(plan, scale, grid)
        self.pieces = pieces
        self.doors = []  # door openings, filled in by build_walls

        # possible window glazing lines: anything that is not a wall line or
        # a grid line, stored as (orientation, position, from, to)
        skip = {wall_color, getattr(plan, "grid_color", None)}
        self.window_lines = []
        for s in plan.segments:
            if _color_key(s.color) in skip:
                continue
            if s.is_horizontal:
                self.window_lines.append(("H", (s.y0 + s.y1) / 2, min(s.x0, s.x1), max(s.x0, s.x1)))
            elif s.is_vertical:
                self.window_lines.append(("V", (s.x0 + s.x1) / 2, min(s.y0, s.y1), max(s.y0, s.y1)))

    def column_between(self, orient, center, a, b):
        box = _box(orient, center, a, b, 20 / self.scale)
        return any(_boxes_overlap(box, (r.x0, r.y0, r.x1, r.y1)) for r in self.columns)

    def junction(self, orient, center, a, b, half):
        """True if the gap is filled by a crossing wall."""
        for p in self.pieces:
            if p.orient == orient:
                continue
            tol = 25 / self.scale
            lo, hi = p.center - p.thickness / 2, p.center + p.thickness / 2
            covers_gap = lo <= a + tol and hi >= b - tol
            reaches_line = p.start - half - tol <= center <= p.end + half + tol
            if covers_gap and reaches_line:
                return True
        return False

    def is_window(self, orient, center, a, b, half):
        # glazing: at least two lines at different offsets, running along the
        # wall inside its band and spanning most of the gap
        offsets = set()
        for o, pos, lo, hi in self.window_lines:
            if o != orient or abs(pos - center) > half * 1.3:
                continue
            if min(hi, b) - max(lo, a) > 0.5 * (b - a):
                offsets.add(round((pos - center) * self.scale / 10))
        return len(offsets) >= 2

    def doors_in(self, orient, center, a, b, half):
        """Door openings lying in the gap [a, b] of a wall line."""
        tol = half + 200 / self.scale
        out = []
        for d in self.doors:
            if d.orient != orient or abs(d.center - center) > tol:
                continue
            if min(d.end, b) - max(d.start, a) > 0.5 * (d.end - d.start):
                out.append(d)
        return out


# ---------------------------------------------------------------------------
# step 3: build walls along each centre line

def _group_pieces(pieces, scale):
    """Group pieces that share orientation, thickness and centre line."""
    groups = defaultdict(list)
    tol = 30 / scale
    keys = []
    for p in sorted(pieces, key=lambda p: (p.orient, p.center)):
        t_mm = snap_thickness(p.thickness * scale)
        for k in keys:
            if k[0] == p.orient and k[1] == t_mm and abs(k[2] - p.center) < tol:
                groups[k].append(p)
                break
        else:
            k = (p.orient, t_mm, p.center)
            keys.append(k)
            groups[k].append(p)
    return groups


def _near_a_wall(orient, center, a, b, pieces, scale):
    """The opening of a real door lies on a wall line, next to a wall piece."""
    for p in pieces:
        if p.orient != orient:
            continue
        if abs(p.center - center) > p.thickness / 2 + 150 / scale:
            continue
        if max(a - p.end, p.start - b) <= 600 / scale:
            return True
    return False


def _door_openings(plan, scale, pieces):
    """Doors from the swing symbols, placed on the wall line they open in."""
    doors = []
    for d in find_doors(plan, scale):
        closed = d["closed"]
        if closed is None:
            # no leaf line found: the opening runs along the nearer wall
            def wall_dist(direction):
                orient, center, a, b = door_opening(d, direction)
                dists = [abs(p.center - center) for p in pieces
                         if p.orient == orient and p.start - d["r"] <= b and p.end + d["r"] >= a]
                return min(dists) if dists else 1e9
            closed = min(d["dirs"], key=wall_dist)
        orient, center, a, b = door_opening(d, closed)
        if not _near_a_wall(orient, center, a, b, pieces, scale):
            continue  # a curve in the furniture, not a door
        doors.append(Opening("Door", orient, center, a, b, 0))

    # two leaves meeting in the middle form one double door
    doors.sort(key=lambda o: (o.orient, o.start))
    merged = []
    for o in doors:
        w = o.end - o.start
        partner = None
        for m in merged:
            if m.orient != o.orient or abs(m.center - o.center) > 0.3 * w:
                continue
            if -0.1 * w < o.start - m.end < 0.3 * w:
                partner = m
                break
        if partner is not None and not partner.double:
            partner.end = o.end
            partner.double = True
        else:
            merged.append(o)
    return merged


def build_walls(plan, scale, grid):
    wall_color = find_wall_color(plan, scale)
    if wall_color is None:
        raise RuntimeError("No wall lines found (no parallel line pairs at wall spacing)")
    plan.wall_color = wall_color

    pieces = find_pieces(plan, scale, wall_color)
    inspector = GapInspector(plan, scale, pieces, grid, wall_color)

    # drop tiny pieces that are really parts of a column outline
    def in_column(p):
        mid = (p.start + p.end) / 2
        x, y = (mid, p.center) if p.orient == "H" else (p.center, mid)
        t = 30 / scale
        return any(r.x0 - t <= x <= r.x1 + t and r.y0 - t <= y <= r.y1 + t for r in inspector.columns)

    pieces = [p for p in pieces if not in_column(p)]
    inspector.pieces = pieces
    doors = _door_openings(plan, scale, pieces)
    inspector.doors = doors

    join_tol = 15 / scale
    max_open = MAX_OPENING_MM / scale

    walls = []
    windows = []

    for (orient, t_mm, _), group in _group_pieces(pieces, scale).items():
        group.sort(key=lambda p: p.start)
        center = sum(p.center * (p.end - p.start) for p in group) / sum(p.end - p.start for p in group)
        t_pt = sum(p.thickness for p in group) / len(group)
        half = t_pt / 2

        current = None
        for p in group:
            if current is None:
                current = Wall(orient, center, p.start, p.end, t_mm, t_pt)
                continue

            gap_a, gap_b = current.end, p.start
            if gap_b <= current.end + join_tol:
                current.end = max(current.end, p.end)
                continue

            joined = False
            if not inspector.column_between(orient, center, gap_a, gap_b) and gap_b - gap_a <= max_open:
                in_gap = inspector.doors_in(orient, center, gap_a, gap_b, half)
                if in_gap:
                    for d in in_gap:
                        if d.wall is None:
                            d.wall = current
                            current.openings.append(d)
                    joined = True
                elif inspector.is_window(orient, center, gap_a, gap_b, half):
                    op = Opening("Window", orient, center, gap_a, gap_b, t_pt, wall=current)
                    current.openings.append(op)
                    windows.append(op)
                    joined = True
                elif inspector.junction(orient, center, gap_a, gap_b, half):
                    joined = True

            if joined:
                current.end = max(current.end, p.end)
            else:
                walls.append(current)
                current = Wall(orient, center, p.start, p.end, t_mm, t_pt)

        if current is not None:
            walls.append(current)

    _windows_at_wall_ends(walls, windows, inspector, max_open)
    _attach_loose_doors(walls, doors, inspector)

    # very short pieces are piers / jamb stubs, not walls
    min_wall = 300 / scale
    walls = [w for w in walls if w.openings or
             ((w.end - w.start) >= min_wall and (w.end - w.start) >= 2 * w.thickness_pt)]

    for d in doors:
        if d.wall is not None:
            d.thickness = d.wall.thickness_pt
            d.center = d.wall.center

    windows = _drop_duplicate_windows(windows)
    openings = doors + windows
    return walls, openings, inspector.columns


def _windows_at_wall_ends(walls, windows, inspector, max_open):
    """A window can fill the space between a wall end and a column."""
    for w in walls:
        half = w.thickness_pt / 2
        for side in ("start", "end"):
            edge = getattr(w, side)
            best = None
            for r in inspector.columns:
                lo, hi = (r.y0, r.y1) if w.orient == "H" else (r.x0, r.x1)
                if not (lo - half <= w.center <= hi + half):
                    continue
                a, b = (r.x0, r.x1) if w.orient == "H" else (r.y0, r.y1)
                d = (a - edge) if side == "end" else (edge - b)
                face = a if side == "end" else b
                if 0 < d <= max_open and (best is None or d < best[0]):
                    best = (d, face)
            if best is None:
                continue
            d, face = best
            a, b = (edge, face) if side == "end" else (face, edge)
            if d * inspector.scale < 300:
                continue
            if inspector.doors_in(w.orient, w.center, a, b, half):
                continue  # a door next to the column, handled later
            if inspector.is_window(w.orient, w.center, a, b, half):
                op = Opening("Window", w.orient, w.center, a, b, w.thickness_pt, wall=w)
                w.openings.append(op)
                windows.append(op)
                setattr(w, side, face)


def _attach_loose_doors(walls, doors, inspector):
    """Doors next to a corner or a column are not inside a gap between two
    wall pieces. Give them to the closest wall on the same line and extend
    that wall over the opening."""
    scale = inspector.scale
    for d in doors:
        if d.wall is not None:
            continue
        best = None
        for w in walls:
            if w.orient != d.orient:
                continue
            across = abs(w.center - d.center)
            if across > w.thickness_pt / 2 + 250 / scale:
                continue
            # distance along the line between wall and door
            along = max(d.start - w.end, w.start - d.end, 0)
            if along > 400 / scale:
                continue
            # a column in the gap between wall and door separates them
            # (a column at the door's far jamb does not)
            if along > 0:
                gap = (w.end, d.start) if d.start >= w.end else (d.end, w.start)
                if inspector.column_between(w.orient, w.center, *gap):
                    continue
            score = along + across
            if best is None or score < best[0]:
                best = (score, w)
        if best:
            w = best[1]
            d.wall = w
            w.openings.append(d)
            w.start = min(w.start, d.start)
            w.end = max(w.end, d.end)


def _drop_duplicate_windows(windows):
    """The same window can be found twice (gap search and wall-end search)."""
    windows = sorted(windows, key=lambda o: o.end - o.start, reverse=True)
    keep = []
    for o in windows:
        dup = False
        for k in keep:
            if k.orient == o.orient and abs(k.center - o.center) < k.thickness:
                if min(k.end, o.end) - max(k.start, o.start) > 0.5 * (o.end - o.start):
                    dup = True
                    break
        if dup:
            if o in o.wall.openings:
                o.wall.openings.remove(o)
        else:
            keep.append(o)
    return keep
