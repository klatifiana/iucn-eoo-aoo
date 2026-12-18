"""Spatial files and maps for each species."""
from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np

from .core import AOOResult, EOOResult, cell_polygons
from .projection import EqualAreaProjector

try:
    import geopandas as gpd
    from shapely.geometry import Point, Polygon
    HAS_GEOPANDAS = True
except ImportError:  # pragma: no cover
    HAS_GEOPANDAS = False


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") or "species"


def _ring_to_lonlat(proj: EqualAreaProjector, ring: np.ndarray, densify: int = 1) -> list:
    if densify > 1:   # add points along edges so long hull edges keep their shape in lon/lat
        pts = [ring[k] + (ring[k + 1] - ring[k]) * t
               for k in range(len(ring) - 1) for t in np.linspace(0, 1, densify, endpoint=False)]
        ring = np.vstack(pts + [ring[-1]])
    return proj.inverse(ring[:, 0], ring[:, 1]).round(7).tolist()


def write_geojson(path: Path, name: str, lonlat: np.ndarray, aoo: AOOResult,
                  eoo: EOOResult, proj: EqualAreaProjector) -> None:
    feats = [{"type": "Feature", "properties": {"layer": "point", "species": name},
              "geometry": {"type": "Point", "coordinates": [float(x), float(y)]}} for x, y in lonlat]
    for k, ring in enumerate(cell_polygons(aoo)):
        feats.append({"type": "Feature", "properties": {"layer": "aoo_cell", "cell_id": k + 1},
                      "geometry": {"type": "Polygon", "coordinates": [_ring_to_lonlat(proj, ring)]}})
    if eoo.hull_xy is not None:
        ring = np.vstack([eoo.hull_xy, eoo.hull_xy[:1]])
        feats.append({"type": "Feature", "properties": {"layer": "eoo_hull", "eoo_km2": round(eoo.hull_km2, 3)},
                      "geometry": {"type": "Polygon", "coordinates": [_ring_to_lonlat(proj, ring, densify=20)]}})
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))


def write_geopackage(path: Path, name: str, xy: np.ndarray, aoo: AOOResult,
                     eoo: EOOResult, proj: EqualAreaProjector) -> None:
    crs = proj.crs
    gpd.GeoDataFrame({"species": [name] * len(xy)}, geometry=[Point(p) for p in xy], crs=crs) \
        .to_file(path, layer="points", driver="GPKG")
    polys = [Polygon(r) for r in cell_polygons(aoo)]
    gpd.GeoDataFrame({"cell_id": range(1, len(polys) + 1)}, geometry=polys, crs=crs) \
        .to_file(path, layer="aoo_cells", driver="GPKG")
    if eoo.hull_xy is not None:
        gpd.GeoDataFrame({"eoo_km2": [eoo.hull_km2]}, geometry=[Polygon(eoo.hull_xy)], crs=crs) \
            .to_file(path, layer="eoo_hull", driver="GPKG")


# ---- Maps ---------------------------------------------------------------------

# Basemap names used in config.toml -> tile provider (same providers in the R version)
BASEMAPS = {
    "osm": "OpenStreetMap.Mapnik",
    "opentopomap": "OpenTopoMap",
    "esri_imagery": "Esri.WorldImagery",
    "carto_light": "CartoDB.Positron",
}
_R_MERC = 6378137.0


def to_web_mercator(lonlat: np.ndarray) -> np.ndarray:
    """EPSG:3857 coordinates, the projection web map tiles use. For display only."""
    lon = np.radians(lonlat[:, 0])
    lat = np.radians(np.clip(lonlat[:, 1], -85.05112878, 85.05112878))
    return np.column_stack([_R_MERC * lon, _R_MERC * np.log(np.tan(np.pi / 4 + lat / 2))])


def _densify(ring: np.ndarray, n: int) -> np.ndarray:
    pts = [ring[k] + (ring[k + 1] - ring[k]) * t
           for k in range(len(ring) - 1) for t in np.linspace(0, 1, n, endpoint=False)]
    return np.vstack(pts + [ring[-1]])


def provider_attribution(basemap: str) -> str | None:
    try:
        import xyzservices.providers as xyz
        return xyz.query_name(BASEMAPS[basemap]).get("attribution")
    except Exception:
        return None


def _add_basemap(ax, basemap: str, zoom: int | None, cache_dir: str | None) -> None:
    import contextily as ctx
    import xyzservices.providers as xyz
    provider = xyz.query_name(BASEMAPS[basemap])
    if cache_dir:
        Path(cache_dir).mkdir(parents=True, exist_ok=True)
        ctx.set_cache_dir(cache_dir)
    # attribution=None makes contextily print the provider's required credit on the map
    ctx.add_basemap(ax, source=provider, zoom=zoom if zoom else "auto", attribution=None, attribution_size=7)


