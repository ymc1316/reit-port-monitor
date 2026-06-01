from __future__ import annotations

import pandas as pd


def load_ports(path_or_file) -> pd.DataFrame:
    """Load the static port database."""
    return pd.read_csv(path_or_file)


def load_projects(path_or_file) -> pd.DataFrame:
    """Load manually maintained port expansion and logistics projects."""
    df = pd.read_csv(path_or_file)
    for col in ["announced_date", "expected_completion_date"]:
        if col in df.columns:
            df[col] = pd.to_datetime(df[col], errors="coerce")
    for col in ["rail_related_boolean", "inland_port_related_boolean"]:
        if col in df.columns:
            df[col] = df[col].astype(str).str.lower().isin(["true", "1", "yes", "y"])
    return df


def load_monthly_teu(path_or_file) -> pd.DataFrame:
    """Load monthly TEU history."""
    df = pd.read_csv(path_or_file)
    df["month"] = pd.to_datetime(df["month"], errors="coerce")
    numeric_cols = ["total_teu", "loaded_import_teu", "loaded_export_teu", "empty_teu"]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    return df.dropna(subset=["port_id", "month"])
