"""JSON-config-driven expectation suites.

Suite format (``suite_2026.json``)::

    {
      "suite_name": "sales_2026",
      "min_rows": 100,
      "columns": {
        "order_id": {"not_null_max_rate": 0.0, "unique": true},
        "email": {"not_null_max_rate": 0.05, "regex_match_rate_min": 0.95,
                  "regex": "^[^@\\\\s]+@[^@\\\\s]+\\\\.[^@\\\\s]+$"},
        "amount": {"numeric_range": [0, 100000], "not_null_max_rate": 0.01},
        "status": {"allowed_values": ["paid", "pending", "refunded"]}
      }
    }

Supported column rules: ``not_null_max_rate``, ``unique``,
``regex_match_rate_min`` (pattern from ``regex``/``pattern``),
``numeric_range`` (``[min, max]``) and ``allowed_values``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd


def load_suite(path: str | Path) -> dict:
    """Load and minimally validate a suite JSON file.

    Raises a clear ``FileNotFoundError`` for a missing file and a clear
    ``ValueError`` (naming the file) for malformed JSON or a JSON document
    that is not an object with a ``columns`` object.
    """
    suite_path = Path(path)
    if not suite_path.is_file():
        raise FileNotFoundError(f"Suite file not found: {suite_path}")
    try:
        data = json.loads(suite_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed suite JSON in {suite_path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("columns"), dict):
        raise ValueError(f"Suite {suite_path} must contain a 'columns' object")
    return data


def _check(check: str, column: str | None, passed: bool, measured: Any,
           threshold: Any, message: str) -> dict:
    return {
        "check": check,
        "column": column,
        "status": "PASS" if passed else "FAIL",
        "passed": bool(passed),
        "measured": measured,
        "threshold": threshold,
        "message": message,
    }


def run_suite(df: pd.DataFrame, config: dict) -> dict:
    """Run an expectation suite ``config`` against ``df``.

    Returns ``{suite_name, total, passed, failed, verdict, checks}`` with one
    check entry per rule, each carrying its measured value.
    """
    checks: list[dict] = []
    suite_name = str(config.get("suite_name", "suite_2026"))

    min_rows = config.get("min_rows")
    if min_rows is not None:
        measured_rows = int(len(df))
        checks.append(_check(
            "min_rows", None, measured_rows >= int(min_rows), measured_rows,
            int(min_rows),
            f"rows={measured_rows} vs min_rows={min_rows}",
        ))

    columns_cfg: dict = config.get("columns", {}) or {}
    for column, rules in columns_cfg.items():
        rules = rules or {}
        present = column in df.columns
        series = df[column] if present else pd.Series(dtype=object)

        if "not_null_max_rate" in rules:
            threshold = float(rules["not_null_max_rate"])
            if not present:
                checks.append(_check("not_null_max_rate", column, False, None,
                                     threshold, f"column '{column}' is missing"))
            else:
                rate = float(series.isna().mean()) if len(series) else 0.0
                checks.append(_check(
                    "not_null_max_rate", column, rate <= threshold, rate, threshold,
                    f"null_rate={rate:.4f} vs max {threshold}",
                ))

        if rules.get("unique"):
            if not present:
                checks.append(_check("unique", column, False, None, 0,
                                     f"column '{column}' is missing"))
            else:
                non_null = series.dropna()
                duplicates = int(len(non_null) - non_null.nunique())
                checks.append(_check(
                    "unique", column, duplicates == 0, duplicates, 0,
                    f"duplicate_values={duplicates} vs max 0",
                ))

        if "regex_match_rate_min" in rules:
            threshold = float(rules["regex_match_rate_min"])
            pattern = rules.get("regex") or rules.get("pattern") or ".*"
            if not present:
                checks.append(_check("regex_match_rate_min", column, False, None,
                                     threshold, f"column '{column}' is missing"))
            else:
                non_null = series.dropna().astype(str)
                if len(non_null) == 0:
                    rate = 0.0
                else:
                    rate = float(non_null.str.match(pattern).mean())
                checks.append(_check(
                    "regex_match_rate_min", column, rate >= threshold, rate, threshold,
                    f"match_rate={rate:.4f} vs min {threshold} (pattern={pattern})",
                ))

        if "numeric_range" in rules:
            bounds = rules["numeric_range"]
            lo, hi = float(bounds[0]), float(bounds[1])
            threshold = f"[{lo}, {hi}]"
            if not present:
                checks.append(_check("numeric_range", column, False, None,
                                     threshold, f"column '{column}' is missing"))
            else:
                numeric = pd.to_numeric(series, errors="coerce")
                non_null = numeric.dropna()
                if len(non_null) == 0:
                    rate = 0.0
                else:
                    rate = float(((non_null < lo) | (non_null > hi)).mean())
                checks.append(_check(
                    "numeric_range", column, rate == 0.0, rate, threshold,
                    f"out_of_range_rate={rate:.4f} vs allowed range {threshold}",
                ))

        if "allowed_values" in rules:
            allowed = list(rules["allowed_values"])
            if not present:
                checks.append(_check("allowed_values", column, False, None,
                                     0.0, f"column '{column}' is missing"))
            else:
                non_null = series.dropna()
                if len(non_null) == 0:
                    rate = 0.0
                else:
                    rate = float((~non_null.isin(allowed)).mean())
                checks.append(_check(
                    "allowed_values", column, rate == 0.0, rate, 0.0,
                    f"invalid_rate={rate:.4f} vs max 0.0 (allowed={allowed})",
                ))

    passed = sum(1 for c in checks if c["passed"])
    failed = len(checks) - passed
    return {
        "suite_name": suite_name,
        "total": len(checks),
        "passed": passed,
        "failed": failed,
        "verdict": "PASS" if failed == 0 else "FAIL",
        "checks": checks,
    }
