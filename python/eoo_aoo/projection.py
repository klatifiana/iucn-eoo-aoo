"""Equal-area projection for measuring EOO and AOO.

Uses pyproj when it is installed (Lambert azimuthal equal-area on the WGS84
ellipsoid, or any CRS you give). Without pyproj it falls back to the same
projection on the authalic sphere, which differs from the ellipsoidal result by
well under 1% in area; the run log records which one was used.
"""
from __future__ import annotations

import numpy as np

try:
    from pyproj import CRS, Transformer
    HAS_PYPROJ = True
except ImportError:  # pragma: no cover - depends on environment
    HAS_PYPROJ = False

R_AUTHALIC = 6371007.181  # m, sphere with the same surface area as WGS84


def centre_of(lon: np.ndarray, lat: np.ndarray) -> tuple[float, float]:
    """Projection centre; handles ranges that cross the 180 degree meridian."""
    lon = np.asarray(lon, float)
    if lon.max() - lon.min() > 180:
        lon0 = np.mean(lon % 360)
        lon0 = lon0 - 360 if lon0 > 180 else lon0
    else:
        lon0 = float(np.mean(lon))
    return float(lon0), float(np.mean(lat))


class EqualAreaProjector:
    def __init__(self, lon0: float, lat0: float, target_crs: str | None = None):
        self.lon0, self.lat0 = lon0, lat0
        if target_crs is not None and not HAS_PYPROJ:
            raise ImportError("target_crs needs pyproj: pip install pyproj")
        if HAS_PYPROJ:
            if target_crs is None:
                self.crs = CRS.from_proj4(
                    f"+proj=laea +lat_0={lat0:.6f} +lon_0={lon0:.6f} +datum=WGS84 +units=m +no_defs")
            else:
                self.crs = CRS.from_user_input(target_crs)
                if self.crs.is_geographic:
                    raise ValueError(f"{target_crs} is geographic (degrees). Use an equal-area CRS in metres.")
            self._fwd = Transformer.from_crs(4326, self.crs, always_xy=True)
            self._inv = Transformer.from_crs(self.crs, 4326, always_xy=True)
            self.method = "pyproj"
            # same text as the R version writes, so results files can be compared
            self.description = (f"+proj=laea +lat_0={lat0:.6f} +lon_0={lon0:.6f} +datum=WGS84 +units=m +no_defs"
                                if target_crs is None else str(target_crs))
        else:
            self.crs = None
            self.method = "spherical LAEA (pyproj not installed)"
            self.description = (f"+proj=laea +lat_0={lat0:.6f} +lon_0={lon0:.6f} "
                                f"+R={R_AUTHALIC} +units=m (spherical)")

    def forward(self, lon, lat) -> np.ndarray:
        lon, lat = np.asarray(lon, float), np.asarray(lat, float)
        if HAS_PYPROJ:
            x, y = self._fwd.transform(lon, lat)
            return np.column_stack([x, y])
        lam, phi = np.radians(lon), np.radians(lat)
        lam0, phi0 = np.radians(self.lon0), np.radians(self.lat0)
        denom = 1 + np.sin(phi0) * np.sin(phi) + np.cos(phi0) * np.cos(phi) * np.cos(lam - lam0)
        k = np.sqrt(2 / denom)
        x = R_AUTHALIC * k * np.cos(phi) * np.sin(lam - lam0)
        y = R_AUTHALIC * k * (np.cos(phi0) * np.sin(phi) - np.sin(phi0) * np.cos(phi) * np.cos(lam - lam0))
        return np.column_stack([x, y])

    def inverse(self, x, y) -> np.ndarray:
        x, y = np.asarray(x, float), np.asarray(y, float)
        if HAS_PYPROJ:
            lon, lat = self._inv.transform(x, y)
            return np.column_stack([lon, lat])
        lam0, phi0 = np.radians(self.lon0), np.radians(self.lat0)
        rho = np.hypot(x, y)
        c = 2 * np.arcsin(np.clip(rho / (2 * R_AUTHALIC), -1, 1))
        with np.errstate(invalid="ignore", divide="ignore"):
            phi = np.arcsin(np.cos(c) * np.sin(phi0) + np.where(rho > 0, y * np.sin(c) * np.cos(phi0) / rho, 0))
            lam = lam0 + np.arctan2(x * np.sin(c), rho * np.cos(phi0) * np.cos(c) - y * np.sin(phi0) * np.sin(c))
        phi = np.where(rho == 0, phi0, phi)
        lam = np.where(rho == 0, lam0, lam)
        lon = (np.degrees(lam) + 180) % 360 - 180
        return np.column_stack([lon, np.degrees(phi)])
