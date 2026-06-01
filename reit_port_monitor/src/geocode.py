from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

MARKET_COORDS = {
    "Baltimore / D.C.": (39.1774, -76.6684),
    "Bay Area": (37.7749, -122.4194),
    "Boston": (42.3601, -71.0589),
    "New York / New Jersey": (40.7357, -74.1724),
    "Seattle": (47.6062, -122.3321),
    "Southern California": (33.7701, -118.1937),
    "South Florida": (25.7617, -80.1918),
    "Coastal": (34.0522, -118.2437),
    "Atlanta": (33.7490, -84.3880),
    "Chicago": (41.8781, -87.6298),
    "Dallas": (32.7767, -96.7970),
    "Houston": (29.7604, -95.3698),
    "Nashville": (36.1627, -86.7816),
    "Pennsylvania": (40.6023, -75.4714),
    "Phoenix": (33.4484, -112.0740),
    "Reno": (39.5296, -119.8138),
    "Savannah": (32.0809, -81.0912),
}


def load_cache(cache_path: str | Path) -> dict[str, tuple[float, float]]:
    """Load cached geocoding results."""
    path = Path(cache_path)
    if not path.exists():
        return {}
    raw = json.loads(path.read_text())
    return {key: tuple(value) for key, value in raw.items()}


def save_cache(cache_path: str | Path, cache: dict[str, tuple[float, float]]) -> None:
    """Save cached geocoding results."""
    path = Path(cache_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cache, indent=2, sort_keys=True))


def fill_missing_coordinates(properties: pd.DataFrame, cache_path: str | Path) -> pd.DataFrame:
    """Fill missing coordinates from cache or market-level fallback coordinates."""
    cache = load_cache(cache_path)
    out = properties.copy()
    for idx, row in out.iterrows():
        if pd.notna(row.get("latitude")) and pd.notna(row.get("longitude")):
            continue
        key = " | ".join(str(row.get(col, "")).strip() for col in ["address", "city", "state", "zip"])
        market = row.get("market")
        coords = cache.get(key) or MARKET_COORDS.get(market)
        if coords:
            out.at[idx, "latitude"] = coords[0]
            out.at[idx, "longitude"] = coords[1]
            cache[key] = coords
    save_cache(cache_path, cache)
    return out
