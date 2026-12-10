"""
Telecom KPI validation pipeline (DuckDB).

    incoming CSV files ─► bronze (as received, with file hash)
                       ─► validation (batch rules, row rules, KPI recompute)
                       ─► silver (typed rows that passed)  + quarantine
                       ─► gold (monthly KPIs per operator, recomputed from counters)
                       ─► SLA compliance + lineage + run report

Run:  python src/pipeline.py            (after scripts/generate_feeds.py)
"""
from __future__ import annotations

import csv
import glob
import hashlib
import json
import os
import re
import uuid
from datetime import date, datetime, timedelta, timezone

import duckdb
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
NUMERIC = ["call_setup_attempts", "call_setup_success", "call_drops", "unavailable_minutes", "reported_cssr"]
FILE_RE = re.compile(r"operator_([A-Z])_(\d{8})\.csv$")


# --------------------------------------------------------------------------- setup
def load_rules(path: str | None = None) -> dict:
    with open(path or os.path.join(ROOT, "config", "rules.yaml")) as fh:
        return yaml.safe_load(fh)


def connect(db_path: str = ":memory:") -> duckdb.DuckDBPyConnection:
    con = duckdb.connect(db_path)
    con.execute("""
        CREATE TABLE IF NOT EXISTS bronze_batches (
            batch_id VARCHAR PRIMARY KEY, operator VARCHAR, feed_date DATE, source_file VARCHAR,
            sha256 VARCHAR, row_count INTEGER, header VARCHAR, loaded_at TIMESTAMP);
        CREATE TABLE IF NOT EXISTS bronze_rows (
            batch_id VARCHAR, date VARCHAR, operator VARCHAR, cell_id VARCHAR, technology VARCHAR,
            call_setup_attempts VARCHAR, call_setup_success VARCHAR, call_drops VARCHAR,
            unavailable_minutes VARCHAR, reported_cssr VARCHAR);
        CREATE TABLE IF NOT EXISTS findings (
            run_id VARCHAR, batch_id VARCHAR, level VARCHAR, severity VARCHAR,
            rule VARCHAR, detail VARCHAR, rows_affected INTEGER);
        CREATE TABLE IF NOT EXISTS batch_status (batch_id VARCHAR PRIMARY KEY, status VARCHAR);
    """)
    return con


# --------------------------------------------------------------------------- bronze
def ingest_file(con, path: str) -> str:
    """Land one file as received. Returns its batch_id (operator + date + hash prefix)."""
    raw = open(path, "rb").read()
    sha = hashlib.sha256(raw).hexdigest()
    m = FILE_RE.search(os.path.basename(path))
    op, d = m.group(1), datetime.strptime(m.group(2), "%Y%m%d").date()
    batch_id = f"{op}-{d:%Y%m%d}-{sha[:8]}"
    rows = list(csv.DictReader(raw.decode().splitlines()))
    header = list(rows[0].keys()) if rows else []
    con.execute("INSERT OR REPLACE INTO bronze_batches VALUES (?,?,?,?,?,?,?,?)",
                [batch_id, f"Operator {op}", d, os.path.basename(path), sha, len(rows), ",".join(header),
                 datetime.now(timezone.utc).replace(tzinfo=None)])
    cols = ["date", "operator", "cell_id", "technology"] + NUMERIC[:-1] + ["reported_cssr"]
    con.executemany("INSERT INTO bronze_rows VALUES (?,?,?,?,?,?,?,?,?,?)",
                    [[batch_id] + [r.get(c) for c in cols] for r in rows])
    return batch_id


