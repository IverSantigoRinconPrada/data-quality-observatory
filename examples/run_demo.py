"""Run the offline data-quality-observatory demo end to end.

Generates the 2026 datasets, runs the expectations suite + drift detection,
saves the run to SQLite history and exports ``dq_report.xlsx``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dq_observatory.cli import run_demo  # noqa: E402

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    run_demo(
        data_dir=root / "examples" / "data",
        output_excel=root / "dq_report.xlsx",
        db_path=root / "dq_history.db",
    )
