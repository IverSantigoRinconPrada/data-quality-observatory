from dq_observatory.lineage import LineageTracker, build_lineage
from dq_observatory.store import RunStore


def test_lineage_register_edges_and_dict():
    tracker = LineageTracker()
    edge = tracker.register("orders_2026.csv", "load+profile", "profile_2026",
                            rows_in=200, rows_out=200, ts="2026-12-14T12:00:00+00:00")
    tracker.register("orders_2026.csv", "run_suite:sales_2026", "suite_result",
                     rows_in=200, rows_out=13, ts="2026-12-14T12:00:00+00:00")
    assert edge["source"] == "orders_2026.csv"
    assert len(tracker) == 2
    payload = tracker.to_dict()
    assert payload["nodes"] == ["orders_2026.csv", "profile_2026", "suite_result"]
    assert payload["edges"][1]["step"] == "run_suite:sales_2026"
    assert payload["edges"][1]["rows_out"] == 13


def test_lineage_to_dataframe_and_builder():
    tracker = build_lineage([
        {"source": "a.csv", "step": "profile", "target": "b", "rows_in": 10,
         "rows_out": 10, "ts": "2026-01-01T00:00:00+00:00"},
    ])
    df = tracker.to_dataframe()
    assert list(df.columns) == ["source", "step", "target", "rows_in", "rows_out", "ts"]
    assert len(df) == 1
    assert df.iloc[0]["target"] == "b"
    assert len(LineageTracker().to_dataframe()) == 0


def _checks():
    return [
        {"check": "min_rows", "column": None, "status": "PASS", "measured": 200,
         "threshold": 100, "message": "ok"},
        {"check": "not_null_max_rate", "column": "email", "status": "FAIL",
         "measured": 0.4, "threshold": 0.05, "message": "null spike"},
    ]


def test_store_save_list_get_roundtrip(tmp_path):
    store = RunStore(tmp_path / "dq_history.db")
    run_id = store.save_run(dataset="current_2026.csv", verdict="FAIL",
                            summary={"checks_failed": 1}, checks=_checks(),
                            ts="2026-12-14T12:00:00+00:00")
    assert run_id == 1
    assert store.count_runs() == 1

    runs = store.list_runs()
    assert len(runs) == 1
    assert runs[0]["dataset"] == "current_2026.csv"
    assert runs[0]["verdict"] == "FAIL"
    assert runs[0]["summary"]["checks_failed"] == 1

    fetched = store.get_run(run_id)
    assert fetched["checks"][0]["check"] == "min_rows"
    assert fetched["checks"][1]["column"] == "email"
    assert fetched["checks"][1]["status"] == "FAIL"
    assert fetched["checks"][1]["measured"] == 0.4


def test_store_multiple_runs_ordering_and_missing(tmp_path):
    store = RunStore(tmp_path / "history.db")
    first = store.save_run("baseline_2026.csv", "PASS", summary={}, checks=[])
    second = store.save_run("current_2026.csv", "FAIL", summary={}, checks=_checks())
    assert (first, second) == (1, 2)
    assert store.count_runs() == 2
    assert [r["run_id"] for r in store.list_runs()] == [2, 1]
    assert store.get_run(999) is None
