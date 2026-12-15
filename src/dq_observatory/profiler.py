"""Dataset profiler: per-column dtype / nulls / distinct / range / top values."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd


def _jsonable(value: Any) -> Any:
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(value, (int,)):
        return int(value)
    if isinstance(value, float):
        return float(value)
    # numpy scalars expose .item()
    if hasattr(value, "item"):
        try:
            item = value.item()
            return item if isinstance(item, (int, float, str)) else str(item)
        except (TypeError, ValueError):
            pass
    return str(value) if not isinstance(value, str) else value


def read_table(path: str | Path) -> pd.DataFrame:
    """Read a CSV or XLSX file into a DataFrame."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in {".xlsx", ".xls"}:
        return pd.read_excel(path)
    if suffix == ".csv":
        return pd.read_csv(path)
    raise ValueError(f"Unsupported file type '{suffix}' for {path} (expected .csv/.xlsx)")


def profile_dataframe(df: pd.DataFrame) -> dict:
    """Profile every column of ``df``.

    Returns ``{"rows": int, "columns": int, "column_profiles": {col: {...}}}``
    where each column entry has dtype, null_rate, null_count, distinct_count,
    min, max, mean (numeric only, else None) and top_values (up to 5).
    The result is JSON-serializable.
    """
    rows = int(len(df))
    profiles: dict[str, dict] = {}
    for col in df.columns:
        series = df[col]
        null_count = int(series.isna().sum())
        null_rate = float(null_count / rows) if rows else 0.0
        numeric = pd.to_numeric(series, errors="coerce")
        is_numeric = numeric.notna().sum() > 0 and series.dtype.kind in "biufc"
        # pandas may infer numeric for object columns of numbers; only treat
        # genuinely numeric dtypes as numeric for min/max/mean reporting.
        if is_numeric:
            col_min = _jsonable(numeric.min())
            col_max = _jsonable(numeric.max())
            col_mean = _jsonable(numeric.mean())
        else:
            col_min = col_max = col_mean = None
        top: list[dict] = []
        try:
            counts = series.dropna().value_counts().head(5)
            for value, count in counts.items():
                top.append({"value": _jsonable(value), "count": int(count)})
        except (TypeError, ValueError):
            # e.g. unhashable cell values cannot be counted; report no tops
            # rather than crashing the whole profile.
            top = []
        profiles[str(col)] = {
            "dtype": str(series.dtype),
            "null_rate": null_rate,
            "null_count": null_count,
            "distinct_count": int(series.nunique(dropna=True)),
            "min": col_min,
            "max": col_max,
            "mean": col_mean,
            "top_values": top,
        }
    return {"rows": rows, "columns": int(len(df.columns)), "column_profiles": profiles}
