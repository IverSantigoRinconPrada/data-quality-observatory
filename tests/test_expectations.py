import json

import pandas as pd

from dq_observatory.expectations import load_suite, run_suite

GOOD_SUITE = {
    "suite_name": "sales_2026",
    "min_rows": 3,
    "columns": {
        "order_id": {"not_null_max_rate": 0.0, "unique": True},
        "email": {"not_null_max_rate": 0.0, "regex_match_rate_min": 0.99,
                  "regex": r"^[^@\s]+@[^@\s]+\.[^@\s]+$"},
        "amount": {"numeric_range": [0, 1000]},
        "status": {"allowed_values": ["paid", "pending"]},
    },
}


def _good():
    return pd.DataFrame({
        "order_id": [1, 2, 3],
        "email": ["a@example.com", "b@example.com", "c@example.com"],
        "amount": [10.0, 20.0, 30.0],
        "status": ["paid", "pending", "paid"],
    })


def test_suite_all_pass_exact_counts():
    result = run_suite(_good(), GOOD_SUITE)
    # 1 min_rows + 2 order_id + 2 email + 1 amount + 1 status = 7 checks
    assert result["total"] == 7
    assert result["passed"] == 7
    assert result["failed"] == 0
    assert result["verdict"] == "PASS"


def test_suite_not_null_fail():
    df = _good()
    df.loc[0, "email"] = None
    result = run_suite(df, GOOD_SUITE)
    failed = [c for c in result["checks"] if c["status"] == "FAIL"]
    assert result["failed"] == 1
    assert failed[0]["check"] == "not_null_max_rate"
    assert failed[0]["column"] == "email"
    assert abs(failed[0]["measured"] - 1 / 3) < 1e-9


def test_suite_unique_fail():
    df = _good()
    df.loc[1, "order_id"] = 1
    result = run_suite(df, GOOD_SUITE)
    failed = [c for c in result["checks"] if c["status"] == "FAIL"]
    assert result["verdict"] == "FAIL"
    assert result["failed"] == 1
    assert failed[0]["check"] == "unique"
    assert failed[0]["measured"] == 1


def test_suite_regex_fail():
    df = _good()
    df.loc[2, "email"] = "not-an-email"
    result = run_suite(df, GOOD_SUITE)
    failed = [c for c in result["checks"] if c["check"] == "regex_match_rate_min"]
    assert failed[0]["status"] == "FAIL"
    assert abs(failed[0]["measured"] - 2 / 3) < 1e-9


def test_suite_range_and_allowed_values_fail():
    df = _good()
    df.loc[0, "amount"] = 5000.0
    df.loc[1, "status"] = "shipped"
    result = run_suite(df, GOOD_SUITE)
    failed = {c["check"] for c in result["checks"] if c["status"] == "FAIL"}
    assert failed == {"numeric_range", "allowed_values"}
    assert result["passed"] == 5


def test_load_suite_and_missing_column_and_min_rows(tmp_path):
    suite_path = tmp_path / "suite_2026.json"
    suite_path.write_text(json.dumps(GOOD_SUITE), encoding="utf-8")
    config = load_suite(suite_path)
    assert config["suite_name"] == "sales_2026"

    df = _good().drop(columns=["amount"]).head(2)  # too few rows + missing column
    result = run_suite(df, config)
    failed = {(c["check"], c["column"]) for c in result["checks"] if c["status"] == "FAIL"}
    assert ("min_rows", None) in failed
    assert ("numeric_range", "amount") in failed
    assert result["failed"] == 2
