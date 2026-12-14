"""Column/dataset lineage tracker: a small in-memory DAG of step edges."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pandas as pd


class LineageTracker:
    """Register data-flow edges ``source -> step -> target`` with row counts."""

    def __init__(self) -> None:
        self.edges: list[dict] = []

    def register(self, source: str, step: str, target: str,
                 rows_in: int | None = None, rows_out: int | None = None,
                 ts: str | None = None) -> dict:
        """Append one lineage edge and return it."""
        edge = {
            "source": str(source),
            "step": str(step),
            "target": str(target),
            "rows_in": int(rows_in) if rows_in is not None else None,
            "rows_out": int(rows_out) if rows_out is not None else None,
            "ts": ts or datetime.now(timezone.utc).isoformat(),
        }
        self.edges.append(edge)
        return edge

    # Readable alias used in pipeline-style code.
    add_edge = register

    def nodes(self) -> list[str]:
        """Sorted unique node names appearing as source or target."""
        names = set()
        for edge in self.edges:
            names.add(edge["source"])
            names.add(edge["target"])
        return sorted(names)

    def to_dict(self) -> dict:
        """Serialize as ``{"edges": [...], "nodes": [...]}``."""
        return {"edges": list(self.edges), "nodes": self.nodes()}

    def to_dataframe(self) -> pd.DataFrame:
        """Return the edges as a DataFrame (empty frame with columns if none)."""
        columns = ["source", "step", "target", "rows_in", "rows_out", "ts"]
        if not self.edges:
            return pd.DataFrame(columns=columns)
        return pd.DataFrame(self.edges, columns=columns)

    def __len__(self) -> int:
        return len(self.edges)


# Alias: the tracker *is* the DAG.
LineageDag = LineageTracker
Dag = LineageTracker


def build_lineage(edges: list[dict[str, Any]]) -> LineageTracker:
    """Build a tracker from a list of edge dicts."""
    tracker = LineageTracker()
    for edge in edges:
        tracker.register(
            edge["source"], edge["step"], edge["target"],
            rows_in=edge.get("rows_in"), rows_out=edge.get("rows_out"),
            ts=edge.get("ts"),
        )
    return tracker
