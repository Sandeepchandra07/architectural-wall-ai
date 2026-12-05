"""
Door detection from the door swing symbols.

A door is drawn as a quarter-circle arc plus a straight leaf line (in any
colour; the wall builder later keeps only swings that open in a wall):
  - the arc centre is the hinge (one jamb of the opening)
  - the arc radius is the leaf width, i.e. the opening width
  - one end of the arc touches the other jamb (door closed); the other end
    is where the leaf line ends (door open)
So the door opening is the line from the hinge to the "closed" end.
"""
import math
from collections import defaultdict


MIN_DOOR_MM = 450
MAX_DOOR_MM = 1700


def _bezier_mid(p):
    return tuple((p[0][i] + 3 * p[1][i] + 3 * p[2][i] + p[3][i]) / 8 for i in range(2))


def _circle(a, b, c):
    """Circle through three points -> (cx, cy, r) or None."""
    ax, ay = a
    bx, by = b
    cx, cy = c
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-6:
        return None
    ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / d
    uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / d
    return ux, uy, math.hypot(ax - ux, ay - uy)


def _chains(curves, tol):
    """Join bezier pieces of the same path that follow on from each other."""
    by_path = defaultdict(list)
    for c in curves:
        by_path[c.path].append(c.points)

    chains = []
    for parts in by_path.values():
        current = [parts[0]]
        for p in parts[1:]:
            last = current[-1][3]
            if math.hypot(p[0][0] - last[0], p[0][1] - last[1]) < tol:
                current.append(p)
            else:
                chains.append(current)
                current = [p]
        chains.append(current)
    return chains


def _chains_with_color(curves, tol):
    by_color = defaultdict(list)
    for c in curves:
        by_color[c.color].append(c)
    for color, group in by_color.items():
        for chain in _chains(group, tol):
            yield chain, color


def _axis_dir(dx, dy):
    """Return a unit axis direction if (dx, dy) is close to horizontal/vertical."""
    ang = math.degrees(math.atan2(dy, dx)) % 90
    if min(ang, 90 - ang) > 10:
        return None
    if abs(dx) > abs(dy):
        return (1 if dx > 0 else -1, 0)
    return (0, 1 if dy > 0 else -1)


def find_doors(plan, scale):
    """Return a list of dicts describing each door swing found.
    Any colour is accepted; the leaf line must be drawn in the arc's colour."""
    found = []
    for chain, color in _chains_with_color(plan.curves, 15 / scale):
        start = chain[0][0]
        end = chain[-1][3]
        mid = _bezier_mid(chain[len(chain) // 2]) if len(chain) % 2 else chain[len(chain) // 2][0]
        circ = _circle(start, mid, end)
        if circ is None:
            continue
        cx, cy, r = circ
        if not (MIN_DOOR_MM <= r * scale <= MAX_DOOR_MM):
            continue

        d1 = _axis_dir(start[0] - cx, start[1] - cy)
        d2 = _axis_dir(end[0] - cx, end[1] - cy)
        if d1 is None or d2 is None or d1[0] * d2[0] + d1[1] * d2[1] != 0:
            continue  # not a quarter circle between two axis directions

        # the leaf line runs from the hinge to the "open" end of the arc
        open_dir = None
        for s in plan.segments:
            if s.color != color:
                continue
            for (px, py), (qx, qy) in (((s.x0, s.y0), (s.x1, s.y1)), ((s.x1, s.y1), (s.x0, s.y0))):
                if math.hypot(px - cx, py - cy) > 0.15 * r:
                    continue
                if abs(math.hypot(qx - px, qy - py) - r) > 0.2 * r:
                    continue
                open_dir = _axis_dir(qx - px, qy - py)
                break
            if open_dir:
                break

        if open_dir == d1:
            closed = d2
        elif open_dir == d2:
            closed = d1
        else:
            closed = None  # decided later from the walls

        found.append({"hinge": (cx, cy), "r": r, "dirs": (d1, d2), "closed": closed})

    return found


def door_opening(door, closed):
    """Turn a hinge + closed direction into an opening on a wall line."""
    cx, cy = door["hinge"]
    r = door["r"]
    if closed[1] == 0:  # opening runs horizontally
        a, b = sorted((cx, cx + closed[0] * r))
        return "H", cy, a, b
    a, b = sorted((cy, cy + closed[1] * r))
    return "V", cx, a, b
