# Data Quality Observatory

<!-- mcp-name: io.github.IverSantigoRinconPrada/data-quality-observatory -->

[![CI](https://github.com/IverSantigoRinconPrada/data-quality-observatory/actions/workflows/ci.yml/badge.svg)](https://github.com/IverSantigoRinconPrada/data-quality-observatory/actions/workflows/ci.yml)
[![Version](https://img.shields.io/badge/version-0.1.0-blue.svg)](pyproject.toml)
[![Python](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![Tests](https://img.shields.io/badge/tests-pytest-brightgreen.svg)](tests/)
[![MCP](https://img.shields.io/badge/MCP-FastMCP-purple.svg)](#fastmcp-tools)

Data-quality suite runner + profiler + drift detector + lineage tracker with
SQLite run history, FastMCP tools and a formatted Excel report — for
CSV/XLSX datasets, as a CLI, an importable Python API and an MCP server.

**Author:** Iver Santiago Rincon Prada · **Version:** 0.1.0 · **License:** MIT · © 2026

## Architecture

```mermaid
flowchart LR
    A[CSV / XLSX datasets] --> P[profiler.py<br/>profile_dataframe]
    S[suite_2026.json] --> E[expectations.py<br/>run_suite]
    A --> E
    B[baseline_2026.csv] --> D[drift.py<br/>compare_drift · PSI / TV]
    C[current_2026.csv] --> D
    A --> L[lineage.py<br/>LineageTracker DAG]
    P --> R[report.py<br/>formatted Excel]
    E --> R
    D --> R
    L --> R
    E --> DB[(SQLite<br/>dq_runs + check_results)]
    D --> DB
    M[FastMCP server<br/>profile_dataset · run_suite · compare_drift] --> P
    M --> E
    M --> D
    CLI[dq-observatory CLI] --> P
    CLI --> E
    CLI --> D
```

## Features

| Module | Capability |
|---|---|
| `profiler.py` | Per-column dtype, null rate/count, distinct count, min/max/mean, top values |
| `expectations.py` | JSON-config-driven suites: `not_null_max_rate`, `unique`, `regex_match_rate_min`, `numeric_range`, `allowed_values`, `min_rows` → PASS/FAIL per check with measured values |
| `drift.py` | Schema diff (added / dropped / type-changed), null-rate delta, mean shift %, PSI (decile-bucketed) for numeric columns, total-variation for categorical ones, PASS/WARN/FAIL verdict |
| `lineage.py` | `LineageTracker` DAG: `register(source, step, target, rows_in, rows_out, ts)`, `to_dict()` / `to_dataframe()` |
| `store.py` | SQLite history: `dq_runs(run_id, ts, dataset, verdict, summary_json)` + `check_results`; `save_run` / `list_runs` / `get_run` |
| `report.py` | Formatted Excel workbook — Summary, Expectation_Checks, Profile, Drift, Lineage (styled headers, filters, frozen panes, PASS/FAIL fills) |
| `mcp_server.py` | FastMCP tools `profile_dataset`, `run_suite`, `compare_drift` returning plain dicts, with an offline fallback registry (`TOOLS`) |
| `cli.py` | `dq-observatory profile|validate|drift|demo|serve-mcp` |

## Quickstart

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows; `source .venv/bin/activate` on Linux/macOS
pip install -r requirements.txt pytest
pip install -e .
pytest                        # offline, deterministic
```

Run the offline demo (generates the 2026 datasets, runs the suite + drift,
saves SQLite history, exports `dq_report.xlsx`, prints the verdict JSON):

```bash
python examples/generate_sample_data.py   # writes examples/data/{baseline_2026,current_2026}.csv + suite_2026.json
python examples/run_demo.py
# or:
dq-observatory demo
dq-observatory profile examples/data/current_2026.csv
dq-observatory validate examples/data/current_2026.csv --suite examples/data/suite_2026.json
dq-observatory drift examples/data/baseline_2026.csv examples/data/current_2026.csv
dq-observatory serve-mcp                  # FastMCP server on stdio
```

## Before / after: planted drift in the 2026 demo

`baseline_2026.csv` (200 clean rows) → `current_2026.csv` plants four faults.
The suite (`sales_2026`, 13 checks) and the drift detector both fire:

| Signal | Baseline | Current | Result |
|---|---|---|---|
| Suite checks | 13/13 PASS | **10 PASS / 3 FAIL** | FAIL — `email` null spike (0.40 > 0.05 max), missing `quantity` (not-null + range) |
| `amount` mean | ≈ 120 | ≈ 200 (**+67% shift, PSI > 0.25**) | FAIL |
| `email` null rate | 0.00 | **0.40** (Δ +0.40) | FAIL |
| `status` mix | paid 70% / pending 20% / refunded 10% | paid 30% / pending 50% / refunded 20% (TV ≈ 0.40) | FAIL |
| Schema | `quantity` present | **`quantity` dropped, `discount_pct` added** | FAIL |

Verdict JSON printed by `dq-observatory demo`:

```json
{
  "verdict": "FAIL",
  "suite": {"suite_name": "sales_2026", "total": 13, "passed": 10, "failed": 3, "verdict": "FAIL"},
  "drift_verdict": "FAIL",
  "schema": {"added_columns": ["discount_pct"], "dropped_columns": ["quantity"], "type_changed_columns": {}}
}
```

The same run is persisted to SQLite (`dq_history.db`: run row + 13 check
results) and exported to `dq_report.xlsx` with Summary, Expectation_Checks,
Profile, Drift and Lineage sheets.

## Expectation suite format

```json
{
  "suite_name": "sales_2026",
  "min_rows": 100,
  "columns": {
    "order_id": {"not_null_max_rate": 0.0, "unique": true},
    "email": {"not_null_max_rate": 0.05, "regex_match_rate_min": 0.95,
              "regex": "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$"},
    "amount": {"numeric_range": [0, 1000], "not_null_max_rate": 0.01},
    "status": {"allowed_values": ["paid", "pending", "refunded"]}
  }
}
```

## FastMCP tools

| Tool | Arguments | Returns |
|---|---|---|
| `profile_dataset` | `path` | rows/columns + per-column profile dict |
| `run_suite` | `path`, `suite_path` | total/passed/failed/verdict + per-check measured values |
| `compare_drift` | `baseline`, `current` | schema diff + per-column PSI/TV/null/mean metrics + verdict |

If `fastmcp` is unavailable the module falls back to a registry shim (`TOOLS`
dict) exposing the same plain functions; `fastmcp` is in `requirements.txt`.

## Python API

```python
from dq_observatory import LineageTracker, RunStore, compare_drift, profile_dataframe, read_table, run_suite, load_suite

df = read_table("examples/data/current_2026.csv")
print(profile_dataframe(df)["column_profiles"]["email"]["null_rate"])  # 0.4

result = run_suite(df, load_suite("examples/data/suite_2026.json"))
print(result["passed"], result["failed"], result["verdict"])           # 10 3 FAIL

drift = compare_drift("examples/data/baseline_2026.csv", "examples/data/current_2026.csv")
print(drift["verdict"], drift["schema"]["dropped_columns"])            # FAIL ['quantity']

store = RunStore("dq_history.db")
run_id = store.save_run("current_2026.csv", result["verdict"], summary=result, checks=result["checks"])
print(store.list_runs())
```

## Project layout

```
src/dq_observatory/   profiler · expectations · drift · lineage · store · report · mcp_server · cli
examples/             generate_sample_data.py · run_demo.py
tests/                offline pytest suite (profiler, expectations, drift, lineage/store, report/MCP/CLI)
```

See [`SKILL.md`](SKILL.md) for the agent skill instructions.
