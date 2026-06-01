from __future__ import annotations

from pathlib import Path
import re

import pandas as pd

from src.geocode import MARKET_COORDS

PROPERTY_COLUMNS = [
    "property_id",
    "reit",
    "property_name",
    "address",
    "city",
    "state",
    "zip",
    "latitude",
    "longitude",
    "square_feet",
    "property_type",
    "clear_height",
    "year_built",
    "tenant",
    "lease_expiration",
    "market",
    "submarket",
]

PRIMARY_REITS = ["PLD", "REXR", "EGP", "TRNO", "FR", "STAG", "LXP"]
MARKET_EXPOSURE_REIT_TOTAL_SQFT = 100_000_000


def _normalize_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize common source column variants to the property schema."""
    rename_map = {}
    for col in df.columns:
        normalized = str(col).strip().lower().replace(" ", "_")
        if normalized in PROPERTY_COLUMNS:
            rename_map[col] = normalized
    return df.rename(columns=rename_map)


def _parse_percent(value) -> float:
    """Parse Excel percentages, percent strings, and numeric shares."""
    if pd.isna(value):
        return 0.0
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return 0.0
        if cleaned.endswith("%"):
            cleaned = cleaned[:-1]
            return float(cleaned) / 100
        return float(cleaned)
    number = float(value)
    return number / 100 if number > 1 else number


def _slug(value: str) -> str:
    """Create a compact stable identifier fragment."""
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")


def _looks_like_market_exposure(df: pd.DataFrame) -> bool:
    """Detect the supplied Market x REIT exposure matrix format."""
    cols = {str(col).strip() for col in df.columns}
    return "Market" in cols and bool(cols.intersection(PRIMARY_REITS))


def _market_exposure_to_properties(df: pd.DataFrame) -> pd.DataFrame:
    """Convert a market exposure matrix into proxy property records.

    The source workbook provides each REIT's portfolio percentage by market,
    not individual asset locations. For the MVP, each non-zero REIT-market
    exposure becomes one proxy property located at the market centroid. Square
    footage uses a common indexed portfolio base so downstream exposure scores
    preserve the workbook percentages without implying actual owned square feet.
    """
    records = []
    market_col = "Market"
    usable_reits = [reit for reit in PRIMARY_REITS if reit in df.columns]
    skip_markets = {
        "Coastal",
        "Major Non-Coastal",
        "Other Top 50 - Midwest",
        "Other Top 50 - Sun Belt",
        "Other Top 50 - West",
        "Other Top 50 U.S. Markets",
        "Tertiary US Markets",
        "Continental Europe",
        "United Kingdom",
        "Canada",
        "Mexico",
        "Japan",
        "Other International",
        "International",
        "Total",
    }

    for _, row in df.iterrows():
        market = str(row.get(market_col, "")).strip()
        if not market or market in skip_markets or market not in MARKET_COORDS:
            continue
        lat, lon = MARKET_COORDS[market]
        for reit in usable_reits:
            exposure = _parse_percent(row.get(reit))
            if exposure <= 0:
                continue
            sqft = exposure * MARKET_EXPOSURE_REIT_TOTAL_SQFT
            records.append(
                {
                    "property_id": f"{reit}-{_slug(market)}-proxy",
                    "reit": reit,
                    "property_name": f"{reit} {market} exposure proxy",
                    "address": pd.NA,
                    "city": pd.NA,
                    "state": pd.NA,
                    "zip": pd.NA,
                    "latitude": lat,
                    "longitude": lon,
                    "square_feet": sqft,
                    "property_type": "Market exposure proxy",
                    "clear_height": pd.NA,
                    "year_built": pd.NA,
                    "tenant": pd.NA,
                    "lease_expiration": pd.NA,
                    "market": market,
                    "submarket": market,
                }
            )

    return pd.DataFrame(records, columns=PROPERTY_COLUMNS)


def load_properties(path_or_file) -> pd.DataFrame:
    """Load properties from CSV, XLSX, or JSON and normalize expected columns."""
    name = getattr(path_or_file, "name", str(path_or_file))
    suffix = Path(name).suffix.lower()
    if suffix == ".csv":
        df = pd.read_csv(path_or_file)
    elif suffix in {".xlsx", ".xls"}:
        df = pd.read_excel(path_or_file)
    elif suffix == ".json":
        df = pd.read_json(path_or_file)
    else:
        raise ValueError("Property input must be CSV, XLSX, XLS, or JSON.")

    df.columns = [str(col).strip() for col in df.columns]
    if _looks_like_market_exposure(df):
        return _market_exposure_to_properties(df)

    df = _normalize_columns(df)
    for col in PROPERTY_COLUMNS:
        if col not in df.columns:
            df[col] = pd.NA
    return df[PROPERTY_COLUMNS]


def validate_properties(properties: pd.DataFrame) -> list[str]:
    """Return validation warnings for common property data issues."""
    warnings: list[str] = []
    if properties["property_id"].isna().any():
        warnings.append("Some properties are missing property_id.")
    dupes = properties["property_id"].dropna().duplicated()
    if dupes.any():
        warnings.append(f"{int(dupes.sum())} duplicate property_id values found.")
    if properties["square_feet"].isna().any():
        warnings.append("Some properties are missing square_feet.")
    if properties[["latitude", "longitude"]].isna().any(axis=1).any():
        warnings.append("Some properties are missing latitude/longitude; cached market fallback geocoding will be attempted.")
    parsed_dates = pd.to_datetime(properties["lease_expiration"], errors="coerce")
    bad_dates = properties["lease_expiration"].notna() & parsed_dates.isna()
    if bad_dates.any():
        warnings.append(f"{int(bad_dates.sum())} invalid lease_expiration dates found.")
    return warnings
