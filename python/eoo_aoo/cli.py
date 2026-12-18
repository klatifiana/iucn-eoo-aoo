"""Command line: python -m eoo_aoo <command> ..."""
from __future__ import annotations

import argparse
import logging
import sys

from .config import load_settings, write_example_config


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="eoo-aoo",
                                description="EOO and AOO from occurrence records (IUCN Criterion B).")
    sub = p.add_subparsers(dest="command", required=True)

    r = sub.add_parser("run", help="run an assessment")
    r.add_argument("-c", "--config", help="TOML settings file")
    r.add_argument("-i", "--input", nargs="+", help="CSV files or folders (overrides config)")
    r.add_argument("-o", "--output-dir", help="output folder (overrides config)")
    r.add_argument("--min-year", type=int)
    r.add_argument("--max-uncertainty-m", type=float)
    r.add_argument("--target-crs", help='equal-area CRS, e.g. "EPSG:6933"')
    r.add_argument("--basemap", choices=["none", "osm", "opentopomap", "esri_imagery", "carto_light"],
                   help="map background (needs internet)")
    r.add_argument("--basemap-zoom", type=int, help="tile zoom level (default: automatic)")
    r.add_argument("--no-maps", action="store_true")
    r.add_argument("--no-spatial", action="store_true")

    i = sub.add_parser("init-config", help="write an example settings file")
    i.add_argument("path", nargs="?", default="config.toml")

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    if a.command == "init-config":
        write_example_config(a.path)
        print(f"Wrote {a.path}. Edit it, then: python -m eoo_aoo run -c {a.path}")
        return 0

    from .pipeline import run
    s = load_settings(
        a.config, input=a.input, output_dir=a.output_dir, min_year=a.min_year,
        max_uncertainty_m=a.max_uncertainty_m, target_crs=a.target_crs,
        basemap=a.basemap, basemap_zoom=a.basemap_zoom,
        write_maps=False if a.no_maps else None, write_spatial=False if a.no_spatial else None)
    results = run(s)
    if len(results):
        cols = ["species", "n_records", "eoo_km2", "aoo_km2", "B1_eoo_category", "B2_aoo_category"]
        print("\n" + results[cols].to_string(index=False))
    print(f"\nOutputs in {s.output_dir}. B1/B2 show range thresholds only: Criterion B also needs "
          "two of (a) locations/fragmentation, (b) continuing decline, (c) extreme fluctuations.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
