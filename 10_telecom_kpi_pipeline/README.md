# Telecom KPI validation pipeline

A regulator-style pipeline that takes daily KPI files from mobile operators, checks them,
and publishes monthly KPIs that are **recomputed from raw counters** and **traceable to the
exact files** that produced them. Built with Python and DuckDB.

Showcase page: https://mfawzycode.github.io/Portfolio/projects/demo-telecom-kpi-pipeline.html

> All data is synthetic. "Operator A/B/C" are fictional.

## What it does

```
data/incoming/*.csv ──► bronze  (as received + SHA-256 per file)
                    ──► checks  (batch rules, row rules, KPI recompute, missing files)
                    ──► silver  (typed rows that passed)        quarantine ◄── failed batches / rows
                    ──► gold    (monthly CSSR, drop rate, availability per operator)
                    ──► SLA compliance · lineage · run report
```

| Check | Level | What happens |
|---|---|---|
| Schema matches `expected_columns` | batch | whole file quarantined |
| No duplicate (date, operator, cell) | batch | whole file quarantined |
| All 40 cells present | batch | whole file quarantined |
| Counters non-negative, success ≤ attempts, drops ≤ success | row | bad rows quarantined, rest kept |
| Reported CSSR within 0.2 pp of CSSR from counters | row | warning, operator to explain |
| One file per operator per day | run | missing submission logged |

Rules and SLA targets live in [`config/rules.yaml`](config/rules.yaml).

## Result of the sample run (October 2026)

92 files and 3,686 rows were received. 2 files were quarantined (duplicates; schema drift), 2 rows were
rejected (negative counters) and 1 file was missing. 3,598 rows reached silver.

| Operator | CSSR | Drop rate | Availability | Days used | SLA |
|---|---|---|---|---|---|
| A | 99.07% | 0.89% | 99.97% | 31/31 | met; reported CSSR inflated on 5 Oct (warning) |
| B | 98.88% | 0.89% | **99.57%** | 30/31 | **availability missed** (core outage, 14 Oct); 30 Oct file missing |
| C | 98.69% | 0.90% | 99.97% | 29/31 | met on KPIs; 2 files quarantined |

Outputs are in [`outputs/`](outputs): `kpi_monthly.csv`, `sla_compliance.csv`, `findings.csv`,
`lineage.csv` (every gold figure → batch IDs → file hashes) and `run_report.json`.

## Run it

```bash
cd 10_telecom_kpi_pipeline
pip install -r requirements.txt
python scripts/generate_feeds.py     # writes 92 operator files with planted issues
python src/pipeline.py               # runs the pipeline, writes outputs/
python -m pytest -q tests            # 8 tests for the rules, the recompute and lineage
```

## How this maps to production

DuckDB stands in for the lakehouse engine. In production, the same layers run on Spark with
Apache Iceberg tables and Trino for queries. The file hash and batch ID used for lineage become
Iceberg snapshot IDs, and findings go back to operators automatically.
