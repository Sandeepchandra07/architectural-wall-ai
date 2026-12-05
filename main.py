"""
Architectural wall detection & measurement.

Usage:
    python main.py FloorPlan1.pdf FloorPlan2.pdf --out output
"""
import argparse
from pathlib import Path

from src.draw import draw_openings, draw_walls
from src.grid import find_grid_lines, find_scale
from src.openings import label_openings
from src.pdf_loader import load_plan
from src.report import (assign_grid, grid_table, number_walls, openings_table,
                        walls_table, write_reports)
from src.walls import build_walls


def process(pdf_path, out_root):
    name = Path(pdf_path).stem
    out_dir = Path(out_root) / name
    out_dir.mkdir(parents=True, exist_ok=True)

    plan = load_plan(pdf_path, name)

    grid = find_grid_lines(plan)
    scale = find_scale(plan, grid)

    walls, openings, _ = build_walls(plan, scale, grid)
    number_walls(plan, walls, scale)
    openings = label_openings(plan, openings, scale)
    assign_grid(walls, grid, scale)

    walls_df = walls_table(plan, walls, scale)
    grid_df = grid_table(walls, grid, scale)
    open_df = openings_table(plan, openings, scale)
    write_reports(out_dir, name, scale, walls_df, grid_df, open_df)

    draw_walls(plan, walls, scale, str(out_dir / "annotated_walls.png"))
    draw_openings(plan, walls, openings, str(out_dir / "annotated_doors_windows.png"))

    n_doors = sum(o.kind == "Door" for o in openings)
    print(f"{name}: scale {scale:.2f} mm/pt, {len(grid)} grid lines, {len(walls)} walls, "
          f"{n_doors} doors, {len(openings) - n_doors} windows -> {out_dir}")


def main():
    parser = argparse.ArgumentParser(description="Detect walls, doors and windows in floor plan PDFs")
    parser.add_argument("pdfs", nargs="+", help="floor plan PDF files")
    parser.add_argument("--out", default="output", help="output folder")
    args = parser.parse_args()

    for pdf in args.pdfs:
        process(pdf, args.out)


if __name__ == "__main__":
    main()
