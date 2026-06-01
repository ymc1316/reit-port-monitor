from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd


def save_tables(db_path: str | Path, tables: dict[str, pd.DataFrame]) -> None:
    """Persist named DataFrames into a local DuckDB database."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(db_path)) as con:
        for name, frame in tables.items():
            con.execute(f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM frame")


def export_workbook(path: str | Path, tables: dict[str, pd.DataFrame]) -> Path:
    """Write an Excel workbook with one sheet per table."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, frame in tables.items():
            frame.to_excel(writer, sheet_name=name[:31], index=False)
    return path
