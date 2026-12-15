"""Audit edge cases (2026 QA/security pass).

Empty datasets, all-null columns, identical/constant inputs, missing or
malformed suite files and missing-column expectations must never crash
(with ZeroDivision, TypeError or a bare traceback) — they must produce a
clear error or a recorded FAIL/PASS verdict instead.
"""

import asyncio
import inspect
import json

import numpy as np
import pandas as pd
import pytest

from dq_observatory import mcp_server
from dq_observatory.drift import compare_drift, psi_numeric, tv_distance
from dq_observatory.expectations import load_suite, run_suite
from dq_observatory.profiler import profile_dataframe, read_table
from dq_observatory.store import RunStore

EMPTY_SUITE = {
    "suite_name": "empty_2026",
    "min_rows": 1,
    "columns": {
        "amount": {
            "not_null_max_rate": 0.0,
            "numeric_range": [0, 1000],
            "unique": True,
        },
        "status": {
            "allowed_values": ["paid", "pending"],
            "not_null_max_rate": 0.0,
        },
        "email": {
            "regex_match_rate_min": 0.95,
            "regex": r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        },
    },
}


def _empty_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "amount": pd.Series(dtype="float64"),
        "status": pd.Series(dtype="object"),
        "email": pd.Series(dtype="object"),
    })


# ---------------------------------------------------------------------------
# Empty dataset (0 rows): profile + expectations + drift must not crash
# ---------------------------------------------------------------------------

def test_empty_dataset_profile_no_crash():
    profile = profile_dataframe(_empty_frame())
    assert profile["rows"] == 0
    assert profile["columns"] == 3
    for col in ("amount", "status", "email"):
        entry = profile["column_profiles"][col]
        assert entry["null_rate"] == 0.0
        assert entry["null_count"] == 0
        assert entry["distinct_count"] == 0
        assert entry["mean"] is None
        assert entry["top_values"] == []
    json.dumps(profile)  # still JSON-serializable


def test_empty_dataset_no_columns_profile_no_crash():
    profile = profile_dataframe(pd.DataFrame())
    assert profile == {"rows": 0, "columns": 0, "column_profiles": {}}


def test_empty_dataset_header_only_csv_no_crash(tmp_path):
    path = tmp_path / "empty_2026.csv"
    path.write_text("amount,status\n", encoding="utf-8")
    profile = profile_dataframe(read_table(path))
    assert profile["rows"] == 0
    assert set(profile["column_profiles"]) == {"amount", "status"}


def test_empty_dataset_expectations_no_crash_min_rows_fails():
    result = run_suite(_empty_frame(), EMPTY_SUITE)
    assert result["verdict"] == "FAIL"
    failed = {(c["check"], c["column"]) for c in result["checks"]
              if c["status"] == "FAIL"}
    # min_rows (0 < 1) and the regex rule over zero non-null values fail;
    # every rule type must be recorded, none may raise.
    assert ("min_rows", None) in failed
    assert ("regex_match_rate_min", "email") in failed
    assert result["total"] == (
        result["passed"] + result["failed"]) >= 1


def test_empty_dataset_drift_no_crash_and_zero_guards():
    result = compare_drift(_empty_frame(), _empty_frame())
    assert result["verdict"] == "PASS"
    assert result["summary"]["baseline_rows"] == 0
    assert result["summary"]["current_rows"] == 0
    # Direct PSI/TV entry points: empty inputs must not divide by zero.
    assert psi_numeric([], []) == 0.0
    assert psi_numeric([], [1.0, 2.0]) == 0.0
    assert psi_numeric([1.0, 2.0], []) == 0.0
    assert tv_distance([], []) == 0.0
    assert tv_distance([], ["paid"]) == 0.0


# ---------------------------------------------------------------------------
# All-null column: profile + drift must not crash
# ---------------------------------------------------------------------------

def _all_null_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "amount": [np.nan, np.nan, np.nan],
        "status": [None, None, None],
    })


def test_all_null_column_profile():
    cols = profile_dataframe(_all_null_frame())["column_profiles"]
    assert cols["amount"]["null_rate"] == 1.0
    assert cols["amount"]["null_count"] == 3
    assert cols["amount"]["distinct_count"] == 0
    assert cols["amount"]["mean"] is None
    assert cols["status"]["null_rate"] == 1.0
    assert cols["status"]["top_values"] == []


def test_all_null_column_drift_identical_no_crash():
    result = compare_drift(_all_null_frame(), _all_null_frame())
    assert result["columns"]["amount"]["null_rate_delta"] == 0.0
    assert result["columns"]["status"]["null_rate_delta"] == 0.0
    assert result["verdict"] == "PASS"
    assert psi_numeric([np.nan, np.nan], [np.nan]) == 0.0
    assert tv_distance([None, None], [None]) == 0.0


def test_all_null_to_populated_drift_fails_on_null_delta():
    current = pd.DataFrame({
        "amount": [1.0, 2.0, 3.0],
        "status": ["paid", "paid", "pending"],
    })
    result = compare_drift(_all_null_frame(), current)
    assert result["columns"]["amount"]["null_rate_delta"] == -1.0
    assert result["verdict"] == "FAIL"


# ---------------------------------------------------------------------------
# Identical baseline/current -> PSI 0, verdict PASS
# ---------------------------------------------------------------------------

