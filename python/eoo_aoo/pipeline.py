"""Runs the full assessment for every species in the inputs."""
from __future__ import annotations

import hashlib
import json
import logging
import platform
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import __version__
from .config import Settings
from .core import B1_LIMITS, B2_LIMITS, b_category, compute_aoo, compute_eoo
from .data import list_input_files, read_occurrences, screen_records
from .outputs import (HAS_GEOPANDAS, provider_attribution, safe_name, write_geojson, write_geopackage,
                      write_map)
from .projection import HAS_PYPROJ, EqualAreaProjector, centre_of

log = logging.getLogger("eoo_aoo")
BASEMAP_FAILURES: list[str] = []


def assess_species(name: str, recs: pd.DataFrame, s: Settings, out: Path) -> dict:
    lonlat = recs[["longitude", "latitude"]].to_numpy(float)
    lon0, lat0 = centre_of(lonlat[:, 0], lonlat[:, 1])
    proj = EqualAreaProjector(lon0, lat0, s.target_crs)
    xy = proj.forward(lonlat[:, 0], lonlat[:, 1])

    aoo = compute_aoo(xy, s.cell_size_m, s.grid_shifts)
    eoo = compute_eoo(xy, aoo.area_min_km2)

    notes = []
    if len(recs) < 3:
        notes.append("fewer than 3 records: no hull, EOO set to AOO")
    elif eoo.hull_xy is None:
        notes.append("records lie on one line: no hull, EOO set to AOO")
    elif eoo.set_to_aoo:
        notes.append("hull smaller than AOO: EOO set to AOO")
    if np.ptp(lonlat[:, 0]) > 180:
        notes.append("range crosses the 180° meridian (handled by centring the projection)")
    b2_fixed, b2_min = b_category(aoo.area_fixed_km2, B2_LIMITS), b_category(aoo.area_min_km2, B2_LIMITS)
    if b2_fixed != b2_min:
        notes.append(f"B2 category depends on grid position ({b2_fixed} unshifted vs {b2_min} minimum)")

    files = {}
    stem = safe_name(name)
    if s.write_spatial:
        p = out / "spatial" / f"{stem}.geojson"
        write_geojson(p, name, lonlat, aoo, eoo, proj)
        files["geojson"] = p.name
        if HAS_GEOPANDAS and proj.crs is not None:
            g = out / "spatial" / f"{stem}.gpkg"
            write_geopackage(g, name, xy, aoo, eoo, proj)
            files["gpkg"] = g.name
    if s.write_maps:
        m = out / "maps" / f"{stem}.png"
        msg = write_map(m, name, xy, aoo, eoo, proj, s.basemap, s.basemap_zoom, s.basemap_cache_dir)
        if msg:
            log.warning("%s: %s. Map saved without it.", name, msg)
            BASEMAP_FAILURES.append(name)

    return {
        "species": name,
        "n_records": len(recs),
        "eoo_hull_km2": round(eoo.hull_km2, 2),
        "eoo_km2": round(eoo.eoo_km2, 2),
        "aoo_cells_unshifted": aoo.cells_fixed,
        "aoo_unshifted_km2": aoo.area_fixed_km2,
        "aoo_cells": aoo.cells_min,
        "aoo_km2": aoo.area_min_km2,
        "grid_shift_x_m": aoo.shift_x_m,
        "grid_shift_y_m": aoo.shift_y_m,
        "B1_eoo_category": b_category(eoo.eoo_km2, B1_LIMITS),
        "B2_aoo_category": b2_min,
        "year_min": recs["year"].min(),
        "year_max": recs["year"].max(),
        "projection": proj.description,
        "notes": "; ".join(notes),
    }


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def run(s: Settings) -> pd.DataFrame:
    out = Path(s.output_dir)
    for sub in ("", "spatial", "maps"):
        (out / sub).mkdir(parents=True, exist_ok=True)

    handler = logging.FileHandler(out / "run.log", mode="w", encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    started = datetime.now(timezone.utc)
    BASEMAP_FAILURES.clear()

    try:
        log.info("eoo_aoo %s | projection: %s | GeoPackage: %s", __version__,
                 "pyproj" if HAS_PYPROJ else "spherical fallback (install pyproj)",
                 "yes" if HAS_GEOPANDAS else "no (install geopandas)")
        raw = read_occurrences(s)
        screened = screen_records(raw, s)
        kept = screened[screened["reason"] == ""]
        log.info("%d records read, %d kept, %d removed", len(raw), len(kept), len(raw) - len(kept))

        screened[screened["reason"] != ""].to_csv(out / "records_removed.csv", index=False)
        kept.drop(columns="reason").to_csv(out / "records_used.csv", index=False)

        rows, skipped = [], []
        for name, recs in kept.groupby("species", sort=True):
            if len(recs) < s.min_records:
                skipped.append({"species": name, "n_records": len(recs),
                                "reason": f"fewer than min_records ({s.min_records})"})
                log.warning("%s skipped: %d records", name, len(recs))
                continue
            try:
                r = assess_species(name, recs, s, out)
                rows.append(r)
                log.info("%s: EOO %.1f km2, AOO %.0f km2 (%d cells), B1 %s, B2 %s",
                         name, r["eoo_km2"], r["aoo_km2"], r["aoo_cells"],
                         r["B1_eoo_category"], r["B2_aoo_category"])
            except Exception as e:  # one bad species should not stop the batch
                skipped.append({"species": name, "n_records": len(recs), "reason": f"error: {e}"})
                log.exception("%s failed", name)

        results = pd.DataFrame(rows)
        results.to_csv(out / "eoo_aoo_results.csv", index=False)
        if skipped:
            pd.DataFrame(skipped).to_csv(out / "species_skipped.csv", index=False)

        reasons = screened["reason"].replace("", "kept").value_counts().rename_axis("result").reset_index(name="records")
        reasons.to_csv(out / "screening_summary.csv", index=False)

        try:
            import pyproj
            proj_version = pyproj.proj_version_str
        except ImportError:
            proj_version = None
        meta = {
            "implementation": "python",
            "tool_version": __version__,
            "proj_version": proj_version,
            "started_utc": started.isoformat(timespec="seconds"),
            "finished_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "python": platform.python_version(),
            "projection_engine": "pyproj" if HAS_PYPROJ else "spherical fallback",
            "settings": s.to_dict(),
            "inputs": [{"file": str(f), "sha256": _sha256(f)} for f in list_input_files(s.input)],
            "n_species_assessed": len(results),
            "n_species_skipped": len(skipped),
            "thresholds": {"B1_eoo_km2": B1_LIMITS, "B2_aoo_km2": B2_LIMITS},
            "basemap": None if s.basemap == "none" or not s.write_maps else {
                "name": s.basemap,
                "attribution": provider_attribution(s.basemap),
                "zoom": s.basemap_zoom or "auto",
                "tiles_retrieved_utc": started.isoformat(timespec="seconds"),
                "species_without_basemap": list(BASEMAP_FAILURES),
                "note": "Tiles change over time; the basemap is for display only and does not affect EOO or AOO.",
            },
        }
        (out / "run_metadata.json").write_text(json.dumps(meta, indent=2, default=str))
        log.info("Done: %d species assessed, %d skipped. Outputs in %s", len(results), len(skipped), out)
        return results
    finally:
        log.removeHandler(handler)
        handler.close()
