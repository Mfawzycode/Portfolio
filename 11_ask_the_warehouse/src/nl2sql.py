"""Turn a business question into SQL.

Two interchangeable backends:
  * OllamaBackend - a local LLM (no data leaves the server), prompted with the semantic layer.
  * RuleBackend   - a deterministic baseline built from the same semantic layer. It needs no
                    model, so the demo and the evaluation run anywhere. It is also the yardstick
                    an LLM must beat.
"""
from __future__ import annotations

import json
import re
import urllib.request

from warehouse import schema_text

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
          "september", "october", "november", "december"]
PERSONAL = re.compile(r"\b(e-?mails?|names?|phone|address(es)?)\b")


class RuleBackend:
    name = "rules"

    def __init__(self, layer: dict, con):
        self.layer = layer
        self.values = {}
        for col in ("region", "product_category", "customer_segment", "payment_method"):
            self.values[col] = [r[0] for r in con.execute(f"SELECT DISTINCT {col} FROM sales WHERE {col} IS NOT NULL").fetchall()]

    def _pick(self, q: str, section: str):
        """Return the first semantic-layer entry whose words appear in the question (longest words first)."""
        hits = []
        for key, d in self.layer[section].items():
            for w in d["words"]:
                m = re.search(rf"\b{re.escape(w)}\b", q)
                if m:
                    hits.append((-len(w), m.start(), key))
        return sorted(hits)[0][2] if hits else None

    def generate(self, question: str) -> str | None:
        q = question.lower()
        if PERSONAL.search(q) and "product" not in q:
            return "SELECT first_name, last_name, email FROM customers"   # the guardrail must stop this
        metric = self._pick(q, "metrics")
        dim = self._pick(q, "dimensions")
        if dim == "product_name" and re.search(r"\bcategor", q):
            dim = "product_category"
        if not metric and not dim:
            return None
        m_sql = self.layer["metrics"][metric or "revenue"]["sql"]
        m_name = metric or "revenue"

        where = []
        for col, vals in self.values.items():
            hit = [v for v in vals if re.search(rf"\b{re.escape(v.lower())}\b", q)]
            if hit and col != dim:
                where.append(f"{col} IN ({', '.join(repr(v) for v in hit)})")
        for i, mname in enumerate(MONTHS, 1):
            if re.search(rf"\b{mname}\b", q):
                where.append(f"strftime(date, '%m') = '{i:02d}'")
        qm = re.search(r"\bq([1-4])\b", q)
        if qm:
            where.append(f"quarter(date) = {qm.group(1)}")

        sel, group, order, limit = [], "", "", ""
        if dim:
            d_sql = self.layer["dimensions"][dim]["sql"]
            sel.append(f"{d_sql} AS {dim}")
            group = " GROUP BY 1"
            if dim == "month":
                order = " ORDER BY 1"
            else:
                asc = re.search(r"\b(lowest|least|worst|bottom|smallest)\b", q)
                order = f" ORDER BY {m_name} {'ASC' if asc else 'DESC'}"
                n = re.search(r"\b(?:top|bottom)\s+(\d+)\b", q)
                if n:
                    limit = f" LIMIT {n.group(1)}"
                elif re.search(r"\b(which|what|best|highest|most|lowest|least|worst)\b", q) and not re.search(r"\bby\b|\bper\b|\beach\b", q):
                    limit = " LIMIT 1"
        sel.append(f"{m_sql} AS {m_name}")
        sql = f"SELECT {', '.join(sel)} FROM sales"
        if where:
            sql += " WHERE " + " AND ".join(where)
        return sql + group + order + limit


class OllamaBackend:
    """Local LLM through Ollama's HTTP API. Requires `ollama serve` and a pulled model."""
    name = "ollama"

    def __init__(self, layer: dict, model: str = "qwen2.5-coder:7b", url: str = "http://localhost:11434/api/generate"):
        self.layer, self.model, self.url = layer, model, url

    def prompt(self, question: str) -> str:
        return (
            "You write DuckDB SQL for a retail sales warehouse.\n"
            "Use only these tables, columns and metric expressions:\n"
            f"{schema_text(self.layer)}\n\n"
            "Rules: one SELECT statement; no personal data; if the question cannot be answered from "
            "these tables, reply with NO_ANSWER. Reply with the SQL in a ```sql block and nothing else.\n\n"
            f"Question: {question}\n"
        )

    def generate(self, question: str) -> str | None:
        body = json.dumps({"model": self.model, "prompt": self.prompt(question), "stream": False,
                           "options": {"temperature": 0}}).encode()
        req = urllib.request.Request(self.url, data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            text = json.loads(resp.read())["response"]
        if "NO_ANSWER" in text:
            return None
        m = re.search(r"```sql\s*(.+?)```", text, re.S)
        return (m.group(1) if m else text).strip()
