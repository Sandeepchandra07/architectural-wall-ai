# Architectural Wall Detection & Measurement

I built this Python pipeline to detect walls, classify their thicknesses, compute grid-wise wall lengths, and associate doors and windows with their host walls from 2D architectural floor plans (`data/FloorPlan1.pdf` and `data/FloorPlan2.pdf`).

The exact same code runs on both floor plans without any per-drawing hardcoding. Nothing is fixed in advance—no coordinates, wall lengths, layer colors, or scales.

## Setup & Running the Code

```bash
python -m venv .venv
# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
python main.py data/FloorPlan1.pdf data/FloorPlan2.pdf --out output
```

Running the script creates a separate output directory for each floor plan inside `output/`:

| File | Task & Description |
|---|---|
| `annotated_walls.png` | **Task 1:** Walls colored by thickness (`125 mm` in red, `250 mm` in green) with wall ID and full length in mm. |
| `annotated_doors_windows.png` | **Task 3:** Doors (magenta) and windows/ventilators (blue) labeled with unique IDs over host walls shaded by thickness. |
| `walls.csv` | **Task 1:** Wall-level breakdown including ID, thickness (mm), length including openings (mm), grid line, and attached openings. |
| `grid_wall_lengths.csv` | **Task 2:** Total wall length per grid line, along with separate totals for numbered and alphabetical grids and off-grid partitions. |
| `doors_windows.csv` | **Tasks 3 & 4:** Opening ID (`D1…`, `W1…`), schedule tag printed on the drawing, host wall ID, host wall thickness, and opening width (mm). |
| `report.xlsx` | Combined Excel workbook with a summary tab and individual sheets for Tasks 1 to 4. |

## Project Structure

```text
main.py                    Entry point that runs the full pipeline for each PDF
src/pdf_loader.py          Extracts vector lines, curves, filled shapes, and text via PyMuPDF
src/grid.py                Detects grid lines, matches grid bubbles, and calculates drawing scale (mm/pt)
src/walls.py               Pairs parallel wall faces, resolves thickness, bridges openings, and detects windows
src/doors.py               Detects door swings (quarter-circle arcs + leaf lines) and merges double doors
src/openings.py            Assigns running IDs (D1/W1…) and matches printed schedule tags
src/report.py              Computes grid-wise totals and writes CSV and Excel reports
src/draw.py                Draws annotated visual overlays with OpenCV
data/FloorPlan1.pdf        Input floor plan 1
data/FloorPlan2.pdf        Input floor plan 2
Approach_and_Results.pdf   Detailed write-up of methodology, verification checks, and visual results
output/                    Generated CSVs, Excel workbooks, and annotated images
```
## Pipeline Architecture

![Pipeline Architecture](docs/pipeline_architecture.png)

## How It Works

### Why Vector Geometry Instead of Image Processing
When I inspected both PDFs, I saw they are direct AutoCAD vector exports rather than scanned images. Every wall line, door arc, window line, grid dash, and dimension text exists as exact geometry inside the PDF.

Reading vector paths directly with PyMuPDF gives exact millimeter precision without rasterization blur or OCR errors. I only use OpenCV at the final step to render the annotated output PNGs.

### No Hardcoded Colors or Sheet Sizes
In these two drawings, walls are drawn in red, grids in cyan, windows in blue, and doors in gold. However, another CAD file might use completely different colors. Instead of relying on RGB values, I detect each layer from its geometry, and express every tolerance in millimeters (using the calibrated scale) or relative to text size:
- **Grid layer:** Long dashed lines that terminate at circled labels (`A, B, C…` and `1, 2, 3…`).
- **Wall layer:** The stroke color whose segments pair up into parallel faces separated by standard wall thicknesses.
- **Doors:** Quarter-circle arcs paired with a straight leaf line of the same color.
- **Windows:** Non-wall, non-grid parallel glazing lines running along a gap in a wall centerline.

