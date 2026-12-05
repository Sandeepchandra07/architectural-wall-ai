# Architectural Wall Detection & Measurement

Python solution for the **Architectural Wall Detection & Measurement** assignment. The same pipeline runs identically on both provided floor plans (`data/FloorPlan1.pdf` and `data/FloorPlan2.pdf`) with zero per-drawing hardcoding—no hardcoded coordinates, wall lengths, layer colors, or scales.

## Setup & Execution

```bash
python -m venv .venv
# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
python main.py data/FloorPlan1.pdf data/FloorPlan2.pdf --out output
```

Running the command creates a dedicated output folder for each drawing under `output/`:

| File | Task & Description |
|---|---|
| `annotated_walls.png` | **Task 1:** Color-coded walls by thickness (`125 mm` Red, `250 mm` Green), labeled with wall ID and full length (mm). |
| `annotated_doors_windows.png` | **Task 3:** Detected doors (magenta) and windows/ventilators (blue) labeled with unique IDs over host walls shaded by thickness. |
| `walls.csv` | **Task 1:** Every wall with ID, thickness (mm), full length including openings (mm), grid alignment, and attached openings. |
| `grid_wall_lengths.csv` | **Task 2:** Total wall length per grid line, plus separate subtotals for numbered and alphabetical grids and off-grid partitions. |
| `doors_windows.csv` | **Tasks 3 & 4:** Every door and window with running ID (`D1…`, `W1…`), schedule tag on drawing, host wall ID, host wall thickness, and opening width (mm). |
| `report.xlsx` | Consolidated Excel workbook containing a summary sheet alongside individual tabs for Tasks 1 through 4. |

## Repository Structure

```text
main.py                    CLI entry point that runs the full pipeline for each input PDF
src/pdf_loader.py          Extracts vector segments, Bézier curves, fills, and text spans via PyMuPDF
src/grid.py                Detects grid lines, matches grid bubbles, and calibrates drawing scale (mm/pt)
src/walls.py               Pairs parallel wall faces, resolves thickness, bridges openings, and detects windows
src/doors.py               Detects door swings (quarter-circle arcs + leaf lines) and merges double doors
src/openings.py            Assigns running IDs (D1/W1…) and associates printed schedule tags
src/report.py              Computes grid-wise totals and exports CSV and Excel reports
src/draw.py                Renders annotated visual overlays using OpenCV
data/FloorPlan1.pdf        Input architectural floor plan 1
data/FloorPlan2.pdf        Input architectural floor plan 2
Approach_and_Results.pdf   Detailed methodology, verification tables, and annotated output report
output/                    Generated CSVs, Excel workbooks, and annotated PNG overlays
```

## Methodology

### Why Vector Geometry Instead of Raster Image Processing
Both PDFs are direct vector exports from AutoCAD rather than scanned images. All wall lines, door swing arcs, glazing lines, grid dashes, and dimension strings exist as exact geometric primitives inside the PDF.

Extracting vector paths directly with PyMuPDF provides millimeter-level precision without rasterization blur or OCR errors. OpenCV is used only at the final stage to draw the annotated output images.