# --------------------------------------------------------------------------- validation
def validate_batch(con, run_id: str, batch_id: str, rules: dict) -> str:
    """Apply batch and row rules. Returns the batch status and records every finding."""
    def find(level, severity, rule, detail, n):
        con.execute("INSERT INTO findings VALUES (?,?,?,?,?,?,?)", [run_id, batch_id, level, severity, rule, detail, int(n)])

    header, n_rows = con.execute("SELECT header, row_count FROM bronze_batches WHERE batch_id=?", [batch_id]).fetchone()
    br = rules["batch_rules"]
    failed = False

    if br["schema_match"] and header.split(",") != rules["expected_columns"]:
        missing = sorted(set(rules["expected_columns"]) - set(header.split(",")))
        extra = sorted(set(header.split(",")) - set(rules["expected_columns"]))
        find("batch", "error", "schema_match", f"missing {missing}, unexpected {extra}", n_rows)
        failed = True

    dups = con.execute("""SELECT COALESCE(SUM(c - 1), 0) FROM (SELECT COUNT(*) c FROM bronze_rows
                          WHERE batch_id=? GROUP BY date, operator, cell_id HAVING COUNT(*) > 1)""", [batch_id]).fetchone()[0]
    if dups > br["max_duplicate_rows"]:
        find("batch", "error", "duplicate_rows", f"{dups} repeated (date, operator, cell_id) rows", dups)
        failed = True

    distinct_cells = con.execute("SELECT COUNT(DISTINCT cell_id) FROM bronze_rows WHERE batch_id=?", [batch_id]).fetchone()[0]
    completeness = distinct_cells / rules["expected_cells_per_operator"]
    if completeness < br["min_row_completeness"]:
        find("batch", "error", "row_completeness", f"{distinct_cells} of {rules['expected_cells_per_operator']} cells", distinct_cells)
        failed = True

    if failed:
        con.execute("INSERT OR REPLACE INTO batch_status VALUES (?, 'quarantined')", [batch_id])
        return "quarantined"

    # Row rules, on typed values
    rr = rules["row_rules"]
    typed = f"""SELECT *, TRY_CAST(call_setup_attempts AS BIGINT) a, TRY_CAST(call_setup_success AS BIGINT) s,
                TRY_CAST(call_drops AS BIGINT) d, TRY_CAST(unavailable_minutes AS BIGINT) u,
                TRY_CAST(reported_cssr AS DOUBLE) r FROM bronze_rows WHERE batch_id='{batch_id}'"""
    bad_conditions = {
        "non_negative": "a < 0 OR s < 0 OR d < 0 OR u < 0",
        "success_le_attempts": "s > a",
        "drops_le_success": "d > s",
        "max_unavailable_minutes": f"u > {rr['max_unavailable_minutes']}",
        "type_cast": "a IS NULL OR s IS NULL OR d IS NULL OR u IS NULL OR r IS NULL",
    }
    rejected = 0
    for rule, cond in bad_conditions.items():
        n = con.execute(f"SELECT COUNT(*) FROM ({typed}) WHERE {cond}").fetchone()[0]
        if n:
            find("row", "error", rule, f"{n} rows quarantined", n)
            rejected += n

    # KPI recompute: operator-reported CSSR vs CSSR from its own counters
    tol = rules["recompute_tolerance_pp"]
    n_mis, worst = con.execute(f"""SELECT COUNT(*), MAX(ABS(r - s * 100.0 / a)) FROM ({typed})
                                   WHERE a > 0 AND s >= 0 AND ABS(r - s * 100.0 / a) > {tol}""").fetchone()
    if n_mis:
        find("row", "warning", "reported_cssr_mismatch",
             f"{n_mis} rows differ from recomputed CSSR by up to {worst:.2f} pp (tolerance {tol})", n_mis)

    status = "accepted_with_rejects" if rejected else "accepted"
    con.execute("INSERT OR REPLACE INTO batch_status VALUES (?, ?)", [batch_id, status])
    return status


def check_submissions(con, run_id: str, rules: dict, start: date, end: date) -> None:
    """Run-level rule: one file per operator per day."""
    ops = [r[0] for r in con.execute("SELECT DISTINCT operator FROM bronze_batches ORDER BY 1").fetchall()]
    got = {(o, d) for o, d in con.execute("SELECT operator, feed_date FROM bronze_batches").fetchall()}
    d = start
    while d <= end:
        for o in ops:
            if (o, d) not in got:
                con.execute("INSERT INTO findings VALUES (?,?,?,?,?,?,?)",
                            [run_id, None, "run", "error", "missing_submission", f"{o} {d.isoformat()} not received", 0])
        d += timedelta(days=1)


# --------------------------------------------------------------------------- silver / gold
def build_silver(con) -> None:
    con.execute("""
        CREATE OR REPLACE TABLE silver_cell_day AS
        SELECT b.batch_id, CAST(b.date AS DATE) date, b.operator, b.cell_id, b.technology,
               CAST(call_setup_attempts AS BIGINT) attempts, CAST(call_setup_success AS BIGINT) success,
               CAST(call_drops AS BIGINT) drops, CAST(unavailable_minutes AS BIGINT) unavailable_minutes,
               CAST(reported_cssr AS DOUBLE) reported_cssr
        FROM bronze_rows b JOIN batch_status s USING (batch_id)
        WHERE s.status <> 'quarantined'
          AND TRY_CAST(call_setup_attempts AS BIGINT) >= 0 AND TRY_CAST(call_setup_success AS BIGINT) >= 0
          AND TRY_CAST(call_drops AS BIGINT) >= 0 AND TRY_CAST(unavailable_minutes AS BIGINT) BETWEEN 0 AND 1440
          AND TRY_CAST(call_setup_success AS BIGINT) <= TRY_CAST(call_setup_attempts AS BIGINT)
          AND TRY_CAST(call_drops AS BIGINT) <= TRY_CAST(call_setup_success AS BIGINT)
          AND TRY_CAST(reported_cssr AS DOUBLE) IS NOT NULL
    """)