### 1. Grid Detection & Scale Calibration (`src/grid.py`)
- Collinear axis-aligned dashes of the same color are grouped into continuous lines. I only keep lines that have circled labels near their ends, span a significant length compared to the label size, and intersect at least two perpendicular grid lines. This cleanly filters out leader lines, dimension ticks, and section lines (`A-A'`, `B-B'`).
- **Scale calculation:** Between every pair of neighboring parallel grid lines, each dimension number printed in that bay gives a candidate ratio `dimension_mm / distance_pt`. Taking the median of the strongest cluster gives the drawing scale:
  - **FloorPlan1:** `52.93 mm/pt` (14 grid lines: `A–J`, `1–4`)
  - **FloorPlan2:** `31.75 mm/pt` (15 grid lines: `A–H`, `1–7`; also handles the page's `270°` rotation through its transformation matrix)

### 2. Wall Detection & Thickness Classification — Task 1 (`src/walls.py`)
1. **Pairing Wall Faces:** Every horizontal or vertical wall line is paired with the nearest parallel wall line `60–320 mm` away that has no other wall line between them.
2. **Thickness Snapping:** The distance between the two faces is snapped to standard wall sizes (`75, 100, 115, 125, 150, 200, 230, 250, 300 mm`).
3. **Removing False Parallel Bands:** Steps, sills, or sunshade lines drawn next to an outer wall often form a second parallel band sharing one face line. When two bands share a face, I keep the thicker wall, or if their thicknesses are close, the one lying on the longer continuing centerline.
4. **Merging Across Openings & Junctions:** Collinear wall pieces of the same thickness are merged into one continuous wall when the gap between them contains:
   - a crossing wall (`T` or `+` junction),
   - a detected **window** (glazing lines inside the gap), or
   - a detected **door** opening.

   Structural columns (filled rectangles at grid intersections) and open passages end the wall.
5. **Wall Length:** Because doors and windows are bridged, each wall's length includes its openings (for example, a `3650 mm` wall with an `1800 mm` window is reported as `3650 mm`), rounded to `5 mm`.

### 3. Door & Window Detection — Task 3 (`src/doors.py`, `src/walls.py`)
- **Doors:** Each door swing is parsed from its quarter-circle Bézier arc and straight leaf line. The arc center gives the hinge jamb, the radius gives the leaf width, and the leaf line shows the open position so the closed jamb along the wall can be reconstructed. Opposing double-leaf arcs are merged into one double door, and doors next to columns or corners attach to the closest collinear wall.
- **Windows:** Gaps along a wall line containing at least two parallel glazing lines inside the wall band (including windows between a wall end and a column) are recorded as windows.

### 4. IDs, Schedule Tags & Opening Widths — Tasks 3 & 4 (`src/openings.py`, `src/report.py`)
- Walls (`WL01, WL02…`), doors (`D1, D2…`), and windows (`W1, W2…`) are numbered in top-left to bottom-right reading order on the sheet.
- Each opening is paired with the nearest printed schedule tag (`D3`, `MD`, `W1`, `V1`, `KW`, `SW`, `RJ1`). Sliding openings that have a door tag (`SD`, `D…`) within `1 m` are reported as doors.
- Opening widths are calculated from the arc radius (combined width for double doors) or bridged wall gap (for windows) and rounded to `25 mm`.

### 5. Grid-Wise Wall Totals — Task 2 (`src/report.py`)
Each wall is assigned to its closest parallel grid line if the grid line lies within `half wall thickness + 200 mm` of the wall centerline. Lengths are summed per grid line with separate totals for numbered and alphabetical grids, while internal walls not aligned to any grid line are listed separately under `off-grid`.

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
- Input files are vector-based CAD PDFs where each layer uses a consistent stroke color (without assuming specific RGB values) and includes numeric millimeter dimensions between adjacent grid lines for scale calibration.
- Walls are orthogonal (horizontal or vertical on the sheet) and run along straight centerlines between structural column faces, thickness changes, or free ends; columns are not counted as walls.
- Ventilators (`V1`, `V2`), specialized windows (`KW`, `SW`), and the jaali opening (`RJ1` at Grid A in Plan 1) are categorized as windows.
- Where two grid lines sit very close together (`A/B`, `C/D`, `F/G` at `75 mm` apart or `1/2` at `150 mm` apart in Plan 2), a wall is assigned only to the closer grid line so its length is not counted twice.

## Limitations
- **Scale & Vector Input Requirement:** Drawings without numeric dimension strings between grid lines cannot be auto-calibrated, and raster/scanned PDFs without vector paths are not supported without a prior raster-to-vector stage.
- **Non-Orthogonal Geometry & Segmented Arcs:** Curved or diagonal walls are not handled, and door swings exported as segmented polylines rather than Bézier curves are skipped by the curve-based swing detector.
- **Dense Tag Clusters & Short Stubs:** In tightly packed toilet blocks, nearest-neighbor tag matching can occasionally pick up a neighboring opening's tag without affecting the opening's running ID, width, or host wall assignment. Isolated piers shorter than `300 mm` (or narrower than `2×` their thickness) are filtered out unless they contain an opening.