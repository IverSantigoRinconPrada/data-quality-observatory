"""Generate the deterministic 2026 sample datasets + expectation suite.

Writes ``baseline_2026.csv``, ``current_2026.csv`` (planted drift: amount
mean shift, 40% email null spike, status-mix shift, dropped ``quantity``,
added ``discount_pct``) and ``suite_2026.json`` into ``examples/data/``.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from dq_observatory.cli import build_sample_datasets, write_sample_data  # noqa: E402

__all__ = ["build_sample_datasets", "write_sample_data", "main"]


def main() -> None:
    out_dir = Path(__file__).resolve().parent / "data"
    paths = write_sample_data(out_dir)
    for name, path in paths.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
