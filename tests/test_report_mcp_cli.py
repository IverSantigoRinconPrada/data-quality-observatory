import asyncio
import json

import pandas as pd
from openpyxl import load_workbook

from dq_observatory import mcp_server
from dq_observatory.cli import build_sample_datasets, main, run_demo, write_sample_data
from dq_observatory.drift import compare_drift
from dq_observatory.expectations import run_suite
from dq_observatory.lineage import LineageTracker
from dq_observatory.profiler import profile_dataframe
from dq_observatory.report import write_report


def _demo_payload():
    baseline, current, suite = build_sample_datasets()
    profile = profile_dataframe(current)
    suite_result = run_suite(current, suite)
    drift = compare_drift(baseline, current)
    lineage = LineageTracker()
    lineage.register("baseline_2026.csv", "compare_drift", "drift_result_2026",
                     rows_in=len(baseline), rows_out=len(current),
                     ts="2026-12-14T12:00:00+00:00")
    return baseline, current, profile, suite_result, drift, lineage


def test_report_sheets_and_content(tmp_path):
    _, _, profile, suite_result, drift, lineage = _demo_payload()
    out = tmp_path / "dq_report.xlsx"
    returned = write_report(
        out,
        summary={"verdict": suite_result["verdict"], "checks_failed": suite_result["failed"]},
        checks=suite_result["checks"], profile=profile, drift=drift,
        lineage=lineage.to_dict(),
    )
    assert returned == out and out.exists()
    wb = load_workbook(out)
    assert wb.sheetnames == ["Summary", "Expectation_Checks", "Profile", "Drift", "Lineage"]
    checks_ws = wb["Expectation_Checks"]
    assert checks_ws.max_row == 1 + suite_result["total"]
    assert wb["Lineage"].max_row == 2
    header_fill = checks_ws["A1"].fill
    assert header_fill.start_color.rgb.endswith("1F4E79")


def test_demo_suite_exact_counts_on_planted_data():
    _, current, _, suite_result, drift, _ = _demo_payload()
    # 13 checks: min_rows + 7 column rules... email not_null + quantity x2 fail.
    assert suite_result["total"] == 13
    assert suite_result["passed"] == 10
    assert suite_result["failed"] == 3
    failed = {(c["check"], c["column"]) for c in suite_result["checks"] if c["status"] == "FAIL"}
    assert failed == {
        ("not_null_max_rate", "email"),
        ("not_null_max_rate", "quantity"),
        ("numeric_range", "quantity"),
    }
    assert drift["verdict"] == "FAIL"
    assert drift["schema"]["dropped_columns"] == ["quantity"]
    assert drift["schema"]["added_columns"] == ["discount_pct"]


def test_mcp_registry_and_real_fastmcp():
    assert set(mcp_server.TOOLS) == {"profile_dataset", "run_suite", "compare_drift"}
    assert mcp_server.HAS_FASTMCP is True
    tools = asyncio.run(mcp_server.mcp.list_tools())
    assert {t.name for t in tools} == {"profile_dataset", "run_suite", "compare_drift"}


def test_mcp_tools_callable_plain_dicts(tmp_path):
    paths = write_sample_data(tmp_path / "data")
    profile = mcp_server.TOOLS["profile_dataset"](str(paths["current"]))
    assert profile["rows"] == 200
    assert profile["column_profiles"]["email"]["null_rate"] == 0.4

    suite_result = mcp_server.TOOLS["run_suite"](str(paths["current"]), str(paths["suite"]))
    assert suite_result["total"] == 13 and suite_result["failed"] == 3

    drift = mcp_server.TOOLS["compare_drift"](str(paths["baseline"]), str(paths["current"]))
    assert drift["verdict"] == "FAIL"
    json.dumps(drift, default=str)


def test_cli_demo_end_to_end(tmp_path):
    result = run_demo(
        data_dir=tmp_path / "data",
        output_excel=tmp_path / "dq_report.xlsx",
        db_path=tmp_path / "dq_history.db",
    )
    assert result["verdict"] == "FAIL"
    assert result["suite"]["passed"] == 10
    assert result["drift"]["verdict"] == "FAIL"
    assert (tmp_path / "dq_report.xlsx").exists()
    assert (tmp_path / "dq_history.db").exists()
    assert len(result["lineage"]["edges"]) == 4


def test_cli_profile_validate_drift_commands(tmp_path, capsys):
    paths = write_sample_data(tmp_path / "data")
    assert main(["profile", str(paths["baseline"])]) == 0
    profile_out = json.loads(capsys.readouterr().out)
    assert profile_out["rows"] == 200

    assert main(["validate", str(paths["current"]), "--suite", str(paths["suite"])]) == 0
    suite_out = json.loads(capsys.readouterr().out)
    assert suite_out["failed"] == 3

    assert main(["drift", str(paths["baseline"]), str(paths["current"])]) == 0
    drift_out = json.loads(capsys.readouterr().out)
    assert drift_out["verdict"] == "FAIL"
    assert drift_out["schema"]["dropped_columns"] == ["quantity"]
