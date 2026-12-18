import json

import numpy as np
import pandas as pd
import pytest

from eoo_aoo.config import load_settings
from eoo_aoo.core import b_category, B1_LIMITS, B2_LIMITS, compute_aoo, compute_eoo
from eoo_aoo.pipeline import run
from eoo_aoo.projection import EqualAreaProjector, centre_of


# ---- core -------------------------------------------------------------------

def test_square_hull_area():
    xy = np.array([[0, 0], [10_000, 0], [10_000, 10_000], [0, 10_000], [5_000, 5_000]])
    e = compute_eoo(xy, aoo_km2=0)
    assert e.hull_km2 == pytest.approx(100.0)
    assert e.eoo_km2 == pytest.approx(100.0)


def test_points_in_same_cell_count_once():
    xy = np.array([[100, 100], [500, 1900], [1999, 1], [2001, 1]])
    a = compute_aoo(xy, 2000, shifts=1)
    assert a.cells_fixed == 2 and a.area_fixed_km2 == 8


def test_grid_shift_never_increases_count():
    rng = np.random.default_rng(0)
    xy = rng.uniform(0, 50_000, (200, 2))
    a = compute_aoo(xy, 2000, shifts=4)
    assert a.cells_min <= a.cells_fixed


def test_shift_can_reduce_count():
    # two points either side of a cell edge at x = 2000 fit one shifted cell
    xy = np.array([[1990, 1000], [2010, 1000]])
    a = compute_aoo(xy, 2000, shifts=4)
    assert a.cells_fixed == 2 and a.cells_min == 1


def test_eoo_set_to_aoo_when_smaller():
    xy = np.array([[0, 0], [100, 0], [0, 100]])     # tiny triangle, 1 cell
    a = compute_aoo(xy, 2000, 1)
    e = compute_eoo(xy, a.area_min_km2)
    assert e.set_to_aoo and e.eoo_km2 == 4


def test_collinear_and_two_points():
    line = np.array([[0, 0], [1000, 1000], [5000, 5000]])
    assert compute_eoo(line, 12).eoo_km2 == 12 and compute_eoo(line, 12).hull_xy is None
    assert compute_eoo(np.array([[0, 0], [9000, 0]]), 8).eoo_km2 == 8


@pytest.mark.parametrize("value,limits,expected", [
    (99, B1_LIMITS, "CR"), (100, B1_LIMITS, "EN"), (19_999, B1_LIMITS, "VU"),
    (20_000, B1_LIMITS, "above VU threshold"), (8, B2_LIMITS, "CR"), (500, B2_LIMITS, "VU"),
])
def test_thresholds(value, limits, expected):
    assert b_category(value, limits) == expected


# ---- shared reference cases (the R tests check the same file) -----------------

from pathlib import Path

REF = json.loads((Path(__file__).resolve().parents[2] / "reference" / "core_cases.json").read_text())


@pytest.mark.parametrize("case", REF["cases"], ids=[c["name"] for c in REF["cases"]])
def test_reference_case(case):
    xy = np.array(case["xy"], float)
    exp = case["expected"]
    a = compute_aoo(xy, REF["cell_size_m"], REF["grid_shifts"])
    e = compute_eoo(xy, a.area_min_km2)
    assert (a.cells_fixed, a.cells_min) == (exp["cells_fixed"], exp["cells_min"])
    assert (a.shift_x_m, a.shift_y_m) == (exp["shift_x_m"], exp["shift_y_m"])
    assert a.area_min_km2 == exp["aoo_km2"]
    assert e.hull_km2 == pytest.approx(exp["hull_km2"], rel=1e-9, abs=1e-9)
    assert e.eoo_km2 == pytest.approx(exp["eoo_km2"], rel=1e-9, abs=1e-9)
    assert (e.hull_xy is not None) == exp["has_hull"]


@pytest.mark.parametrize("t", REF["thresholds"])
def test_reference_thresholds(t):
    limits = B1_LIMITS if t["subcriterion"] == "B1" else B2_LIMITS
    assert b_category(t["value_km2"], limits) == t["expected"]


# ---- projection --------------------------------------------------------------

def test_one_degree_box_area_at_equator():
    lon = np.array([110, 111, 111, 110]); lat = np.array([0, 0, 1, 1])
    p = EqualAreaProjector(*centre_of(lon, lat))
    e = compute_eoo(p.forward(lon, lat), 0)
    assert e.hull_km2 == pytest.approx(12_308, rel=0.01)   # WGS84 area of this box


