"""Ask the warehouse a question.

    python src/ask.py "Which region had the highest revenue?"
    python src/ask.py "Monthly profit trend" --backend ollama
"""
from __future__ import annotations

import argparse
import os
import sys

import duckdb

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guardrails  # noqa: E402
import nl2sql  # noqa: E402
import warehouse  # noqa: E402


def answer(question: str, backend, con, layer) -> dict:
    out = {"question": question, "backend": backend.name, "sql": None, "allowed": False,
           "reasons": [], "columns": [], "rows": []}
    sql = backend.generate(question)
    if not sql:
        out["reasons"] = ["the question can't be answered from the sales warehouse"]
        return out
    out["sql"] = sql
    verdict = guardrails.check(sql, layer)
    out["allowed"], out["reasons"] = verdict.ok, verdict.reasons
    if verdict.ok:
        try:
            cur = con.execute(verdict.sql)
        except duckdb.Error as err:      # valid SELECT, but e.g. a column that does not exist
            out["allowed"], out["reasons"] = False, [f"the SQL did not run: {str(err).splitlines()[0]}"]
            return out
        out["columns"] = [d[0] for d in cur.description]
        out["rows"] = [list(r) for r in cur.fetchall()]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("question")
    ap.add_argument("--backend", choices=["rules", "ollama"], default="rules")
    ap.add_argument("--model", default="qwen2.5-coder:7b")
    a = ap.parse_args()
    layer = warehouse.load_layer()
    con = warehouse.connect(layer)
    backend = nl2sql.RuleBackend(layer, con) if a.backend == "rules" else nl2sql.OllamaBackend(layer, a.model)
    r = answer(a.question, backend, con, layer)
    print(f"SQL:\n{r['sql']}\n")
    if not r["allowed"]:
        print("Blocked:", "; ".join(r["reasons"]))
        return
    print(" | ".join(r["columns"]))
    for row in r["rows"][:20]:
        print(" | ".join(str(v) for v in row))


if __name__ == "__main__":
    main()