def build_gold(con, rules: dict, days_in_month: int) -> None:
    sla = rules["sla"]
    con.execute(f"""
        CREATE OR REPLACE TABLE gold_kpi_monthly AS
        SELECT operator, strftime(date, '%Y-%m') AS month,
               ROUND(SUM(success) * 100.0 / SUM(attempts), 3)                         AS cssr_pct,
               ROUND(SUM(drops) * 100.0 / SUM(success), 3)                            AS drop_rate_pct,
               ROUND(100.0 - SUM(unavailable_minutes) * 100.0 / (COUNT(*) * 1440), 3) AS availability_pct,
               ROUND(SUM(reported_cssr * attempts) / SUM(attempts), 3)                AS reported_cssr_pct,
               COUNT(DISTINCT date) AS days_used, {days_in_month} AS days_in_month,
               COUNT(*) AS cell_days
        FROM silver_cell_day GROUP BY ALL ORDER BY operator
    """)
    con.execute(f"""
        CREATE OR REPLACE TABLE gold_sla AS
        SELECT operator, month,
               cssr_pct >= {sla['cssr_min']}               AS cssr_ok,
               drop_rate_pct <= {sla['drop_rate_max']}     AS drop_ok,
               availability_pct >= {sla['availability_min']} AS availability_ok,
               days_used = days_in_month                   AS data_complete
        FROM gold_kpi_monthly ORDER BY operator
    """)


def build_lineage(con, run_id: str) -> None:
    """Every gold figure links to the batches (and file hashes) that produced it."""
    con.execute(f"""
        CREATE OR REPLACE TABLE lineage AS
        SELECT '{run_id}' AS run_id, s.operator, strftime(s.date, '%Y-%m') AS month,
               b.batch_id, b.source_file, b.sha256, COUNT(*) AS rows_used
        FROM silver_cell_day s JOIN bronze_batches b USING (batch_id)
        GROUP BY ALL ORDER BY s.operator, b.batch_id
    """)


# --------------------------------------------------------------------------- run
def run(incoming: str | None = None, out_dir: str | None = None, rules: dict | None = None) -> dict:
    rules = rules or load_rules()
    incoming = incoming or os.path.join(ROOT, "data", "incoming")
    out_dir = out_dir or os.path.join(ROOT, "outputs")
    os.makedirs(out_dir, exist_ok=True)
    run_id = f"run-{datetime.now(timezone.utc):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:6]}"
    con = connect()

    files = sorted(glob.glob(os.path.join(incoming, "operator_*.csv")))
    batches = [ingest_file(con, f) for f in files]
    statuses = {b: validate_batch(con, run_id, b, rules) for b in batches}
    first = con.execute("SELECT MIN(feed_date) FROM bronze_batches").fetchone()[0]
    start = first.replace(day=1)                                                          # month start
    end = (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)  # month end
    check_submissions(con, run_id, rules, start, end)
    build_silver(con)
    build_gold(con, rules, (end - start).days + 1)
    build_lineage(con, run_id)

    for table, name in [("gold_kpi_monthly", "kpi_monthly"), ("gold_sla", "sla_compliance"),
                        ("findings", "findings"), ("lineage", "lineage")]:
        con.execute(f"COPY (SELECT * FROM {table}) TO '{os.path.join(out_dir, name + '.csv')}' (HEADER)")

    report = {
        "run_id": run_id,
        "files_received": len(files),
        "batches": {s: sum(1 for v in statuses.values() if v == s) for s in ("accepted", "accepted_with_rejects", "quarantined")},
        "rows_received": con.execute("SELECT COUNT(*) FROM bronze_rows").fetchone()[0],
        "rows_in_silver": con.execute("SELECT COUNT(*) FROM silver_cell_day").fetchone()[0],
        "findings": [dict(zip(["batch_id", "level", "severity", "rule", "detail"], r)) for r in
                     con.execute("SELECT batch_id, level, severity, rule, detail FROM findings ORDER BY level, batch_id").fetchall()],
        "kpis": [dict(zip([c[0] for c in con.description], r)) for r in con.execute("SELECT * FROM gold_kpi_monthly").fetchall()],
        "sla": [dict(zip([c[0] for c in con.description], r)) for r in con.execute("SELECT * FROM gold_sla").fetchall()],
    }
    with open(os.path.join(out_dir, "run_report.json"), "w") as fh:
        json.dump(report, fh, indent=2, default=str)
    return report


if __name__ == "__main__":
    r = run()
    print(f"{r['run_id']}: {r['files_received']} files, batches {r['batches']}, "
          f"{r['rows_in_silver']}/{r['rows_received']} rows to silver, {len(r['findings'])} findings")
    for k in r["kpis"]:
        print(f"  {k['operator']}: CSSR {k['cssr_pct']}%  drop {k['drop_rate_pct']}%  availability {k['availability_pct']}%  "
              f"(days {k['days_used']}/{k['days_in_month']})")
    for f in r["findings"]:
        print(f"  [{f['severity']}] {f['rule']}: {f['batch_id'] or ''} {f['detail']}")
