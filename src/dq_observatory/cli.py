"""CLI for data-quality-observatory: profile / validate / drift / demo / serve-mcp."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from .drift import compare_drift
from .expectations import load_suite, run_suite
from .lineage import LineageTracker
from .profiler import profile_dataframe, read_table
from .report import write_report
from .store import RunStore

DEMO_TS = "2026-12-14T12:00:00+00:00"


def build_sample_datasets(n: int = 200) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Deterministic 2026 sample pair with planted drift.

    Baseline (200 rows) is clean. Current plants: amount mean shift (+80),
    a 40% email null spike, a status-mix shift, a dropped ``quantity``
    column and an added ``discount_pct`` column.
    """
    rng = np.random.default_rng(2026)
    order_id = np.arange(1, n + 1)
    customer_id = [f"CUST-{1000 + (i % 50)}" for i in range(n)]
    email = [f"user{i}@example.com" for i in range(n)]
    amount = np.round(np.clip(rng.normal(120, 30, n), 5, 400), 2)
    quantity = rng.integers(1, 6, n)
    status = rng.choice(
        np.array(["paid", "pending", "refunded"]), size=n, p=[0.7, 0.2, 0.1])
    region = rng.choice(
        np.array(["CO", "US", "ES", "MX"]), size=n, p=[0.4, 0.3, 0.2, 0.1])
    dates = pd.date_range("2026-01-01", periods=28, freq="D")
    order_date = [dates[i % 28].strftime("%Y-%m-%d") for i in range(n)]

    baseline = pd.DataFrame({
        "order_id": order_id,
        "customer_id": customer_id,
        "email": email,
        "amount": amount,
        "quantity": quantity,
        "status": status,
        "region": region,
        "order_date": order_date,
    })

    current = baseline.copy()
    current["amount"] = np.round(current["amount"].to_numpy(dtype=float) + 80.0, 2)
    emails = current["email"].to_numpy(dtype=object)
    emails[:80] = None  # 40% null spike on 200 rows
    current["email"] = emails
    rng_status = np.random.default_rng(2027)
    current["status"] = rng_status.choice(
        np.array(["paid", "pending", "refunded"]), size=n, p=[0.3, 0.5, 0.2])
    current = current.drop(columns=["quantity"])
    current["discount_pct"] = np.round(
        np.clip(np.random.default_rng(2028).normal(5, 2, n), 0, 20), 2)
    current = current[list(baseline.columns[:4]) + ["status", "region", "order_date", "discount_pct"]]

    suite = {
        "suite_name": "sales_2026",
        "min_rows": 100,
        "columns": {
            "order_id": {"not_null_max_rate": 0.0, "unique": True},
            "customer_id": {"not_null_max_rate": 0.0},
            "email": {
                "not_null_max_rate": 0.05,
                "regex_match_rate_min": 0.95,
                "regex": r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
            },
            "amount": {"not_null_max_rate": 0.01, "numeric_range": [0, 1000]},
            "quantity": {"not_null_max_rate": 0.01, "numeric_range": [1, 100]},
            "status": {
                "not_null_max_rate": 0.0,
                "allowed_values": ["paid", "pending", "refunded"],
            },
            "region": {"allowed_values": ["CO", "US", "ES", "MX"]},
        },
    }
    return baseline, current, suite


