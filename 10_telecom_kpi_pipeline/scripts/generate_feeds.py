"""
Generate synthetic daily KPI feeds from three fictional mobile operators for October 2026.

Each file is one operator-day: one row per cell with raw counters plus the CSSR the
operator itself reports. A few realistic problems are planted on purpose:

  * Operator B, 14 Oct: a real core outage (valid data, it should break the SLA)
  * Operator A, 05 Oct: reported CSSR inflated versus its own counters
  * Operator C, 09 Oct: duplicated rows
  * Operator A, 21 Oct: negative counters on two cells
  * Operator C, 27 Oct: schema drift (column renamed)
  * Operator B, 30 Oct: file missing (late submission)
"""
import csv
import os
import random
from datetime import date, timedelta

OUT = os.path.join(os.path.dirname(__file__), "..", "data", "incoming")
OPERATORS = {"A": 0.991, "B": 0.989, "C": 0.987}   # baseline setup success
CELLS = 40
COLUMNS = ["date", "operator", "cell_id", "technology", "call_setup_attempts",
           "call_setup_success", "call_drops", "unavailable_minutes", "reported_cssr"]


def make_rows(day, op, rng):
    rows = []
    for c in range(1, CELLS + 1):
        attempts = rng.randint(1800, 5200)
        success = int(attempts * min(0.999, rng.gauss(OPERATORS[op], 0.002)))
        drops = int(success * max(0.0, rng.gauss(0.009, 0.002)))
        unavailable = 0 if rng.random() > 0.05 else rng.randint(1, 15)
        if op == "B" and day.day == 14 and c <= 36:      # core outage, 3 h 20 min
            unavailable = 200
        cssr = round(success / attempts * 100, 2)
        if op == "A" and day.day == 5:                   # inflated reporting
            cssr = round(min(99.99, cssr + 0.9), 2)
        rows.append({"date": day.isoformat(), "operator": f"Operator {op}", "cell_id": f"{op}-{c:03d}",
                     "technology": "4G", "call_setup_attempts": attempts, "call_setup_success": success,
                     "call_drops": drops, "unavailable_minutes": unavailable, "reported_cssr": cssr})
    if op == "C" and day.day == 9:                       # duplicates
        rows += rows[:6]
    if op == "A" and day.day == 21:                      # negative counters
        rows[3]["call_drops"] = -12
        rows[17]["call_setup_success"] = -1
    return rows


def main(seed=2026):
    rng = random.Random(seed)
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        os.remove(os.path.join(OUT, f))
    day = date(2026, 10, 1)
    written = 0
    while day.month == 10:
        for op in OPERATORS:
            if op == "B" and day.day == 30:              # late file
                continue
            rows = make_rows(day, op, rng)
            cols = list(COLUMNS)
            if op == "C" and day.day == 27:              # schema drift
                cols[cols.index("call_drops")] = "drops"
                for r in rows:
                    r["drops"] = r.pop("call_drops")
            path = os.path.join(OUT, f"operator_{op}_{day:%Y%m%d}.csv")
            with open(path, "w", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=cols)
                w.writeheader()
                w.writerows(rows)
            written += 1
        day += timedelta(days=1)
    print(f"wrote {written} files to {os.path.normpath(OUT)}")


if __name__ == "__main__":
    main()
