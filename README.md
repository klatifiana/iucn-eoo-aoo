# eoo-aoo

Calculates **extent of occurrence (EOO)** and **area of occupancy (AOO)** from species
occurrence records for IUCN Red List Criterion B. The same method is available three ways.
**Pick the one you prefer and run only that one.** Each works on its own and writes the full set of
outputs; you do not need the others installed.

| Version | Use it for | Entry point |
|---|---|---|
| **Python** | Batch runs from the command line | `python -m eoo_aoo run -c config.toml` |
| **R** | Batch runs in R workflows | `Rscript r/run_eoo_aoo.R run -c config.toml` |
| **Jupyter notebook** | Step-by-step checks of one species, then all species | `notebooks/eoo_aoo_walkthrough.ipynb` |

All three read the same `config.toml` and write the same output files with the same columns, so
whichever you choose gives the same results.

## Repository layout

```
iucn-eoo-aoo/
├── config.toml                    settings shared by all three versions
├── examples/
│   └── example_occurrences.csv    example records (two made-up species)
├── python/                        Python version
│   ├── pyproject.toml             package details and dependencies
│   ├── eoo_aoo/
│   │   ├── cli.py                 command line (python -m eoo_aoo ...)
│   │   ├── config.py              reads config.toml and command-line options
│   │   ├── data.py                reads the CSV files and screens records
│   │   ├── projection.py          equal-area projection centred on each species
│   │   ├── core.py                AOO, EOO and Criterion B thresholds
│   │   ├── pipeline.py            runs every species and writes the tables
│   │   └── outputs.py             maps, GeoJSON and GeoPackage files
│   └── tests/
│       └── test_eoo_aoo.py        Python tests
├── r/                             R version
│   ├── eoo_aoo.R                  all R functions, same steps as the Python files
│   ├── run_eoo_aoo.R              command line (Rscript r/run_eoo_aoo.R ...)
│   ├── install_packages.R         installs the R packages needed
│   └── tests/
│       └── test_eoo_aoo.R         R tests
├── notebooks/
│   └── eoo_aoo_walkthrough.ipynb  step-by-step walkthrough (uses the Python version)
├── reference/
│   └── core_cases.json            test cases both versions must pass
├── tools/
│   └── compare_results.py         optional: checks that two runs agree
├── .github/workflows/tests.yml    runs the Python and R tests on every push
├── CITATION.cff                   how to cite this tool
└── LICENSE                        MIT License
```

## Install

Install only the version you will use.

**Python** (3.11 or newer):

```bash
pip install -e "python[geo,maps,test]"
```

`geo` installs pyproj and geopandas; `maps` installs contextily for basemaps. Without pyproj, areas are measured on a sphere (well under 1%
different) and the results will not match R exactly, so install it for real assessments.

**R** (4.1 or newer; sf needs GDAL, GEOS and PROJ, which come with the binary packages on Windows
and macOS):

```bash
Rscript r/install_packages.R
```

This also installs maptiles and terra, which are needed only for basemaps.

For a locked package environment, run `renv::init()` and `renv::snapshot()` once and commit
`renv.lock`.

**Notebook:** install the Python version, plus `pip install jupyterlab`.

## Run

Run one of these. Each writes all outputs to the folder given with `-o` (or `output_dir` in
`config.toml`).

**Python only:**

```bash
python -m eoo_aoo run -c config.toml -o eoo_aoo_output
```

**R only:**

```bash
Rscript r/run_eoo_aoo.R run -c config.toml -o eoo_aoo_output
```

**Notebook only:** open `notebooks/eoo_aoo_walkthrough.ipynb` in JupyterLab and run the cells.

To make a fresh settings file, run `python -m eoo_aoo init-config config.toml`.

The Python and R command lines take the same options: `-i` (files or folders), `-o`, `--min-year`,
`--max-uncertainty-m`, `--target-crs`, `--basemap`, `--basemap-zoom`, `--no-maps`, `--no-spatial`.
Options override `config.toml`.

## Maps and basemaps

Every species gets a map (`maps/<species>.png`) showing the EOO hull, the occupied AOO cells and the
records, with EOO and AOO in the title. By default the map has no background.

Set `basemap` in `config.toml` (or use `--basemap`) to draw web map tiles underneath:

| `basemap` | Tiles |
|---|---|
| `none` | No background (default) |
| `osm` | OpenStreetMap |
| `opentopomap` | OpenTopoMap (terrain) |
| `esri_imagery` | Esri World Imagery (satellite) |
| `carto_light` | CARTO Positron (light grey) |

- Python uses contextily and R uses maptiles. Both use the same providers.
- Maps with a basemap are drawn in Web Mercator, the projection of the tiles. **EOO and AOO are always
  measured in the equal-area projection**, so the basemap never changes the results.
- The credit each provider requires (e.g. "© OpenStreetMap contributors") is printed on every map.
  Keep it when you use the maps in reports.
- Tiles are downloaded when maps are made, so this needs internet. They are cached in
  `basemap_cache_dir` (default `.tile_cache/`). If the download fails, the map is saved without a
  background and the run log says so.
