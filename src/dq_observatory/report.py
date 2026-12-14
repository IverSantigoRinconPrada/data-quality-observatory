"""Formatted Excel report: Summary / Expectation_Checks / Profile / Drift / Lineage."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

_HEADER_FILL = PatternFill("solid", fgColor="1F4E79")
_HEADER_FONT = Font(bold=True, color="FFFFFF")
_TITLE_FONT = Font(bold=True, size=14, color="1F4E79")
_PASS_FILL = PatternFill("solid", fgColor="C6EFCE")
_FAIL_FILL = PatternFill("solid", fgColor="FFC7CE")


def _style_header(ws, row: int, ncols: int) -> None:
    for col in range(1, ncols + 1):
        cell = ws.cell(row=row, column=col)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", wrap_text=True)


def _autowidth(ws, widths: dict[str, int] | None = None) -> None:
    for col_cells in ws.columns:
        letter = get_column_letter(col_cells[0].column)
        if widths and letter in widths:
            ws.column_dimensions[letter].width = widths[letter]
            continue
        max_len = 0
        for cell in col_cells:
            if cell.value is not None:
                max_len = max(max_len, len(str(cell.value)))
        ws.column_dimensions[letter].width = min(max(max_len + 2, 10), 60)


def _write_table(ws, headers: list[str], rows: list[list[Any]]) -> None:
    ws.append(headers)
    _style_header(ws, 1, len(headers))
    for row in rows:
        ws.append(row)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def write_report(output_path: str | Path, *, summary: dict | None = None,
                 checks: list[dict] | None = None, profile: dict | None = None,
                 drift: dict | None = None, lineage: dict | None = None) -> Path:
    """Write the formatted observatory workbook and return its path."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    summary = summary or {}
    checks = checks or []
    profile = profile or {}
    drift = drift or {}
    lineage = lineage or {"edges": []}

    wb = Workbook()

    # --- Summary ---------------------------------------------------------
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = "Data Quality Observatory — Run Summary"
    ws["A1"].font = _TITLE_FONT
    ws.append([])
    ws.append(["Metric", "Value"])
    _style_header(ws, 3, 2)
    for key, value in summary.items():
        rendered = json.dumps(value, default=str) if isinstance(value, (dict, list)) else value
        ws.append([str(key), rendered])
    if not summary:
        ws.append(["(no summary)", ""])
    ws.freeze_panes = "A4"
    _autowidth(ws, {"A": 28, "B": 80})

    # --- Expectation_Checks ---------------------------------------------
    ws2 = wb.create_sheet("Expectation_Checks")
    headers = ["check", "column", "status", "measured", "threshold", "message"]
    rows = [[c.get("check"), c.get("column"), c.get("status"), c.get("measured"),
             c.get("threshold"), c.get("message")] for c in checks]
    _write_table(ws2, headers, rows)
    for row in range(2, 2 + len(rows)):
        status = str(ws2.cell(row=row, column=3).value or "")
        if status == "PASS":
            ws2.cell(row=row, column=3).fill = _PASS_FILL
        elif status == "FAIL":
            ws2.cell(row=row, column=3).fill = _FAIL_FILL
    _autowidth(ws2)

    # --- Profile ----------------------------------------------------------
    ws3 = wb.create_sheet("Profile")
    headers = ["column", "dtype", "null_rate", "null_count", "distinct_count",
               "min", "max", "mean", "top_values"]
    rows = []
    for col, prof in (profile.get("column_profiles") or {}).items():
        top = "; ".join(f"{t.get('value')} ({t.get('count')})"
                        for t in prof.get("top_values") or [])
        rows.append([col, prof.get("dtype"), prof.get("null_rate"), prof.get("null_count"),
                     prof.get("distinct_count"), prof.get("min"), prof.get("max"),
                     prof.get("mean"), top])
    meta_row = [f"rows={profile.get('rows')}", f"columns={profile.get('columns')}"]
    ws3.append(meta_row)
    ws3.append([])
    header_row = ws3.max_row + 1
    ws3.append(headers)
    _style_header(ws3, header_row, len(headers))
    for row in rows:
        ws3.append(row)
    ws3.freeze_panes = f"A{header_row + 1}"
    _autowidth(ws3)

    # --- Drift ------------------------------------------------------------
    ws4 = wb.create_sheet("Drift")
    schema = drift.get("schema") or {}
    ws4["A1"] = "Data Quality Observatory — Drift"
    ws4["A1"].font = _TITLE_FONT
    ws4.append([])
    ws4.append(["verdict", drift.get("verdict", "")])
    ws4.append(["added_columns", ", ".join(schema.get("added_columns") or [])])
    ws4.append(["dropped_columns", ", ".join(schema.get("dropped_columns") or [])])
    ws4.append(["type_changed_columns",
                json.dumps(schema.get("type_changed_columns") or {}, default=str)])
    ws4.append([])
    headers = ["column", "null_rate_baseline", "null_rate_current", "null_rate_delta",
               "mean_baseline", "mean_current", "mean_shift_pct", "psi", "tv_distance"]
    start = ws4.max_row + 1
    ws4.append(headers)
    _style_header(ws4, start, len(headers))
    for col, metrics in (drift.get("columns") or {}).items():
        ws4.append([col, metrics.get("null_rate_baseline"), metrics.get("null_rate_current"),
                    metrics.get("null_rate_delta"), metrics.get("mean_baseline"),
                    metrics.get("mean_current"), metrics.get("mean_shift_pct"),
                    metrics.get("psi"), metrics.get("tv_distance")])
    ws4.freeze_panes = f"A{start + 1}"
    _autowidth(ws4)

    # --- Lineage ----------------------------------------------------------
    ws5 = wb.create_sheet("Lineage")
    headers = ["source", "step", "target", "rows_in", "rows_out", "ts"]
    edges = lineage.get("edges") or []
    rows = [[e.get("source"), e.get("step"), e.get("target"), e.get("rows_in"),
             e.get("rows_out"), e.get("ts")] for e in edges]
    _write_table(ws5, headers, rows)
    _autowidth(ws5)

    wb.save(output_path)
    return output_path


# Alias with a friendlier name.
generate_report = write_report
build_report = write_report
