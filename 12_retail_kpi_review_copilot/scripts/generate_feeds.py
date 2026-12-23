"""Build this demo's data from the portfolio's synthetic retail sample.

    python scripts/generate_feeds.py --source ../shared/data/sales_transactions.csv

The output is already in data/, so you only need this to rebuild it. The app never reads --source.
Customer identifiers are dropped, because no KPI here needs them.

Writes data/sales_history.csv (January to November 2024), one December file per region in
data/incoming/, and manifest.json with the row count and revenue each store system says it sent.
These problems are planted in the December files:
  East     the revenue column was renamed to net_sales
  Central  8 rows were sent twice
  West     one revenue value has a decimal slip (x10) and two test rows were left in
"""
import argparse
import json
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"
MONTH = "2024-12"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True)
    df = pd.read_csv(ap.parse_args().source).drop(columns="customer_id")
    month = df["date"].str[:7]
    (DATA / "incoming").mkdir(parents=True, exist_ok=True)
    df[month < MONTH].to_csv(DATA / "sales_history.csv", index=False, lineterminator="\n")

    manifest = {"month": MONTH, "files": []}
    for region, rows in df[month == MONTH].groupby("region"):
        name = f"sales_{region}_{MONTH}.csv"
        manifest["files"].append({"file": name, "region": region, "rows": len(rows),
                                  "revenue": round(float(rows["revenue"].sum()), 2)})
        out = rows.copy()
        if region == "East":
            out = out.rename(columns={"revenue": "net_sales"})
        elif region == "Central":
            out = pd.concat([out, out.iloc[20:28]])
        elif region == "West":
            out.loc[out.index[40], "revenue"] = round(out.loc[out.index[40], "revenue"] * 10, 2)
            test = out.iloc[:2].copy()
            test["transaction_id"] = ["TEST-0001", "TEST-0002"]
            test["product_name"] = "TEST ITEM"
            out = pd.concat([out, test])
        out.to_csv(DATA / "incoming" / name, index=False, lineterminator="\n")
    (DATA / "incoming" / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    main()
