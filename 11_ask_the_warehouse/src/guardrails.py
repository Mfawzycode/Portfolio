"""Check model-written SQL before it runs.

Rules: exactly one SELECT statement, only semantic-layer tables (or CTEs defined in the query),
no personal columns, no table functions (no file or network access), and a row limit.
DuckDB's own parser does the work, so the checks see the query the engine will run.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import duckdb

BLOCKED_FUNCTIONS = {"getenv", "query", "query_table"}


@dataclass
class Verdict:
    ok: bool
    sql: str
    reasons: list[str] = field(default_factory=list)


def _walk(node, tables, ctes, columns, functions, table_functions):
    if isinstance(node, dict):
        if node.get("type") == "BASE_TABLE":
            tables.add(node["table_name"].lower())
        if node.get("type") == "TABLE_FUNCTION":
            table_functions.add(json.dumps(node.get("function", {}).get("function_name", "?")))
        if node.get("class") == "COLUMN_REF":
            columns.add(node["column_names"][-1].lower())
        if node.get("class") == "FUNCTION":
            functions.add(node.get("function_name", "").lower())
        for entry in node.get("cte_map", {}).get("map", []) if isinstance(node.get("cte_map"), dict) else []:
            ctes.add(entry["key"].lower())
        for v in node.values():
            _walk(v, tables, ctes, columns, functions, table_functions)
    elif isinstance(node, list):
        for v in node:
            _walk(v, tables, ctes, columns, functions, table_functions)


def check(sql: str, layer: dict) -> Verdict:
    sql = sql.strip().rstrip(";").strip()
    reasons = []
    parsed = json.loads(duckdb.connect().execute("SELECT json_serialize_sql(?)", [sql]).fetchone()[0])
    if parsed.get("error"):
        return Verdict(False, sql, [f"not a single SELECT statement ({parsed.get('error_message', 'parse error')})"])
    if len(parsed["statements"]) != 1:
        return Verdict(False, sql, ["exactly one statement is allowed"])

    tables, ctes, columns, functions, table_functions = set(), set(), set(), set(), set()
    _walk(parsed["statements"][0], tables, ctes, columns, functions, table_functions)

    allowed = {t.lower() for t in layer["tables"]}
    unknown = tables - allowed - ctes
    if unknown:
        reasons.append(f"unknown tables: {sorted(unknown)}")
    blocked = columns & {c.lower() for c in layer.get("blocked_columns", [])}
    if blocked:
        reasons.append(f"personal data columns are not available: {sorted(blocked)}")
    if table_functions:
        reasons.append("table functions (file or network access) are not allowed")
    bad_fn = {f for f in functions if f in BLOCKED_FUNCTIONS or f.startswith("read_")}
    if bad_fn:
        reasons.append(f"functions not allowed: {sorted(bad_fn)}")
    if reasons:
        return Verdict(False, sql, reasons)

    limit = layer.get("max_rows", 1000)
    return Verdict(True, f"SELECT * FROM (\n{sql}\n) AS q LIMIT {limit}")
