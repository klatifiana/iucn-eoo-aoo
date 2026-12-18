"""Reading occurrence files and screening records."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .config import Settings


def list_input_files(inputs: list[str]) -> list[Path]:
    files: list[Path] = []
    for item in inputs:
        p = Path(item)
        if p.is_dir():
            files += sorted(p.glob("*.csv"))
        elif p.is_file():
            files.append(p)
        else:
            raise FileNotFoundError(f"Input not found: {item}")
    if not files:
        raise FileNotFoundError("No CSV files found in the inputs.")
    return files


def read_occurrences(s: Settings) -> pd.DataFrame:
    frames = []
    for f in list_input_files(s.input):
        d = pd.read_csv(f, low_memory=False)
        for col in (s.lon_col, s.lat_col):
            if col not in d.columns:
                raise KeyError(f"{f.name}: column '{col}' not found. Columns are: {list(d.columns)}")
        out = pd.DataFrame({
            "species": d[s.species_col].astype(str).str.strip() if s.species_col in d.columns else f.stem,
            "longitude": pd.to_numeric(d[s.lon_col], errors="coerce"),
            "latitude": pd.to_numeric(d[s.lat_col], errors="coerce"),
            "year": pd.to_numeric(d[s.year_col], errors="coerce") if s.year_col in d.columns else np.nan,
            "status": d[s.status_col].astype(str).str.strip().str.lower() if s.status_col in d.columns else "",
            "uncertainty_m": (pd.to_numeric(d[s.uncertainty_col], errors="coerce")
                              if s.uncertainty_col in d.columns else np.nan),
            "source_file": f.name,
            "source_row": np.arange(len(d)) + 2,   # row number as seen in a spreadsheet
        })
        frames.append(out)
    return pd.concat(frames, ignore_index=True)


def screen_records(df: pd.DataFrame, s: Settings) -> pd.DataFrame:
    """Add a 'reason' column: empty for records kept, otherwise the first problem found."""
    df = df.copy()
    reason = pd.Series("", index=df.index, dtype=object)

    def flag(mask, text):
        nonlocal reason
        reason = reason.where(~(mask & (reason == "")), text)

    lon, lat = df["longitude"], df["latitude"]
    flag(lon.isna() | lat.isna(), "missing or non-numeric coordinates")
    flag((lon.abs() > 180) | (lat.abs() > 90), "coordinates out of range")
    flag((lon == 0) & (lat == 0), "coordinates at (0, 0)")
    flag(df["species"].isin(["", "nan", "None"]), "no species name")
    excl = [x.lower() for x in s.exclude_status]
    flag(df["status"].isin(excl), "excluded status")
    if s.min_year is not None:
        flag(df["year"].notna() & (df["year"] < s.min_year), f"before {s.min_year}")
    if s.max_uncertainty_m is not None:
        flag(df["uncertainty_m"].notna() & (df["uncertainty_m"] > s.max_uncertainty_m),
             f"uncertainty over {s.max_uncertainty_m:g} m")

    ok = reason == ""
    dup = df[ok].duplicated(subset=["species", "longitude", "latitude"], keep="first")
    reason.loc[dup[dup].index] = "duplicate coordinates"
    df["reason"] = reason
    return df
