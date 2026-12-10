"""Load the semantic layer and a read-only DuckDB warehouse built from it."""
from __future__ import annotations

import os

import duckdb
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))


def load_layer(path: str | None = None) -> dict:
    with open(path or os.path.join(ROOT, "config", "semantic_layer.yaml")) as fh:
        return yaml.safe_load(fh)


def connect(layer: dict) -> duckdb.DuckDBPyConnection:
    """Create one table per semantic-layer table, with only the documented columns.

    Blocked (personal) columns are never loaded, so no query can return them.
    """
    con = duckdb.connect()
    for name, t in layer["tables"].items():
        src = os.path.normpath(os.path.join(ROOT, t["source"]))
        cols = ", ".join(c for c in t["columns"] if c not in layer.get("blocked_columns", []))
        con.execute(f"CREATE TABLE {name} AS SELECT {cols} FROM read_csv_auto(?)", [src])
    # Defence in depth: after loading, the session can no longer read or write files.
    con.execute("SET enable_external_access = false")
    con.execute("SET lock_configuration = true")
    return con


def schema_text(layer: dict) -> str:
    """Compact description of tables, columns and metric definitions, for the model prompt."""
    lines = []
    for name, t in layer["tables"].items():
        lines.append(f"TABLE {name} -- {t['description']}")
        lines += [f"  {c}: {d}" for c, d in t["columns"].items()]
    lines.append("METRICS (use these exact expressions):")
    lines += [f"  {m}: {d['sql']}" for m, d in layer["metrics"].items()]
    return "\n".join(lines)
