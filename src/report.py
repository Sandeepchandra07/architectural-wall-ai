"""
Builds the result tables (walls, grid totals, openings) and writes them to
CSV and Excel.
"""
import pandas as pd


def mm(value_pt, scale, step=5):
    return int(round(value_pt * scale / step) * step)


def display_orientation(plan, orient):
    """Orientation as seen on the printed sheet (page may be rotated)."""
    if plan.rotation in (90, 270):
        orient = "V" if orient == "H" else "H"
    return "Horizontal" if orient == "H" else "Vertical"


def number_walls(plan, walls, scale):
    def reading_order(w):
        mid = (w.start + w.end) / 2
        x, y = (mid, w.center) if w.orient == "H" else (w.center, mid)
        m = plan.rot_matrix
        px = x * m.a + y * m.c + m.e
        py = x * m.b + y * m.d + m.f
        return (round(py * scale / 1000), px)

    walls.sort(key=reading_order)
    for i, w in enumerate(walls, 1):
        w.id = f"WL{i:02d}"


def assign_grid(walls, grid, scale, tol_mm=200):
    """A wall belongs to the closest parallel grid line within reach."""
    for w in walls:
        w.grid = ""
        best = None
        for g in grid:
            if g.orientation != w.orient:
                continue
            d = abs(g.pos - w.center)
            if d <= w.thickness_pt / 2 + tol_mm / scale and (best is None or d < best[0]):
                best = (d, g)
        if best:
            w.grid = best[1].label


def walls_table(plan, walls, scale):
    rows = []
    for w in walls:
        doors = [o.id for o in w.openings if o.kind == "Door"]
        wins = [o.id for o in w.openings if o.kind == "Window"]
        rows.append({
            "Wall ID": w.id,
            "Thickness (mm)": w.thickness_mm,
            "Length incl. openings (mm)": mm(w.end - w.start, scale),
            "Orientation": display_orientation(plan, w.orient),
            "Grid line": w.grid or "off-grid",
            "Doors on wall": ", ".join(doors),
            "Windows on wall": ", ".join(wins),
            "Openings width total (mm)": sum(mm(o.end - o.start, scale, step=25) for o in w.openings),
        })
    return pd.DataFrame(rows)


def grid_table(walls, grid, scale):
    rows = []
    labels = []
    for g in grid:
        if g.label not in labels:
            labels.append(g.label)

    def sort_key(label):
        return (0, int(label)) if label.isdigit() else (1, label)

    for label in sorted(labels, key=sort_key):
        on_line = [w for w in walls if w.grid == label]
        rows.append({
            "Grid line": label,
            "Type": "Numbered" if label.isdigit() else "Alphabetical",
            "No. of walls": len(on_line),
            "Wall IDs": ", ".join(w.id for w in on_line),
            "Total wall length (mm)": sum(mm(w.end - w.start, scale) for w in on_line),
        })

    df = pd.DataFrame(rows)
    num = df[df["Type"] == "Numbered"]["Total wall length (mm)"].sum()
    alpha = df[df["Type"] == "Alphabetical"]["Total wall length (mm)"].sum()
    off = [w for w in walls if not w.grid]

    extra = pd.DataFrame([
        {"Grid line": "TOTAL - numbered grid lines", "Type": "Numbered", "Total wall length (mm)": num},
        {"Grid line": "TOTAL - alphabetical grid lines", "Type": "Alphabetical", "Total wall length (mm)": alpha},
        {"Grid line": "Walls not on a grid line", "Type": "Off-grid", "No. of walls": len(off),
         "Wall IDs": ", ".join(w.id for w in off),
         "Total wall length (mm)": sum(mm(w.end - w.start, scale) for w in off)},
    ])
    out = pd.concat([df, extra], ignore_index=True)
    out["No. of walls"] = out["No. of walls"].astype("Int64")
    return out


def openings_table(plan, openings, scale):
    rows = []
    for o in openings:
        rows.append({
            "Opening ID": o.id,
            "Type": o.kind + (" (double leaf)" if o.double else ""),
            "Schedule tag on drawing": o.tag,
            "Wall ID": o.wall.id if o.wall else "-",
            "Wall thickness (mm)": o.wall.thickness_mm if o.wall else "not on a detected wall",
            "Opening width (mm)": mm(o.end - o.start, scale, step=25),
            "Orientation": display_orientation(plan, o.orient),
        })
    return pd.DataFrame(rows)


def write_reports(out_dir, name, scale, walls_df, grid_df, open_df):
    walls_df.to_csv(out_dir / "walls.csv", index=False)
    grid_df.to_csv(out_dir / "grid_wall_lengths.csv", index=False)
    open_df.to_csv(out_dir / "doors_windows.csv", index=False)

    summary = pd.DataFrame([
        ("Floor plan", name),
        ("Drawing scale (mm per PDF point)", round(scale, 3)),
        ("Walls detected", len(walls_df)),
        ("Doors detected", int((open_df["Type"].str.startswith("Door")).sum()) if len(open_df) else 0),
        ("Windows detected", int((open_df["Type"] == "Window").sum()) if len(open_df) else 0),
        ("Wall thicknesses found (mm)", ", ".join(str(t) for t in sorted(walls_df["Thickness (mm)"].unique()))),
        ("Total wall length (mm)", int(walls_df["Length incl. openings (mm)"].sum())),
    ], columns=["Item", "Value"])

    with pd.ExcelWriter(out_dir / "report.xlsx", engine="openpyxl") as xl:
        for sheet, df in (("Summary", summary), ("Task1_Walls", walls_df),
                          ("Task2_Grid_Totals", grid_df), ("Task3_4_Doors_Windows", open_df)):
            df.to_excel(xl, sheet_name=sheet, index=False)
            ws = xl.sheets[sheet]
            for col in ws.columns:
                width = max(len(str(c.value)) if c.value is not None else 0 for c in col)
                ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