def test_inverse_round_trip():
    lon = np.array([100.5, 101.2, 99.9]); lat = np.array([-3.1, 2.4, 0.0])
    p = EqualAreaProjector(100.5, -0.2)
    back = p.inverse(*p.forward(lon, lat).T)
    assert np.allclose(back, np.column_stack([lon, lat]), atol=1e-7)


def test_centre_across_antimeridian():
    lon0, _ = centre_of(np.array([179.5, -179.5]), np.array([0, 0]))
    assert abs(abs(lon0) - 180) < 1e-9


# ---- whole run ---------------------------------------------------------------

def test_pipeline_end_to_end(tmp_path):
    csv = tmp_path / "occ.csv"
    pd.DataFrame({
        "species": ["A"] * 5 + ["B"] * 3,
        "longitude": [110.0, 110.5, 110.2, 110.4, 0.0, 120.0, 120.0, 120.01],
        "latitude": [-1.0, -1.2, -0.8, -1.1, 0.0, 5.0, 5.0, 5.01],
        "year": [2000] * 8,
        "status": ["extant"] * 7 + ["introduced"],
    }).to_csv(csv, index=False)

    s = load_settings(None, input=[str(csv)], output_dir=str(tmp_path / "out"))
    res = run(s).set_index("species")

    assert res.loc["A", "n_records"] == 4          # (0, 0) removed
    assert res.loc["B", "n_records"] == 1          # duplicate and introduced removed
    assert res.loc["B", "eoo_km2"] == res.loc["B", "aoo_km2"] == 4
    removed = pd.read_csv(tmp_path / "out" / "records_removed.csv")
    assert set(removed["reason"]) == {"coordinates at (0, 0)", "duplicate coordinates", "excluded status"}
    meta = json.loads((tmp_path / "out" / "run_metadata.json").read_text())
    assert meta["n_species_assessed"] == 2 and len(meta["inputs"][0]["sha256"]) == 64
    gj = json.loads((tmp_path / "out" / "spatial" / "A.geojson").read_text())
    assert {f["properties"]["layer"] for f in gj["features"]} == {"point", "aoo_cell", "eoo_hull"}
    assert (tmp_path / "out" / "maps" / "A.png").exists()


# ---- maps and basemap --------------------------------------------------------

from eoo_aoo import outputs


def test_web_mercator_known_values():
    m = outputs.to_web_mercator(np.array([[0.0, 0.0], [180.0, 0.0]]))
    assert m[0] == pytest.approx([0, 0], abs=1e-6)
    assert m[1, 0] == pytest.approx(20037508.342789244)


def test_unknown_basemap_rejected():
    with pytest.raises(ValueError):
        load_settings(None, input=["x.csv"], basemap="googlemaps")


def _example_csv(tmp_path):
    csv = tmp_path / "occ.csv"
    pd.DataFrame({"species": ["A"] * 4, "longitude": [110.0, 110.5, 110.2, 110.4],
                  "latitude": [-1.0, -1.2, -0.8, -1.1]}).to_csv(csv, index=False)
    return csv


def test_basemap_failure_still_writes_map(tmp_path, monkeypatch):
    def offline(*a, **k):
        raise ConnectionError("no internet")
    monkeypatch.setattr(outputs, "_add_basemap", offline)
    s = load_settings(None, input=[str(_example_csv(tmp_path))], output_dir=str(tmp_path / "out"), basemap="osm")
    res = run(s)
    assert (tmp_path / "out" / "maps" / "A.png").exists()
    meta = json.loads((tmp_path / "out" / "run_metadata.json").read_text())
    assert meta["basemap"]["species_without_basemap"] == ["A"]
    assert res.loc[0, "aoo_cells"] == 4          # results are unaffected by the map


def test_basemap_success_path(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(outputs, "_add_basemap", lambda ax, b, z, c: calls.append((b, z)))
    s = load_settings(None, input=[str(_example_csv(tmp_path))], output_dir=str(tmp_path / "out"),
                      basemap="opentopomap", basemap_zoom=9)
    run(s)
    assert calls == [("opentopomap", 9)]
    meta = json.loads((tmp_path / "out" / "run_metadata.json").read_text())
    assert meta["basemap"]["name"] == "opentopomap" and meta["basemap"]["species_without_basemap"] == []
