---
name: data-quality-observatory
description: Profile datasets, run JSON expectation suites, detect schema/statistical drift (PSI, total-variation, null-rate and mean shift), track lineage, persist SQLite run history and export formatted Excel QA reports — deterministically with Python (pandas) via CLI or FastMCP, without spending LLM tokens reading rows. Use for data-quality gates, drift alarms, pipeline observability and auditable dataset QA.
---

# Data Quality Observatory — Agent Skill

Deterministic data-quality observability as a CLI (`dq-observatory`), a
FastMCP server (`dq-observatory-mcp`) and importable Python functions.
**Never read dataset rows into the LLM context.** Call a tool, get back the
profile / checks / drift numbers, and report those numbers.

## When to use

- A new dataset drop must pass a quality gate before downstream pipelines
  trust it (null spikes, duplicates, broken e-mails, out-of-range amounts).
- A baseline vs current comparison must answer "what drifted?" — schema
  changes, PSI on numeric columns, category-mix (total-variation) shifts,
  null-rate deltas and mean shifts, with a PASS/WARN/FAIL verdict.
- An audit trail is required: which pipeline step produced which dataset
  (lineage), what was checked last run (SQLite history), and a shareable
  formatted Excel report.

## Tools (FastMCP server: `dq-observatory-mcp`)

| Tool | Purpose | Returns |
|---|---|---|
| `profile_dataset` | Profile one CSV/XLSX file | `{rows, columns, column_profiles: {dtype, null_rate, distinct_count, min, max, mean, top_values}}` |
| `run_suite` | Run a JSON expectation suite against one file | `{suite_name, total, passed, failed, verdict, checks[]}` — each check has its measured value |
| `compare_drift` | Baseline vs current drift comparison | `{schema: {added, dropped, type_changed}, columns: {null delta, mean shift %, PSI / TV}, verdict}` |

Fallback registry: if `fastmcp` is not installed, `dq_observatory.mcp_server.TOOLS`
exposes the same three plain functions (`profile_dataset`, `run_suite`,
`compare_drift`); the real server requires `fastmcp` (see `requirements.txt`).

## CLI

```bash
dq-observatory profile <file.csv|file.xlsx>
dq-observatory validate <file> --suite suite_2026.json
dq-observatory drift <baseline.csv> <current.csv>
dq-observatory demo            # offline 2026 demo: SQLite history + dq_report.xlsx + verdict JSON
dq-observatory serve-mcp       # FastMCP server (stdio)
```

## Workflow

1. `profile_dataset` first — learn columns, dtypes, null rates, top values.
2. Write/adjust a suite JSON (`min_rows` + per-column rules) and `run_suite`.
3. `compare_drift` baseline vs current whenever an upstream drop changes.
4. Read only the returned counters/verdicts; quote them in your summary.
5. Persist and report: `RunStore.save_run(...)` for history, `write_report(...)`
   for the formatted workbook (Summary / Expectation_Checks / Profile / Drift /
   Lineage), `LineageTracker.register(source, step, target, rows_in, rows_out, ts)`
   for every pipeline edge.

## Expectation rules (fixed semantics, no LLM judgement)

- `not_null_max_rate`: FAIL when the measured null rate exceeds the max.
- `unique: true`: FAIL when any duplicate non-null value exists
  (measured = duplicate count).
- `regex_match_rate_min` with `regex`/`pattern`: match rate over non-null
  values must be ≥ the minimum.
- `numeric_range: [min, max]`: FAIL when any non-null value is out of range
  (measured = out-of-range rate).
- `allowed_values: [...]`: FAIL when any non-null value is outside the list
  (measured = invalid rate).
- `min_rows`: dataset-level row-count floor. Missing columns FAIL every rule
  configured for them, with `measured: null`.
- Overall suite verdict: PASS only when zero checks FAIL.

## Drift thresholds (fixed)

- PSI (numeric, baseline-decile buckets, smoothed): WARN > 0.10, FAIL > 0.25.
- Total-variation (categorical): WARN > 0.15, FAIL > 0.30.
- Null-rate delta (absolute): WARN > 0.05, FAIL > 0.10.
- Mean shift: WARN > 10%, FAIL > 20% (signed % of |baseline mean|).
- Schema: dropped or type-changed columns → FAIL; purely added columns → WARN.
- Overall verdict is the worst column/schema severity.

## Deterministic guarantees

- The bundled 2026 demo data is generated with fixed seeds (2026/2027/2028):
  baseline is clean; current plants an amount mean shift (+80), a 40% email
  null spike, a status-mix shift, a dropped `quantity` column and an added
  `discount_pct` column. Expected demo outcome: suite 10 PASS / 3 FAIL of 13,
  drift verdict FAIL. Nothing is checked silently — every run returns its
  measured values.
