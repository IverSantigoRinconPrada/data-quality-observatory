"""Drift detection: schema diff, null-rate delta, mean shift, PSI and TV."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .profiler import read_table

# Default severity thresholds.
PSI_FAIL, PSI_WARN = 0.25, 0.10
NULL_FAIL, NULL_WARN = 0.10, 0.05
MEAN_FAIL, MEAN_WARN = 20.0, 10.0  # percent
TV_FAIL, TV_WARN = 0.30, 0.15


def _as_frame(obj: Any) -> pd.DataFrame:
    if isinstance(obj, pd.DataFrame):
        return obj
    if isinstance(obj, (str, Path)):
        path = Path(obj)
        if path.exists():
            return read_table(path)
        raise FileNotFoundError(f"Dataset file not found: {path}")
    raise TypeError("expected a pandas DataFrame or a path to a .csv/.xlsx file")


def psi_numeric(baseline: Any, current: Any, buckets: int = 10) -> float:
    """Population Stability Index over baseline decile buckets (smoothed)."""
    base = pd.to_numeric(pd.Series(baseline), errors="coerce").dropna().to_numpy(dtype=float)
    cur = pd.to_numeric(pd.Series(current), errors="coerce").dropna().to_numpy(dtype=float)
    if len(base) == 0 or len(cur) == 0:
        return 0.0
    quantiles = np.linspace(0, 100, buckets + 1)
    edges = np.unique(np.percentile(base, quantiles))
    if len(edges) < 3:
        return 0.0
    edges = edges.astype(float)
    edges[0] = -np.inf
    edges[-1] = np.inf
    base_counts, _ = np.histogram(base, bins=edges)
    cur_counts, _ = np.histogram(cur, bins=edges)
    eps = 1e-4
    base_prop = np.clip(base_counts / max(len(base), 1), eps, None)
    cur_prop = np.clip(cur_counts / max(len(cur), 1), eps, None)
    # Renormalize after clipping so proportions stay comparable.
    base_prop = base_prop / base_prop.sum()
    cur_prop = cur_prop / cur_prop.sum()
    return float(np.sum((cur_prop - base_prop) * np.log(cur_prop / base_prop)))


def tv_distance(baseline: Any, current: Any) -> float:
    """Total-variation distance between two categorical distributions."""
    base = pd.Series(baseline).dropna()
    cur = pd.Series(current).dropna()
    if len(base) == 0 or len(cur) == 0:
        return 0.0
    base_prop = base.value_counts(normalize=True)
    cur_prop = cur.value_counts(normalize=True)
    keys = set(base_prop.index) | set(cur_prop.index)
    total = 0.0
    for key in keys:
        total += abs(float(base_prop.get(key, 0.0)) - float(cur_prop.get(key, 0.0)))
    return float(0.5 * total)


def _severity_for(col: dict) -> int:
    """0=PASS, 1=WARN, 2=FAIL for one column's metrics."""
    sev = 0
    if col.get("psi") is not None:
        if col["psi"] > PSI_FAIL:
            sev = max(sev, 2)
        elif col["psi"] > PSI_WARN:
            sev = max(sev, 1)
    if col.get("tv_distance") is not None:
        if col["tv_distance"] > TV_FAIL:
            sev = max(sev, 2)
        elif col["tv_distance"] > TV_WARN:
            sev = max(sev, 1)
    null_delta = abs(col.get("null_rate_delta") or 0.0)
    if null_delta > NULL_FAIL:
        sev = max(sev, 2)
    elif null_delta > NULL_WARN:
        sev = max(sev, 1)
    mean_shift = abs(col.get("mean_shift_pct") or 0.0)
    if mean_shift > MEAN_FAIL:
        sev = max(sev, 2)
    elif mean_shift > MEAN_WARN:
        sev = max(sev, 1)
    return sev


def compare_drift(baseline: Any, current: Any) -> dict:
    """Compare a baseline dataset against a current dataset.

    Accepts DataFrames or paths to .csv/.xlsx files. Returns schema diff,
    per-column metrics (null-rate delta, mean shift %, PSI for numeric
    columns, total-variation for categorical ones) and an overall
    PASS/WARN/FAIL verdict.
    """
    base_df = _as_frame(baseline)
    cur_df = _as_frame(current)

    base_cols = [str(c) for c in base_df.columns]
    cur_cols = [str(c) for c in cur_df.columns]
    added = [c for c in cur_cols if c not in base_cols]
    dropped = [c for c in base_cols if c not in cur_cols]
    common = [c for c in base_cols if c in cur_cols]
    type_changed: dict[str, dict] = {}
    for col in common:
        b_type, c_type = str(base_df[col].dtype), str(cur_df[col].dtype)
        if b_type != c_type:
            type_changed[col] = {"baseline": b_type, "current": c_type}

    columns: dict[str, dict] = {}
    max_sev = 0
    for col in common:
        b_series, c_series = base_df[col], cur_df[col]
        b_null = float(b_series.isna().mean()) if len(b_series) else 0.0
        c_null = float(c_series.isna().mean()) if len(c_series) else 0.0

        b_num = pd.to_numeric(b_series, errors="coerce")
        c_num = pd.to_numeric(c_series, errors="coerce")
        is_numeric = b_series.dtype.kind in "biufc" and c_series.dtype.kind in "biufc"
        b_mean = float(b_num.mean()) if b_num.notna().any() else None
        c_mean = float(c_num.mean()) if c_num.notna().any() else None
        if is_numeric and b_mean is not None and c_mean is not None:
            if b_mean == 0:
                mean_shift = 0.0 if c_mean == 0 else 100.0
            else:
                mean_shift = float((c_mean - b_mean) / abs(b_mean) * 100.0)
            psi: float | None = psi_numeric(b_series, c_series)
            tv: float | None = None
        else:
            mean_shift = None
            psi = None
            tv = tv_distance(b_series, c_series)

        entry = {
            "null_rate_baseline": b_null,
            "null_rate_current": c_null,
            "null_rate_delta": float(c_null - b_null),
            "mean_baseline": b_mean if is_numeric else None,
            "mean_current": c_mean if is_numeric else None,
            "mean_shift_pct": mean_shift,
            "psi": psi,
            "tv_distance": tv,
            "is_numeric": bool(is_numeric),
        }
        columns[col] = entry
        max_sev = max(max_sev, _severity_for(entry))

    # Schema severity: dropped/type-changed break the contract (FAIL),
    # purely additive columns only warn.
    if dropped or type_changed:
        max_sev = max(max_sev, 2)
    elif added:
        max_sev = max(max_sev, 1)

    verdict = {0: "PASS", 1: "WARN", 2: "FAIL"}[max_sev]
    drifted = [c for c, e in columns.items() if _severity_for(e) == 2]
    return {
        "schema": {
            "added_columns": added,
            "dropped_columns": dropped,
            "type_changed_columns": type_changed,
            "common_columns": common,
        },
        "columns": columns,
        "verdict": verdict,
        "summary": {
            "baseline_rows": int(len(base_df)),
            "current_rows": int(len(cur_df)),
            "added_columns": added,
            "dropped_columns": dropped,
            "type_changed_columns": type_changed,
            "fail_columns": drifted,
            "thresholds": {
                "psi_fail": PSI_FAIL, "psi_warn": PSI_WARN,
                "null_delta_fail": NULL_FAIL, "null_delta_warn": NULL_WARN,
                "mean_shift_pct_fail": MEAN_FAIL, "mean_shift_pct_warn": MEAN_WARN,
                "tv_fail": TV_FAIL, "tv_warn": TV_WARN,
            },
        },
    }
