"""SQLite run history: ``dq_runs`` + ``check_results`` tables."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class RunStore:
    """Persist suite/drift runs and their individual check results."""

    def __init__(self, db_path: str | Path = "dq_history.db"):
        self.db_path = str(db_path)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS dq_runs (
                    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT NOT NULL,
                    dataset TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    summary_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS check_results (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id INTEGER NOT NULL REFERENCES dq_runs(run_id),
                    check_name TEXT,
                    column_name TEXT,
                    status TEXT,
                    measured TEXT,
                    details_json TEXT
                )
                """
            )
            conn.commit()

    def save_run(self, dataset: str, verdict: str, summary: dict | None = None,
                 checks: list[dict] | None = None, ts: str | None = None) -> int:
        """Save one run plus its checks; returns the new ``run_id``."""
        summary = summary or {}
        ts = ts or _now()
        with closing(self._connect()) as conn, conn:
            cursor = conn.execute(
                "INSERT INTO dq_runs (ts, dataset, verdict, summary_json) VALUES (?, ?, ?, ?)",
                (ts, str(dataset), str(verdict), json.dumps(summary, default=str)),
            )
            run_id = int(cursor.lastrowid)
            for check in checks or []:
                conn.execute(
                    """
                    INSERT INTO check_results
                        (run_id, check_name, column_name, status, measured, details_json)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        check.get("check"),
                        check.get("column"),
                        check.get("status"),
                        json.dumps(check.get("measured"), default=str),
                        json.dumps(_details(check), default=str),
                    ),
                )
            conn.commit()
        return run_id

    # Alias with a more explicit name.
    save = save_run

    def list_runs(self, limit: int = 20) -> list[dict]:
        """Most recent runs first, with parsed summary JSON."""
        with closing(self._connect()) as conn, conn:
            rows = conn.execute(
                "SELECT run_id, ts, dataset, verdict, summary_json FROM dq_runs "
                "ORDER BY run_id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        return [
            {
                "run_id": int(r["run_id"]),
                "ts": r["ts"],
                "dataset": r["dataset"],
                "verdict": r["verdict"],
                "summary": json.loads(r["summary_json"]),
            }
            for r in rows
        ]

    def get_run(self, run_id: int) -> dict | None:
        """Return one run with its checks, or None if it does not exist."""
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT run_id, ts, dataset, verdict, summary_json FROM dq_runs WHERE run_id = ?",
                (int(run_id),),
            ).fetchone()
            if row is None:
                return None
            check_rows = conn.execute(
                "SELECT check_name, column_name, status, measured, details_json "
                "FROM check_results WHERE run_id = ? ORDER BY id",
                (int(run_id),),
            ).fetchall()
        checks = []
        for r in check_rows:
            checks.append({
                "check": r["check_name"],
                "column": r["column_name"],
                "status": r["status"],
                "measured": json.loads(r["measured"]) if r["measured"] else None,
                "details": json.loads(r["details_json"]) if r["details_json"] else {},
            })
        return {
            "run_id": int(row["run_id"]),
            "ts": row["ts"],
            "dataset": row["dataset"],
            "verdict": row["verdict"],
            "summary": json.loads(row["summary_json"]),
            "checks": checks,
        }

    def count_runs(self) -> int:
        with closing(self._connect()) as conn, conn:
            row = conn.execute("SELECT COUNT(*) AS n FROM dq_runs").fetchone()
        return int(row["n"])


def _details(check: dict) -> dict:
    return {k: v for k, v in check.items() if k not in {"check", "column", "status", "measured"}}
