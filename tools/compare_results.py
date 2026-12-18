"""Check that two runs (e.g. Python and R on the same data and settings) agree.

    python tools/compare_results.py results_python results_r

Compares eoo_aoo_results.csv species by species, plus the record screening
counts. Cell counts, AOO, grid shifts and categories must match exactly; EOO
may differ by floating-point rounding only (default relative tolerance 1e-6).
Exits with status 1 if anything differs.
"""
from __future__ import annotations

import argparse
import numbers
import sys
from pathlib import Path

import pandas as pd

EXACT = ["n_records", "aoo_cells_unshifted", "aoo_unshifted_km2", "aoo_cells", "aoo_km2",
         "grid_shift_x_m", "grid_shift_y_m", "B1_eoo_category", "B2_aoo_category", "projection"]
CLOSE = ["eoo_hull_km2", "eoo_km2", "year_min", "year_max"]


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run_a")
    p.add_argument("run_b")
    p.add_argument("--rtol", type=float, default=1e-6)
    a = p.parse_args(argv)
    A, B = Path(a.run_a), Path(a.run_b)
    problems: list[str] = []

    ra = pd.read_csv(A / "eoo_aoo_results.csv").set_index("species")
    rb = pd.read_csv(B / "eoo_aoo_results.csv").set_index("species")
    only_a, only_b = sorted(set(ra.index) - set(rb.index)), sorted(set(rb.index) - set(ra.index))
    if only_a:
        problems.append(f"species only in {A}: {only_a}")
    if only_b:
        problems.append(f"species only in {B}: {only_b}")

    for sp in sorted(set(ra.index) & set(rb.index)):
        for col in EXACT:
            va, vb = ra.at[sp, col], rb.at[sp, col]
            same = (pd.isna(va) and pd.isna(vb)) or (
                float(va) == float(vb) if isinstance(va, numbers.Number) and isinstance(vb, numbers.Number) else str(va) == str(vb))
            if not same:
                problems.append(f"{sp}: {col} differs ({va!r} vs {vb!r})")
        for col in CLOSE:
            va, vb = ra.at[sp, col], rb.at[sp, col]
            if pd.isna(va) and pd.isna(vb):
                continue
            if pd.isna(va) or pd.isna(vb) or abs(va - vb) > a.rtol * max(abs(va), abs(vb), 1e-12) + 0.006:
                # 0.006 allows for the last digit of values rounded to 2 decimals
                problems.append(f"{sp}: {col} differs ({va} vs {vb})")

    sa = pd.read_csv(A / "screening_summary.csv").set_index("result")["records"].to_dict()
    sb = pd.read_csv(B / "screening_summary.csv").set_index("result")["records"].to_dict()
    if sa != sb:
        problems.append(f"screening counts differ: {sa} vs {sb}")

    n = len(set(ra.index) & set(rb.index))
    if problems:
        print(f"{len(problems)} difference(s) between {A} and {B}:")
        for x in problems:
            print("  -", x)
        return 1
    print(f"Runs agree: {n} species, screening counts identical.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
