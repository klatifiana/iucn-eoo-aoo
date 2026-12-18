"""Run settings, loaded from a TOML file and/or command-line overrides."""
from __future__ import annotations

import tomllib
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path


@dataclass
class Settings:
    # Inputs: CSV files and/or folders of CSV files
    input: list[str] = field(default_factory=list)
    output_dir: str = "eoo_aoo_output"

    # Column names in the input
    lon_col: str = "longitude"
    lat_col: str = "latitude"
    species_col: str = "species"       # if absent from a file, the file name is used as the species
    year_col: str = "year"
    status_col: str = "status"
    uncertainty_col: str = "uncertainty_m"

    # Record filters (leave unset in TOML to switch off)
    min_year: int | None = None
    max_uncertainty_m: float | None = None
    exclude_status: list[str] = field(
        default_factory=lambda: ["introduced", "vagrant", "extinct", "possibly_extinct"])
    min_records: int = 1                # species with fewer clean records are skipped

    # Method
    cell_size_m: float = 2000.0         # IUCN reference AOO cell: 2 x 2 km
    grid_shifts: int = 4                # n x n grid origins tried; minimum count reported
    target_crs: str | None = None       # None = LAEA centred on each species; or e.g. "EPSG:6933"

    # Outputs
    write_maps: bool = True
    write_spatial: bool = True
    basemap: str = "none"               # "none", "osm", "opentopomap", "esri_imagery", "carto_light"
    basemap_zoom: int | None = None     # None = chosen from the map extent
    basemap_cache_dir: str = ".tile_cache"

    def validate(self) -> None:
        if not self.input:
            raise ValueError("No input given. Set 'input' in the config or use --input.")
        if self.cell_size_m <= 0:
            raise ValueError("cell_size_m must be positive.")
        if self.grid_shifts < 1:
            raise ValueError("grid_shifts must be at least 1.")
        allowed = ["none", "osm", "opentopomap", "esri_imagery", "carto_light"]
        if self.basemap not in allowed:
            raise ValueError(f"basemap must be one of {allowed}, not '{self.basemap}'.")
        if self.cell_size_m != 2000:
            print(f"Note: cell_size_m = {self.cell_size_m}. IUCN Criterion B uses 2000 m; "
                  "other sizes give AOO values that cannot be compared with the thresholds.")

    def to_dict(self) -> dict:
        return asdict(self)


def load_settings(config_path: str | None = None, **overrides) -> Settings:
    data: dict = {}
    if config_path:
        with open(config_path, "rb") as f:
            data = tomllib.load(f)
    known = {f.name for f in fields(Settings)}
    unknown = set(data) - known
    if unknown:
        raise ValueError(f"Unknown setting(s) in {config_path}: {', '.join(sorted(unknown))}")
    data.update({k: v for k, v in overrides.items() if v is not None})
    if isinstance(data.get("input"), str):
        data["input"] = [data["input"]]
    s = Settings(**data)
    s.validate()
    return s


EXAMPLE_CONFIG = """\
# EOO / AOO run settings. Paths are relative to where you run the command.

input = ["examples/example_occurrences.csv"]   # files and/or folders of CSVs
output_dir = "eoo_aoo_output"

# Column names in your files
lon_col = "longitude"
lat_col = "latitude"
species_col = "species"        # if a file has no such column, its file name is the species
year_col = "year"
status_col = "status"
uncertainty_col = "uncertainty_m"

# Record filters: delete a line to switch the filter off
# min_year = 1990
# max_uncertainty_m = 2000
exclude_status = ["introduced", "vagrant", "extinct", "possibly_extinct"]
min_records = 1

# Method
cell_size_m = 2000             # IUCN reference scale, do not change for Criterion B
grid_shifts = 4                # 4 x 4 grid origins tried
# target_crs = "EPSG:6933"     # default: equal-area projection centred on each species

# Outputs
write_maps = true
write_spatial = true

# Map background. Needs internet when maps are made; tiles are cached in basemap_cache_dir.
# "none" (default), "osm", "opentopomap", "esri_imagery", "carto_light"
# The credit each provider requires (e.g. "(C) OpenStreetMap contributors") is printed on every map.
basemap = "none"
# basemap_zoom = 10            # default: chosen from the map extent
basemap_cache_dir = ".tile_cache"
"""


def write_example_config(path: str | Path) -> None:
    Path(path).write_text(EXAMPLE_CONFIG)