def write_sample_data(data_dir: str | Path) -> dict[str, Path]:
    """Write baseline/current CSVs + suite JSON into ``data_dir``."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    baseline, current, suite = build_sample_datasets()
    paths = {
        "baseline": data_dir / "baseline_2026.csv",
        "current": data_dir / "current_2026.csv",
        "suite": data_dir / "suite_2026.json",
    }
    baseline.to_csv(paths["baseline"], index=False)
    current.to_csv(paths["current"], index=False)
    paths["suite"].write_text(json.dumps(suite, indent=2), encoding="utf-8")
    return paths


def run_demo(
    data_dir: str | Path = "examples/data",
    output_excel: str | Path = "dq_report.xlsx",
    db_path: str | Path = "dq_history.db",
) -> dict:
    """Offline demo: generate 2026 datasets, run suite + drift, persist the
    run to SQLite, export the formatted Excel report, return the verdict."""
    paths = write_sample_data(data_dir)
    baseline = read_table(paths["baseline"])
    current = read_table(paths["current"])
    suite_config = load_suite(paths["suite"])

    profile = profile_dataframe(current)
    suite_result = run_suite(current, suite_config)
    drift = compare_drift(baseline, current)

    lineage = LineageTracker()
    lineage.register("baseline_2026.csv", "load+profile", "profile_2026",
                     rows_in=len(baseline), rows_out=len(baseline), ts=DEMO_TS)
    lineage.register("current_2026.csv", "profile", "profile_2026",
                     rows_in=len(current), rows_out=len(current), ts=DEMO_TS)
    lineage.register("current_2026.csv", f"run_suite:{suite_result['suite_name']}",
                     "suite_result_2026", rows_in=len(current),
                     rows_out=suite_result["total"], ts=DEMO_TS)
    lineage.register("baseline_2026.csv", "compare_drift", "drift_result_2026",
                     rows_in=len(baseline), rows_out=len(current), ts=DEMO_TS)

    summary = {
        "dataset": "current_2026.csv",
        "baseline": "baseline_2026.csv",
        "suite_name": suite_result["suite_name"],
        "suite_verdict": suite_result["verdict"],
        "checks_total": suite_result["total"],
        "checks_passed": suite_result["passed"],
        "checks_failed": suite_result["failed"],
        "drift_verdict": drift["verdict"],
        "verdict": suite_result["verdict"],
        "schema_added": drift["schema"]["added_columns"],
        "schema_dropped": drift["schema"]["dropped_columns"],
        "fail_columns": drift["summary"]["fail_columns"],
    }

    store = RunStore(db_path)
    run_id = store.save_run(
        dataset="current_2026.csv",
        verdict=suite_result["verdict"],
        summary=summary,
        checks=suite_result["checks"],
        ts=DEMO_TS,
    )

    report_path = write_report(
        output_excel, summary=summary, checks=suite_result["checks"],
        profile=profile, drift=drift, lineage=lineage.to_dict(),
    )

    result = {
        "run_id": run_id,
        "verdict": suite_result["verdict"],
        "suite": suite_result,
        "drift": drift,
        "summary": summary,
        "lineage": lineage.to_dict(),
        "report": str(report_path),
        "db": str(db_path),
        "data_dir": str(data_dir),
    }
    print(json.dumps({
        "verdict": result["verdict"],
        "suite": {k: suite_result[k] for k in ("suite_name", "total", "passed", "failed", "verdict")},
        "drift_verdict": drift["verdict"],
        "schema": drift["schema"],
        "summary": summary,
        "report": str(report_path),
        "db": str(db_path),
        "run_id": run_id,
    }, indent=2, default=str))
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dq-observatory",
        description="Data-quality suite runner, profiler, drift detector, lineage tracker (CLI + FastMCP + Excel/SQLite).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_profile = sub.add_parser("profile", help="Print a JSON profile of one CSV/XLSX file")
    p_profile.add_argument("input")

    p_validate = sub.add_parser("validate", help="Run a JSON expectation suite against one file")
    p_validate.add_argument("input")
    p_validate.add_argument("--suite", required=True, help="Path to suite JSON (e.g. suite_2026.json)")

    p_drift = sub.add_parser("drift", help="Compare baseline vs current dataset for drift")
    p_drift.add_argument("baseline")
    p_drift.add_argument("current")

    p_demo = sub.add_parser("demo", help="Offline demo: generate 2026 data, suite + drift, SQLite + Excel")
    p_demo.add_argument("--data-dir", default="examples/data")
    p_demo.add_argument("--output", default="dq_report.xlsx")
    p_demo.add_argument("--db", default="dq_history.db")

    sub.add_parser("serve-mcp", help="Run the FastMCP server (stdio)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.command == "profile":
        print(json.dumps(profile_dataframe(read_table(args.input)), indent=2, default=str))
        return 0

    if args.command == "validate":
        result = run_suite(read_table(args.input), load_suite(args.suite))
        print(json.dumps(result, indent=2, default=str))
        return 0

    if args.command == "drift":
        print(json.dumps(compare_drift(args.baseline, args.current), indent=2, default=str))
        return 0

    if args.command == "demo":
        run_demo(data_dir=args.data_dir, output_excel=args.output, db_path=args.db)
        return 0

    if args.command == "serve-mcp":
        from .mcp_server import main as mcp_main

        mcp_main()
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
