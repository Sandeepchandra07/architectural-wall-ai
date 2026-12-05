"""
Draws the results on top of a rendered image of the floor plan.
"""
import cv2
import numpy as np
import pymupdf

IMAGE_SIZE = 2800  # longest side of the output image in pixels

# BGR colours per wall thickness
THICKNESS_COLORS = {
    75: (0, 165, 255),    # orange
    100: (180, 105, 255),  # pink
    115: (128, 0, 128),   # purple
    125: (0, 0, 230),     # red
    150: (230, 80, 0),    # blue
    200: (0, 200, 200),   # yellow-ish
    230: (0, 110, 0),     # dark green
    250: (0, 170, 0),     # green
    300: (90, 60, 20),    # dark blue
}
DOOR_COLOR = (200, 0, 200)
WINDOW_COLOR = (200, 140, 0)


def color_for(t_mm):
    return THICKNESS_COLORS.get(t_mm, (100, 100, 100))


class Canvas:
    def __init__(self, plan, fade=0.35):
        doc = pymupdf.open(plan.path)
        page = doc[0]
        zoom = IMAGE_SIZE / max(page.rect.width, page.rect.height)
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
        img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        doc.close()

        # fade the drawing so the coloured overlay stands out
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        gray = cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR)
        self.img = cv2.addWeighted(gray, fade, np.full_like(gray, 255), 1 - fade, 0)
        self.m = plan.rot_matrix * pymupdf.Matrix(zoom, zoom)

    def pt(self, x, y):
        p = pymupdf.Point(x, y) * self.m
        return int(round(p.x)), int(round(p.y))

    def rect(self, x0, y0, x1, y1):
        a = self.pt(x0, y0)
        b = self.pt(x1, y1)
        return (min(a[0], b[0]), min(a[1], b[1])), (max(a[0], b[0]), max(a[1], b[1]))

    def fill_rect(self, box, color, alpha=0.85):
        (x0, y0), (x1, y1) = self.rect(*box)
        overlay = self.img.copy()
        cv2.rectangle(overlay, (x0, y0), (x1, y1), color, -1)
        self.img = cv2.addWeighted(overlay, alpha, self.img, 1 - alpha, 0)

    def outline(self, box, color, thick=2):
        (x0, y0), (x1, y1) = self.rect(*box)
        cv2.rectangle(self.img, (x0, y0), (x1, y1), color, thick)

    def label(self, text, x, y, color=(0, 0, 0), scale=0.45, bg=(255, 255, 255)):
        cx, cy = self.pt(x, y)
        (w, h), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, scale, 1)
        x0, y0 = cx - w // 2, cy + h // 2
        cv2.rectangle(self.img, (x0 - 2, y0 - h - 2), (x0 + w + 2, y0 + 3), bg, -1)
        cv2.putText(self.img, text, (x0, y0), cv2.FONT_HERSHEY_SIMPLEX, scale, color, 1, cv2.LINE_AA)

    def legend(self, items, title):
        x, y = 20, 30
        cv2.putText(self.img, title, (x, y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 0, 0), 2, cv2.LINE_AA)
        for text, color in items:
            y += 32
            cv2.rectangle(self.img, (x, y - 18), (x + 40, y + 2), color, -1)
            cv2.putText(self.img, text, (x + 50, y), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 0, 0), 1, cv2.LINE_AA)

    def save(self, path):
        cv2.imwrite(path, self.img)


def draw_walls(plan, walls, scale, path):
    cv = Canvas(plan)
    for w in walls:
        cv.fill_rect(w.rect(), color_for(w.thickness_mm))
    for w in walls:
        mid = (w.start + w.end) / 2
        x, y = (mid, w.center) if w.orient == "H" else (w.center, mid)
        length = round((w.end - w.start) * scale / 5) * 5
        cv.label(f"{w.id} {length}", x, y, color=color_for(w.thickness_mm), scale=0.38)

    sizes = sorted({w.thickness_mm for w in walls})
    cv.legend([(f"{t} mm wall", color_for(t)) for t in sizes], "Walls by thickness (ID length_mm)")
    cv.save(path)


def draw_openings(plan, walls, openings, path):
    cv = Canvas(plan)
    for w in walls:
        cv.fill_rect(w.rect(), color_for(w.thickness_mm), alpha=0.35)

    for op in openings:
        h = op.thickness * 1.2
        if op.orient == "H":
            box = (op.start, op.center - h, op.end, op.center + h)
        else:
            box = (op.center - h, op.start, op.center + h, op.end)
        color = DOOR_COLOR if op.kind == "Door" else WINDOW_COLOR
        cv.outline(box, color, 3)
        mid = (op.start + op.end) / 2
        x, y = (mid, op.center) if op.orient == "H" else (op.center, mid)
        cv.label(op.id, x, y, color=color, scale=0.45)

    cv.legend([("Door", DOOR_COLOR), ("Window / ventilator", WINDOW_COLOR)],
              "Doors and windows (wall fill = host wall thickness)")
    cv.save(path)
