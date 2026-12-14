"""data-quality-observatory: profiler, expectations suite, drift, lineage,
SQLite run history, Excel report, CLI and FastMCP server (v0.1.0, 2026)."""

from .drift import compare_drift
from .expectations import load_suite, run_suite
from .lineage import LineageTracker
from .profiler import profile_dataframe, read_table
from .store import RunStore

__version__ = "0.1.0"
__author__ = "Iver Santiago Rincon Prada"

__all__ = [
    "__version__",
    "__author__",
    "profile_dataframe",
    "read_table",
    "run_suite",
    "load_suite",
    "compare_drift",
    "LineageTracker",
    "RunStore",
]