def test_identical_baseline_current_psi_zero_pass():
    rng = np.random.default_rng(2026)
    frame = pd.DataFrame({
        "amount": np.round(rng.normal(120, 30, 200), 2),
        "status": rng.choice(np.array(["paid", "pending"]), size=200,
                              p=[0.7, 0.3]),
    })
    result = compare_drift(frame, frame.copy())
    assert result["verdict"] == "PASS"
    assert abs(result["columns"]["amount"]["psi"]) < 1e-9
    assert result["columns"]["amount"]["mean_shift_pct"] == 0.0
    assert psi_numeric(frame["amount"], frame["amount"]) == pytest.approx(0.0)


# ---------------------------------------------------------------------------
# Constant column (std=0): mean-shift guard must not divide by zero
# ---------------------------------------------------------------------------

def test_constant_column_same_value_passes():
    base = pd.DataFrame({"amount": [5.0] * 10})
    result = compare_drift(base, base.copy())
    col = result["columns"]["amount"]
    assert col["mean_shift_pct"] == 0.0
    assert col["psi"] == 0.0
    assert result["verdict"] == "PASS"


def test_constant_column_shifted_fails_via_mean_shift():
    base = pd.DataFrame({"amount": [5.0] * 10})
    current = pd.DataFrame({"amount": [15.0] * 10})
    result = compare_drift(base, current)
    col = result["columns"]["amount"]
    assert col["mean_shift_pct"] == 200.0  # (15-5)/|5|*100, PSI stays 0
    assert col["psi"] == 0.0
    assert result["verdict"] == "FAIL"


def test_zero_mean_constant_column_no_zero_division():
    base = pd.DataFrame({"amount": [0.0] * 10})
    same = compare_drift(base, base.copy())
    assert same["columns"]["amount"]["mean_shift_pct"] == 0.0
    assert same["verdict"] == "PASS"

    shifted = compare_drift(base, pd.DataFrame({"amount": [5.0] * 10}))
    assert shifted["columns"]["amount"]["mean_shift_pct"] == 100.0
    assert shifted["verdict"] == "FAIL"


# ---------------------------------------------------------------------------
# Missing / malformed suite file -> clear error (never a bare TypeError)
# ---------------------------------------------------------------------------

def test_missing_suite_file_clear_error(tmp_path):
    missing = tmp_path / "no_such_suite_2026.json"
    with pytest.raises(FileNotFoundError, match="Suite file not found"):
        load_suite(missing)


def test_malformed_suite_json_clear_error(tmp_path):
    bad = tmp_path / "suite_2026.json"
    bad.write_text("{not json", encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed suite JSON"):
        load_suite(bad)


@pytest.mark.parametrize("payload", ["null", "[1, 2]", '"text"', "42"])
def test_non_object_suite_json_clear_error(tmp_path, payload):
    bad = tmp_path / "suite_2026.json"
    bad.write_text(payload, encoding="utf-8")
    with pytest.raises(ValueError, match="must contain a 'columns' object"):
        load_suite(bad)


def test_missing_dataset_path_for_drift_clear_error(tmp_path):
    with pytest.raises(FileNotFoundError, match="Dataset file not found"):
        compare_drift(str(tmp_path / "missing_a.csv"),
                      str(tmp_path / "missing_b.csv"))


# ---------------------------------------------------------------------------
# Expectation referencing a missing column -> recorded FAIL, not a crash
# ---------------------------------------------------------------------------

def test_missing_column_expectation_recorded_fail_with_reason():
    df = pd.DataFrame({"order_id": [1, 2, 3]})
    suite = {
        "suite_name": "ghost_2026",
        "columns": {
            "ghost": {
                "not_null_max_rate": 0.0,
                "unique": True,
                "regex_match_rate_min": 0.9,
                "regex": "^x$",
                "numeric_range": [0, 1],
                "allowed_values": ["x"],
            },
        },
    }
    result = run_suite(df, suite)  # must not raise
    assert result["verdict"] == "FAIL"
    assert result["total"] == result["failed"] == 5  # one check per rule
    for check in result["checks"]:
        assert check["status"] == "FAIL"
        assert check["column"] == "ghost"
        assert check["measured"] is None
        assert "missing" in check["message"]


# ---------------------------------------------------------------------------
# MCP reality check + sqlite connection hygiene (audit regressions)
# ---------------------------------------------------------------------------

def test_mcp_list_tools_reality_check():
    # fastmcp is a declared dependency and installed in the audit venv:
    # the real server must expose exactly these three tool names.
    assert mcp_server.HAS_FASTMCP is True
    tools = asyncio.run(mcp_server.mcp.list_tools())
    assert {t.name for t in tools} == {
        "profile_dataset", "run_suite", "compare_drift"}
    assert set(mcp_server.TOOLS) == {
        "profile_dataset", "run_suite", "compare_drift"}


def test_store_closes_sqlite_connections(tmp_path):
    # Regression guard: sqlite3 connections must be closed explicitly
    # (``with conn:`` alone only ends the transaction, it does not close).
    assert "closing(self._connect())" in inspect.getsource(RunStore)
    store = RunStore(tmp_path / "dq_history.db")
    run_id = store.save_run("empty_2026.csv", "FAIL", summary={}, checks=[])
    assert store.get_run(run_id)["dataset"] == "empty_2026.csv"
    assert store.count_runs() == 1
