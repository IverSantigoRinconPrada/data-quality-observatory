import numpy as np
import pandas as pd

from dq_observatory.drift import compare_drift, psi_numeric, tv_distance


def _baseline(n=200):
    rng = np.random.default_rng(2026)
    return pd.DataFrame({
        "order_id": np.arange(1, n + 1),
        "amount": np.round(rng.normal(120, 30, n), 2),
        "quantity": rng.integers(1, 6, n),
        "status": rng.choice(np.array(["paid", "pending"]), size=n, p=[0.7, 0.3]),
        "email": [f"user{i}@example.com" for i in range(n)],
    })


def test_schema_diff_added_dropped_type_changed():
    base = _baseline(20)
    cur = base.copy().drop(columns=["quantity"])
    cur["discount_pct"] = 5.0
    cur["amount"] = cur["amount"].astype(str)
    result = compare_drift(base, cur)
    assert result["schema"]["added_columns"] == ["discount_pct"]
    assert result["schema"]["dropped_columns"] == ["quantity"]
    assert "amount" in result["schema"]["type_changed_columns"]
    assert result["verdict"] == "FAIL"


def test_psi_positive_on_shifted_data():
    rng = np.random.default_rng(1)
    base = rng.normal(100, 10, 500)
    shifted = rng.normal(160, 10, 500)
    assert psi_numeric(base, shifted) > 0.25
    assert psi_numeric(base, base) < 1e-6


def test_null_rate_delta_detected():
    base = _baseline()
    cur = base.copy()
    cur.loc[:79, "email"] = None
    result = compare_drift(base, cur)
    col = result["columns"]["email"]
    assert col["null_rate_baseline"] == 0.0
    assert abs(col["null_rate_current"] - 0.40) < 1e-9
    assert abs(col["null_rate_delta"] - 0.40) < 1e-9
    assert result["verdict"] == "FAIL"


def test_mean_shift_pct():
    base = pd.DataFrame({"amount": [100.0] * 10})
    cur = pd.DataFrame({"amount": [180.0] * 10})
    result = compare_drift(base, cur)
    assert result["columns"]["amount"]["mean_shift_pct"] == 80.0


def test_categorical_total_variation():
    base = ["paid"] * 70 + ["pending"] * 30
    cur = ["paid"] * 10 + ["pending"] * 90
    tv = tv_distance(base, cur)
    assert abs(tv - 0.60) < 1e-9
    assert tv_distance(base, base) == 0.0


def test_identical_frames_pass_and_planted_drift_fails():
    base = _baseline()
    same = compare_drift(base, base.copy())
    assert same["verdict"] == "PASS"

    cur = base.copy()
    cur["amount"] = cur["amount"] + 90.0
    cur = cur.drop(columns=["quantity"])
    cur["discount_pct"] = 1.0
    drifted = compare_drift(base, cur)
    assert drifted["verdict"] == "FAIL"
    assert drifted["columns"]["amount"]["psi"] > 0.25
    assert "amount" in drifted["summary"]["fail_columns"]
