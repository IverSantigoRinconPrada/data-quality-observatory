import json

import pandas as pd

from dq_observatory.profiler import profile_dataframe, read_table


def _frame():
    return pd.DataFrame({
        "order_id": [1, 2, 3, 4],
        "email": ["a@example.com", None, "c@example.com", "a@example.com"],
        "amount": [10.0, 20.0, 30.0, 40.0],
        "status": ["paid", "paid", "pending", "paid"],
    })


def test_profile_shape_and_rows():
    profile = profile_dataframe(_frame())
    assert profile["rows"] == 4
    assert profile["columns"] == 4
    assert set(profile["column_profiles"]) == {"order_id", "email", "amount", "status"}


def test_profile_null_rate_and_distinct():
    cols = profile_dataframe(_frame())["column_profiles"]
    assert cols["email"]["null_count"] == 1
    assert cols["email"]["null_rate"] == 0.25
    assert cols["email"]["distinct_count"] == 2
    assert cols["order_id"]["distinct_count"] == 4


def test_profile_numeric_min_max_mean():
    cols = profile_dataframe(_frame())["column_profiles"]
    assert cols["amount"]["min"] == 10.0
    assert cols["amount"]["max"] == 40.0
    assert cols["amount"]["mean"] == 25.0
    assert cols["status"]["mean"] is None


def test_profile_top_values():
    cols = profile_dataframe(_frame())["column_profiles"]
    assert cols["status"]["top_values"][0] == {"value": "paid", "count": 3}
    assert cols["status"]["top_values"][1] == {"value": "pending", "count": 1}


def test_profile_is_json_serializable_and_dtype(tmp_path):
    profile = profile_dataframe(_frame())
    json.dumps(profile)  # must not raise
    assert "int" in profile["column_profiles"]["order_id"]["dtype"]
    path = tmp_path / "sample.csv"
    _frame().to_csv(path, index=False)
    loaded = read_table(path)
    assert profile_dataframe(loaded)["rows"] == 4
