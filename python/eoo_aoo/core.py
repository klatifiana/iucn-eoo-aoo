"""EOO, AOO and Criterion B thresholds. Works on projected x/y in metres."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.spatial import ConvexHull, QhullError

B1_LIMITS = {"CR": 100.0, "EN": 5000.0, "VU": 20000.0}   # EOO, km2
B2_LIMITS = {"CR": 10.0, "EN": 500.0, "VU": 2000.0}      # AOO, km2
NOT_THREATENED = "above VU threshold"


@dataclass
class AOOResult:
    cells_fixed: int          # occupied cells, grid origin at (0, 0)
    cells_min: int            # lowest count over the shifted origins
    area_fixed_km2: float
    area_min_km2: float
    shift_x_m: float          # origin shift giving the lowest count
    shift_y_m: float
    cell_index: np.ndarray    # (n, 2) column/row index of occupied cells, best origin
    cell_size_m: float


@dataclass
class EOOResult:
    hull_km2: float           # convex hull area (0 if fewer than 3 non-collinear points)
    eoo_km2: float            # after the EOO >= AOO rule
    set_to_aoo: bool
    hull_xy: np.ndarray | None


def occupied_cells(xy: np.ndarray, cell: float, x0: float = 0.0, y0: float = 0.0) -> np.ndarray:
    idx = np.floor((np.asarray(xy, float) - [x0, y0]) / cell).astype(np.int64)
    return np.unique(idx, axis=0)


def compute_aoo(xy: np.ndarray, cell: float = 2000.0, shifts: int = 4) -> AOOResult:
    cell_km2 = (cell / 1000.0) ** 2
    fixed = occupied_cells(xy, cell)
    best = (len(fixed), 0.0, 0.0, fixed)
    for i in range(shifts):
        for j in range(shifts):
            x0, y0 = i * cell / shifts, j * cell / shifts
            c = occupied_cells(xy, cell, x0, y0)
            if len(c) < best[0]:
                best = (len(c), x0, y0, c)
    n, x0, y0, cells = best
    return AOOResult(len(fixed), n, len(fixed) * cell_km2, n * cell_km2, x0, y0, cells, cell)


def compute_eoo(xy: np.ndarray, aoo_km2: float) -> EOOResult:
    pts = np.unique(np.asarray(xy, float), axis=0)
    hull_xy, area = None, 0.0
    if len(pts) >= 3:
        try:
            h = ConvexHull(pts)
            area = h.volume / 1e6          # in 2-D, "volume" is the area
            hull_xy = pts[h.vertices]
        except QhullError:                 # all points on one line
            area = 0.0
    eoo = max(area, aoo_km2)
    return EOOResult(area, eoo, area < aoo_km2, hull_xy)


def b_category(value_km2: float, limits: dict[str, float]) -> str:
    for cat, lim in limits.items():
        if value_km2 < lim:
            return cat
    return NOT_THREATENED


def cell_polygons(aoo: AOOResult) -> list[np.ndarray]:
    """Corner coordinates (5 x 2, closed ring) of each occupied cell."""
    s = aoo.cell_size_m
    out = []
    for cx, cy in aoo.cell_index:
        x, y = aoo.shift_x_m + cx * s, aoo.shift_y_m + cy * s
        out.append(np.array([[x, y], [x + s, y], [x + s, y + s], [x, y + s], [x, y]]))
    return out