### Color- and Sheet-Invariant Layer Discovery
Even though these drawings use red for walls, cyan for grids, blue for windows, and gold for doors, different CAD templates use different color conventions. Each layer is identified purely from geometric structure, and all spatial tolerances are defined in millimeters (calibrated from the drawing's own dimension strings) or relative to text size:
- **Grid layer:** Stroke color of long dashed lines terminating at circled alphanumeric bubbles (`A, B, C…` and `1, 2, 3…`).
- **Wall layer:** Stroke color whose segments pair up into parallel faces separated by standard wall thicknesses.
- **Doors:** Quarter-circle swing arcs paired with a straight leaf line of the same stroke color.
- **Windows:** Non-wall, non-grid parallel glazing lines running along a gap in a wall centerline.

### 1. Grid Detection & Scale Calibration (`src/grid.py`)
- Collinear axis-aligned dashes of the same stroke color are grouped into continuous lines. Only lines that have circled labels near their ends, span a significant portion of the sheet relative to label size, and cross at least two perpendicular grid lines are kept—filtering out leader lines, dimension ticks, and section lines (`A-A'`, `B-B'`).
- **Scale calibration:** For every pair of neighboring parallel grid lines, each numeric dimension written between them yields a candidate ratio `dimension_mm / distance_pt`. Taking the median of the strongest consensus cluster calibrates the drawing scale:
  - **FloorPlan1:** `52.93 mm/pt` (14 grid lines: `A–J`, `1–4`)
  - **FloorPlan2:** `31.75 mm/pt` (15 grid lines: `A–H`, `1–7`; handles the page's `270°` rotation via its transformation matrix)

### 2. Wall Detection & Thickness Classification — Task 1 (`src/walls.py`)
1. **Parallel Face Pairing:** Every horizontal or vertical wall-layer line is paired with the nearest parallel wall line `60–320 mm` away that has no intervening wall line between them.
2. **Thickness Snapping:** The perpendicular distance between paired faces is snapped to standard architectural sizes (`75, 100, 115, 125, 150, 200, 230, 250, 300 mm`).
3. **Removing False Parallel Bands:** Exterior sill, step, or sunshade lines drawn next to an outer wall face create duplicate adjacent bands. When two bands share a face line, the thicker wall—or, if thicknesses are close, the one on the longer continuing centerline—is kept.
4. **Bridging Openings & Junctions:** Collinear wall pieces of the same thickness are merged into a single wall run when the gap between them is:
   - a crossing wall (`T` or `+` junction),
   - a detected **window** (glazing lines inside the gap), or
   - a detected **door** opening.

   Structural columns (filled rectangles at grid intersections) and open passages terminate the wall.
5. **Length Calculation:** Because door and window gaps are bridged, reported wall lengths **include openings** (e.g., a `3650 mm` wall with an `1800 mm` window is measured as `3650 mm`), rounded to `5 mm`.

### 3. Door & Window Detection — Task 3 (`src/doors.py`, `src/walls.py`)
- **Doors:** Each door swing is parsed from its quarter-circle Bézier arc and straight leaf line. The arc center gives the hinge jamb, the radius gives the leaf width, and the leaf line indicates the open position—allowing the closed jamb segment along the wall to be inferred. Opposing double-leaf arcs are merged into a single double door, and doors next to columns or corners snap to the closest collinear wall.
- **Windows:** Gaps along a wall line containing at least two parallel glazing lines inside the wall band (including wall-to-column windows) are recorded as windows.

### 4. IDs, Schedule Tags & Opening Widths — Tasks 3 & 4 (`src/openings.py`, `src/report.py`)
- Walls (`WL01, WL02…`), doors (`D1, D2…`), and windows (`W1, W2…`) are numbered in top-left to bottom-right reading order on the sheet.
- Each opening is matched with the nearest printed schedule tag (`D3`, `MD`, `W1`, `V1`, `KW`, `SW`, `RJ1`). Sliding openings tagged with a door code (`SD`, `D…`) within `1 m` are reclassified as doors.
- Opening widths are computed from the arc radius (combined width for double doors) or bridged wall gap (for windows) and rounded to `25 mm`.

### 5. Grid-Wise Wall Totals — Task 2 (`src/report.py`)
Each wall is assigned to its closest parallel grid line if the grid line lies within `half wall thickness + 200 mm` of the wall centerline. Lengths are summed per grid line with separate subtotals for numbered and alphabetical grids, while internal partitions not aligned to any grid line are listed separately under `off-grid`.

## Results Summary

| Metric | FloorPlan1 | FloorPlan2 |
|---|---|---|
| Calibrated Scale (`mm/pt`) | 52.93 | 31.75 |
| Grid Lines | A–J, 1–4 (14 total) | A–H, 1–7 (15 total) |
| Walls | 74 (`125 mm`: 50, `250 mm`: 24) | 46 (`125 mm`: 23, `250 mm`: 23) |
| Doors | 27 | 12 |
| Windows / Ventilators | 24 | 18 |
| Total on Numbered Grid Lines | 114,705 mm | 48,510 mm |
| Total on Alphabetical Grid Lines | 100,985 mm | 59,810 mm |
| Off-Grid Internal Walls | 26 walls, 50,575 mm | 15 walls, 22,805 mm |

### Spot-Checks Against Printed Dimensions

| Plan | Element | Printed (mm) | Computed (mm) |
|---|---|---|---|
| 1 | Outer / Inner wall thickness | 250 / 125 | 250 / 125 |
| 1 | `WL08` — Grid 1, bay H–J | 7,425 | 7,425 |
| 1 | `WL06` — Grid 1, Warden Room (`3650 × 5500`) | 3,650 | 3,650 |
| 1 | Room walls along Grid 3 (`3650` wide rooms) | 3,650 | 3,645–3,650 |
| 1 | `WL18` — Grid D, room depth (`3650 × 5500`) | 5,500 | 5,500 |
| 1 | `WL19 / WL20` — Staircase walls (`3900 × 5625`) | 5,625 | 5,630 |
| 1 | `WL70` — Grid 4, Entrance Lobby (`3900 × 5275`) | 3,900 | 3,900 |
| 2 | Outer / Inner wall thickness | 250 / 125 | 250 / 125 |
| 2 | `WL01` — Grid 1, Servant Room + Toilet | 5,575 | 5,575 |
| 2 | `WL46` — Grid 7, Waiting Lobby | 3,525 | 3,525 |
| 2 | `WL36` — Toilet exterior wall | 1,375 | 1,375 |

## Assumptions
- Input files are vector-based CAD PDFs where each drafting layer uses a consistent stroke color (without assuming specific RGB values) and includes numeric millimeter dimensions between adjacent grid lines for scale calibration.
- Walls are orthogonal (horizontal or vertical on the sheet) and run along straight centerlines between structural column faces, thickness changes, or free ends; columns are excluded from wall lengths.
- Ventilators (`V1`, `V2`), specialized windows (`KW`, `SW`), and the jaali opening (`RJ1` at Grid A in Plan 1) are classified under windows.
- Where two grid lines are closely spaced (`A/B`, `C/D`, `F/G` at `75 mm` apart or `1/2` at `150 mm` apart in Plan 2), a wall is assigned only to the closer grid line so its length is not double-counted.

## Limitations
- **Scale & Vector Input Requirement:** Drawings lacking numeric dimension strings between grid lines cannot be auto-calibrated, and raster/scanned PDFs without vector paths are not supported without a prior raster-to-vector stage.
- **Non-Orthogonal Geometry & Segmented Arcs:** Curved or diagonal walls are not handled, and door swings exported as segmented polylines rather than Bézier curves are skipped by the curve-based swing detector.
- **Dense Tag Clusters & Short Stubs:** In tightly packed toilet blocks, nearest-neighbor tag matching can occasionally inherit an adjacent opening's tag without affecting the opening's running ID, width, or host wall assignment. Isolated piers shorter than `300 mm` (or narrower than `2×` their thickness) are filtered out unless they contain an opening.