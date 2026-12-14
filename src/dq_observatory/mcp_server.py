"""FastMCP server exposing data-quality-observatory tools to any MCP agent.

Uses ``fastmcp`` when installed. If it is not available (e.g. in a minimal
test environment) a tiny fallback registry is used instead: the same plain
functions stay importable/callable and ``main()`` tells you to install
``fastmcp`` (it is declared in ``requirements.txt`` / ``pyproject.toml``).
"""

from __future__ import annotations

from pathlib import Path

try:  # Real FastMCP server (preferred).
    from fastmcp import FastMCP

    HAS_FASTMCP = True
except ImportError:  # pragma: no cover - exercised only without fastmcp
    FastMCP = None  # type: ignore[assignment]
    HAS_FASTMCP = False


class _FallbackMCP:
    """Minimal stand-in with the same `.tool()`/`.run()` surface we use."""

    def __init__(self, name: str):
        self.name = name
        self.tools: dict[str, object] = {}

    def tool(self, name: str | None = None):
        def decorator(fn):
            self.tools[name or fn.__name__] = fn
            return fn
        return decorator

    def run(self, *args, **kwargs):  # pragma: no cover
        raise RuntimeError(
            "fastmcp is not installed. Install it with: pip install fastmcp "
            "(or: pip install -r requirements.txt). The plain tool functions "
            "in this module remain importable without the server."
        )


# ---------------------------------------------------------------------------
# Tool implementations (plain functions: directly testable, reused by the CLI)
# ---------------------------------------------------------------------------

def profile_dataset(path: str) -> dict:
    """Profile one CSV/XLSX dataset file and return the plain profile dict
    (rows, columns, per-column dtype/null_rate/distinct/min/max/mean/top)."""
    from .profiler import profile_dataframe, read_table

    df = read_table(Path(path))
    result = profile_dataframe(df)
    result["dataset"] = str(path)
    return result


def run_suite(path: str, suite_path: str) -> dict:
    """Run a JSON expectation suite against one dataset file.

    Returns plain dict: suite_name, total, passed, failed, verdict, checks."""
    from .expectations import load_suite, run_suite as _run_suite
    from .profiler import read_table

    config = load_suite(Path(suite_path))
    df = read_table(Path(path))
    result = _run_suite(df, config)
    result["dataset"] = str(path)
    result["suite_path"] = str(suite_path)
    return result


def compare_drift(baseline: str, current: str) -> dict:
    """Compare baseline vs current datasets (paths or DataFrames handled by
    the drift module) and return schema diff + per-column drift metrics +
    overall PASS/WARN/FAIL verdict as a plain dict."""
    from .drift import compare_drift as _compare_drift

    return _compare_drift(baseline, current)


def _register(server, fn, name: str) -> None:
    try:
        decorator = server.tool(name=name)
    except TypeError:  # older fastmcp without explicit tool names
        decorator = server.tool()
    decorator(fn)


def _build_server():
    server = FastMCP("data-quality-observatory") if HAS_FASTMCP else _FallbackMCP("data-quality-observatory")
    _register(server, profile_dataset, "profile_dataset")
    _register(server, run_suite, "run_suite")
    _register(server, compare_drift, "compare_drift")
    return server


mcp = _build_server()

#: Agent-friendly registry name -> function (works with or without fastmcp).
TOOLS = {
    "profile_dataset": profile_dataset,
    "run_suite": run_suite,
    "compare_drift": compare_drift,
}


def main() -> None:
    """Run the data-quality-observatory MCP server (stdio transport)."""
    mcp.run()


if __name__ == "__main__":
    main()