- OpenStreetMap's public tile servers are not meant for heavy bulk downloads. For large batches, keep
  the cache, use a moderate `basemap_zoom`, or use a provider whose terms allow your volume.
- Tiles change over time. `run_metadata.json` records the provider, its credit, the zoom and the date
  the tiles were downloaded.

## Input

CSV files, or folders of CSV files, with one row per record:

| Column (default name) | Required | Notes |
|---|---|---|
| `longitude`, `latitude` | yes | Decimal degrees, WGS84 |
| `species` | no | If missing, the file name is used as the species |
| `year` | no | Used by `min_year` |
| `status` | no | Records with a status in `exclude_status` are removed |
| `uncertainty_m` | no | Used by `max_uncertainty_m` |

Column names can be changed in `config.toml`.

## Method

1. **Screening.** Records with missing or non-numeric coordinates, coordinates out of range or at
   (0, 0), no species name, an excluded status, a year before `min_year` or uncertainty above
   `max_uncertainty_m` are removed, in that order. Then duplicate coordinates within a species are
   removed. Each removed record keeps its file, row and reason.
2. **Projection.** Each species is projected to a Lambert azimuthal equal-area projection on the WGS84
   ellipsoid, centred on its records. Ranges crossing 180° are handled. You can set `target_crs`
   instead.
3. **AOO** = number of occupied 2 × 2 km cells × 4 km². The count is repeated for
   `grid_shifts` × `grid_shifts` grid origins. The lowest count is reported as AOO, and the unshifted
   count is kept for comparison.
4. **EOO** = area of the convex hull around the records, not clipped to land or habitat. If it is
   smaller than AOO, or there is no hull (fewer than 3 points, or all in a line), EOO is set to AOO.
5. **Thresholds.** B1: EOO < 100 / 5,000 / 20,000 km². B2: AOO < 10 / 500 / 2,000 km² (CR / EN / VU).

The B1/B2 columns show only the range thresholds met. Listing under Criterion B also needs two of
(a) severe fragmentation or few locations, (b) continuing decline, (c) extreme fluctuations. Assess
these from threat information.

## Outputs (in the output folder)

Running the example data (two species) creates this folder. The folder name comes from
`output_dir` in `config.toml`, or from `-o`.

```
eoo_aoo_output/
├── eoo_aoo_results.csv        main result: one row per species
├── records_used.csv           records that passed screening
├── records_removed.csv        records removed, with the reason
├── screening_summary.csv      records kept and removed, by reason
├── species_skipped.csv        only if a species was skipped or failed
├── run.log                    log of the run
├── run_metadata.json          settings, versions, input checksums, time
├── maps/
│   ├── Species_alpha.png
│   └── Species_beta.png
└── spatial/
    ├── Species_alpha.geojson
    ├── Species_alpha.gpkg
    ├── Species_beta.geojson
    └── Species_beta.gpkg
```

Each species gets its own map and spatial files. Spaces and symbols in the species name become `_`.
With `--no-maps` or `--no-spatial`, that folder is left empty. Running again into the same folder
overwrites the files.

| File | Contents |
|---|---|
| `eoo_aoo_results.csv` | One row per species: records, EOO, AOO (lowest and unshifted), cells, grid shift, B1/B2 category, year range, projection, notes |
| `records_used.csv`, `records_removed.csv` | Every record, with its source file, row and reason for removal |
| `screening_summary.csv` | Records kept and removed per reason |
| `species_skipped.csv` | Species below `min_records` or that failed (only if any) |
| `spatial/<species>.geojson` | Points, AOO cells and EOO hull in WGS84 |
| `spatial/<species>.gpkg` | The same layers in the equal-area projection (R always; Python with geopandas) |
| `maps/<species>.png` | Map: EOO hull, AOO cells, records, optional basemap |
| `run.log` | Log of the run |
| `run_metadata.json` | Version, implementation, PROJ version, settings, input file checksums, time |

## Reproducibility

- `reference/core_cases.json` holds fixed inputs and expected AOO, grid-shift and EOO values. The
  Python and R tests both check against it, so a change in either version that alters a result
  fails its tests.
- `tools/compare_results.py` (optional) compares two output folders, for example a Python run and
  an R run: cell counts, AOO, grid shifts, categories and screening counts must match exactly, and
  EOO must match to within rounding.
- `run_metadata.json` records everything needed to repeat a run, including a SHA-256 checksum of
  each input file.
- The GitHub Actions workflow runs both test suites and the notebook, and runs both versions on the
  example data, on every push.

## Tests

```bash
pytest python/tests
Rscript -e 'testthat::test_dir("r/tests")'
```

## Citation and licence

If you use this tool, please cite it:

> Latifiana, K. (2026). *eoo-aoo: EOO and AOO from species occurrence records for IUCN Red List
> Criterion B* (Version 1.0.0) [Computer software]. https://github.com/klatifiana/iucn-eoo-aoo

The citation details are in [`CITATION.cff`](CITATION.cff). On GitHub, the **Cite this
repository** button in the sidebar gives the same citation in APA and BibTeX formats.

This tool is released under the [MIT License](LICENSE).
