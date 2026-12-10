import csv
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import pipeline  # noqa: E402

RULES = pipeline.load_rules()
COLS = RULES["expected_columns"]


def write_feed(folder, op, day, rows=None, cols=None, cells=None):
    cells = cells or RULES["expected_cells_per_operator"]
    rows = rows if rows is not None else [
        {"date": f"2026-10-{day:02d}", "operator": f"Operator {op}", "cell_id": f"{op}-{c:03d}", "technology": "4G",
         "call_setup_attempts": 1000, "call_setup_success": 990, "call_drops": 9, "unavailable_minutes": 0,
         "reported_cssr": 99.0} for c in range(1, cells + 1)]
    path = os.path.join(folder, f"operator_{op}_202610{day:02d}.csv")
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols or COLS)
        w.writeheader()
        w.writerows(rows)
    return path


@pytest.fixture
def con():
    return pipeline.connect()


def status_and_rules(con, path):
    b = pipeline.ingest_file(con, path)
    status = pipeline.validate_batch(con, "test", b, RULES)
    rules = {r[0] for r in con.execute("SELECT rule FROM findings WHERE batch_id=?", [b]).fetchall()}
    return status, rules


def test_clean_batch_is_accepted(tmp_path, con):
    assert status_and_rules(con, write_feed(tmp_path, "A", 1)) == ("accepted", set())


def test_schema_drift_quarantines_batch(tmp_path, con):
    cols = [("drops" if c == "call_drops" else c) for c in COLS]
    rows = [{("drops" if k == "call_drops" else k): v for k, v in r.items()} for r in
            [{"date": "2026-10-01", "operator": "Operator A", "cell_id": f"A-{c:03d}", "technology": "4G",
              "call_setup_attempts": 1000, "call_setup_success": 990, "call_drops": 9,
              "unavailable_minutes": 0, "reported_cssr": 99.0} for c in range(1, 41)]]
    status, rules = status_and_rules(con, write_feed(tmp_path, "A", 1, rows=rows, cols=cols))
    assert status == "quarantined" and "schema_match" in rules


def test_duplicates_quarantine_batch(tmp_path, con):
    path = write_feed(tmp_path, "C", 9)
    with open(path) as fh:
        lines = fh.read().splitlines()
    with open(path, "a") as fh:
        fh.write("\n".join(lines[1:4]) + "\n")
    status, rules = status_and_rules(con, path)
    assert status == "quarantined" and "duplicate_rows" in rules


def test_missing_cells_quarantine_batch(tmp_path, con):
    status, rules = status_and_rules(con, write_feed(tmp_path, "B", 2, cells=30))
    assert status == "quarantined" and "row_completeness" in rules


def test_negative_counter_rejects_only_that_row(tmp_path, con):
    path = write_feed(tmp_path, "A", 21)
    rows = list(csv.DictReader(open(path)))
    rows[0]["call_drops"] = "-5"
    write_feed(tmp_path, "A", 21, rows=rows)
    status, rules = status_and_rules(con, path)
    assert status == "accepted_with_rejects" and "non_negative" in rules
    pipeline.build_silver(con)
    assert con.execute("SELECT COUNT(*) FROM silver_cell_day").fetchone()[0] == 39


def test_inflated_reported_cssr_raises_warning(tmp_path, con):
    path = write_feed(tmp_path, "A", 5)
    rows = list(csv.DictReader(open(path)))
    for r in rows:
        r["reported_cssr"] = "99.9"          # counters say 99.0
    write_feed(tmp_path, "A", 5, rows=rows)
    status, rules = status_and_rules(con, path)
    assert status == "accepted" and "reported_cssr_mismatch" in rules


def test_gold_kpis_are_recomputed_from_counters(tmp_path, con):
    b = pipeline.ingest_file(con, write_feed(tmp_path, "A", 1))
    pipeline.validate_batch(con, "test", b, RULES)
    pipeline.build_silver(con)
    pipeline.build_gold(con, RULES, days_in_month=1)
    cssr, drop, avail = con.execute("SELECT cssr_pct, drop_rate_pct, availability_pct FROM gold_kpi_monthly").fetchone()
    assert cssr == pytest.approx(99.0) and drop == pytest.approx(9 / 990 * 100, abs=1e-3) and avail == 100.0


def test_full_run_flags_missing_day_and_keeps_lineage(tmp_path):
    for d in (1, 2):
        write_feed(tmp_path, "A", d)
    write_feed(tmp_path, "B", 1)                  # B day 2 is missing
    report = pipeline.run(incoming=str(tmp_path), out_dir=str(tmp_path / "out"))
    missing = [f for f in report["findings"] if f["rule"] == "missing_submission"]
    assert any("Operator B 2026-10-02" in f["detail"] for f in missing)
    lineage = list(csv.DictReader(open(tmp_path / "out" / "lineage.csv")))
    assert sum(int(r["rows_used"]) for r in lineage) == report["rows_in_silver"]