def draw_species_map(ax, name: str, xy: np.ndarray, aoo: AOOResult, eoo: EOOResult,
                     proj: EqualAreaProjector | None = None, basemap: str = "none",
                     zoom: int | None = None, cache_dir: str | None = None) -> str | None:
    """Draws the map on a matplotlib axis. Returns a message if the basemap could not be added."""
    from matplotlib.patches import Polygon as MplPolygon

    title = (f"{name}\nEOO {eoo.eoo_km2:,.0f} km²  |  AOO {aoo.area_min_km2:,.0f} km² "
             f"({aoo.cells_min} cells)")
    hull_style = dict(facecolor="#9FE1CB", edgecolor="#0F6E56", alpha=0.5, label="EOO hull")
    cell_style = dict(facecolor="#AFA9EC", edgecolor="#534AB7", linewidth=0.6)

    if basemap == "none" or proj is None:
        if eoo.hull_xy is not None:
            ax.add_patch(MplPolygon(eoo.hull_xy / 1000, closed=True, **hull_style))
        for k, ring in enumerate(cell_polygons(aoo)):
            ax.add_patch(MplPolygon(ring / 1000, closed=True, label="AOO cells" if k == 0 else None, **cell_style))
        ax.scatter(xy[:, 0] / 1000, xy[:, 1] / 1000, s=10, color="#993C1D", zorder=3, label="Records")
        ax.set_aspect("equal")
        ax.autoscale_view()
        ax.set_xlabel("km (equal-area projection)")
        ax.set_ylabel("km")
        ax.set_title(title, fontsize=11)
        ax.legend(loc="best", fontsize=8, frameon=False)
        return None

    # With a basemap everything is drawn in Web Mercator (EPSG:3857), the projection of the tiles.
    # Areas are still measured in the equal-area projection; this only changes the picture.
    lonlat_pts = proj.inverse(xy[:, 0], xy[:, 1])
    wrap = np.ptp(lonlat_pts[:, 0]) > 180

    def merc(ring_xy: np.ndarray, densify: int = 1) -> np.ndarray:
        r = _densify(ring_xy, densify) if densify > 1 else ring_xy
        ll = proj.inverse(r[:, 0], r[:, 1])
        if wrap:
            ll[:, 0] = np.where(ll[:, 0] < 0, ll[:, 0] + 360, ll[:, 0])
        return to_web_mercator(ll)

    pts_m = merc(xy)
    if eoo.hull_xy is not None:
        ax.add_patch(MplPolygon(merc(np.vstack([eoo.hull_xy, eoo.hull_xy[:1]]), 20), closed=True,
                                zorder=2, **hull_style))
    for k, ring in enumerate(cell_polygons(aoo)):
        ax.add_patch(MplPolygon(merc(ring), closed=True, alpha=0.85, zorder=3,
                                label="AOO cells" if k == 0 else None, **cell_style))
    ax.scatter(pts_m[:, 0], pts_m[:, 1], s=10, color="#993C1D", edgecolor="white", linewidth=0.3,
               zorder=4, label="Records")

    span = max(np.ptp(pts_m[:, 0]), np.ptp(pts_m[:, 1]), 1.0)
    pad = max(0.15 * span, 3000.0)
    cx, cy = pts_m[:, 0].mean(), pts_m[:, 1].mean()
    half = span / 2 + pad
    ax.set_xlim(min(pts_m[:, 0].min() - pad, cx - half), max(pts_m[:, 0].max() + pad, cx + half))
    ax.set_ylim(min(pts_m[:, 1].min() - pad, cy - half), max(pts_m[:, 1].max() + pad, cy + half))
    ax.set_aspect("equal")

    note = None
    try:
        _add_basemap(ax, basemap, zoom, cache_dir)
    except Exception as e:  # no internet, contextily not installed, provider down...
        note = f"basemap '{basemap}' not added ({type(e).__name__}: {e})"
        ax.set_facecolor("#F1EFE8")
    ax.set_xticks([]); ax.set_yticks([])
    ax.set_title(title, fontsize=11)
    ax.legend(loc="lower left", fontsize=8, framealpha=0.85)
    return note


def write_map(path: Path, name: str, xy: np.ndarray, aoo: AOOResult, eoo: EOOResult,
              proj: EqualAreaProjector | None = None, basemap: str = "none",
              zoom: int | None = None, cache_dir: str | None = None) -> str | None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    fig = Figure(figsize=(7, 7))
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    note = draw_species_map(ax, name, xy, aoo, eoo, proj, basemap, zoom, cache_dir)
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    return note
