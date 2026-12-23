"""Check the month's store files before any KPI is calculated.

A file with the wrong columns is quarantined whole. Bad rows are held back one by one and the rest
of the file is kept. Every file is then reconciled to the control total its store system sent.
"""
from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]


def load_config(path: Path | None = None) -> dict:
    return yaml.safe_load((path or ROOT / "config" / "review.yaml").read_text())


def load_history() -> pd.DataFrame:
    return pd.read_csv(ROOT / "data" / "sales_history.csv")


def load_incoming(folder: Path | None = None) -> tuple[dict, dict[str, bytes]]:
    """Return the manifest and the raw bytes of each file that arrived."""
    folder = folder or ROOT / "data" / "incoming"
    manifest = json.loads((folder / "manifest.json").read_text())
    names = [f["file"] for f in manifest["files"]]
    return manifest, {n: (folder / n).read_bytes() for n in names if (folder / n).exists()}


@dataclass
class FileCheck:
    file: str
    region: str
    status: str                       # accepted | rows held back | quarantined | missing
    sha256: str = ""
    rows_received: int = 0
    rows_loaded: int = 0
    control_revenue: float = 0.0
    loaded_revenue: float = 0.0
    findings: list[dict] = field(default_factory=list)
    suggested_mapping: dict | None = None
    needs_decision: bool = False

    @property
    def gap(self) -> float:
        return round(self.loaded_revenue - self.control_revenue, 2)


@dataclass
class FeedCheck:
    files: list[FileCheck]
    rows: pd.DataFrame                # rows that passed
    held_back: pd.DataFrame           # rows that did not, with the rule that stopped them


def _expected_revenue(df: pd.DataFrame) -> pd.Series:
    num = df[["quantity", "unit_price", "discount_percent"]].apply(pd.to_numeric, errors="coerce")
    return num["quantity"] * num["unit_price"] * (1 - num["discount_percent"])


def suggest_mapping(df: pd.DataFrame, cfg: dict) -> dict | None:
    """Suggest a fix for a renamed revenue column, only when the numbers prove it.

    The unexpected column must equal quantity x price x (1 - discount) on nearly every row.
    """
    expected = cfg["expected_columns"]
    missing = [c for c in expected if c not in df.columns]
    if missing != ["revenue"]:
        return None
    target = _expected_revenue(df)
    for col in (c for c in df.columns if c not in expected):
        values = pd.to_numeric(df[col], errors="coerce")
        match = float(((values - target).abs() <= cfg["recompute_tolerance"]).mean())
        if match >= cfg["mapping_min_match"]:
            return {"from": col, "to": "revenue", "match": round(match, 4)}
    return None


def _row_problems(df: pd.DataFrame, region: str, month: str, known: dict, cfg: dict) -> pd.Series:
    """Name the first rule each row breaks, or an empty string."""
    num = df[cfg["numeric_columns"]]
    rules = [
        ("not a number", num.isna().any(axis=1)),
        ("wrong month", df["date"].astype(str).str[:7] != month),
        ("wrong region", df["region"] != region),
        ("repeated transaction", df.duplicated("transaction_id")),
        *[(f"unknown {col.replace('_', ' ')}", ~df[col].isin(values)) for col, values in known.items()],
        ("quantity or price not positive", (num["quantity"] <= 0) | (num["unit_price"] <= 0)),
        ("revenue does not match quantity, price and discount",
         (num["revenue"] - _expected_revenue(df)).abs() > cfg["recompute_tolerance"]),
        ("profit does not equal revenue minus cost",
         (num["revenue"] - num["cost"] - num["profit"]).abs() > cfg["recompute_tolerance"]),
    ]
    problem = pd.Series("", index=df.index)
    for name, broken in rules:
        problem = problem.mask((problem == "") & broken, name)
    return problem


def check_feeds(manifest: dict, files: dict[str, bytes], history: pd.DataFrame, config: dict,
                mappings: dict[str, dict] | None = None) -> FeedCheck:
    """Check every expected file. `mappings` holds column fixes a reviewer approved, by file name."""
    cfg, mappings = config["feed"], mappings or {}
    known = {c: set(history[c]) for c in cfg["known_value_columns"]}
    results, good, bad = [], [], []

    for spec in manifest["files"]:
        name, region = spec["file"], spec["region"]
        fc = FileCheck(name, region, "accepted", control_revenue=spec["revenue"])
        results.append(fc)
        if name not in files:
            fc.status, fc.needs_decision = "missing", True
            fc.findings.append({"rule": "file not received", "rows": spec["rows"]})
            continue

        fc.sha256 = hashlib.sha256(files[name]).hexdigest()
        try:
            df = pd.read_csv(io.BytesIO(files[name]))
        except (ValueError, UnicodeDecodeError) as err:    # empty, malformed or not text
            fc.status, fc.needs_decision = "quarantined", True
            fc.findings.append({"rule": f"file can't be read ({err})", "rows": spec["rows"]})
            continue
        fc.rows_received = len(df)
        if name in mappings:
            df = df.rename(columns={mappings[name]["from"]: mappings[name]["to"]})

        missing = sorted(set(cfg["expected_columns"]) - set(df.columns))
        extra = sorted(set(df.columns) - set(cfg["expected_columns"]))
        if missing or extra:
            fc.status, fc.needs_decision = "quarantined", True
            fc.findings.append({"rule": f"missing column {', '.join(missing) or 'none'}; unexpected {', '.join(extra) or 'none'}", "rows": len(df)})
            fc.suggested_mapping = suggest_mapping(df, cfg)
            continue

        df = df[cfg["expected_columns"]].copy()
        for c in cfg["numeric_columns"]:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        problem = _row_problems(df, region, manifest["month"], known, cfg)
        ok = df[problem == ""]
        for rule, n in problem[problem != ""].value_counts().items():
            fc.findings.append({"rule": rule, "rows": int(n)})
        if len(ok) < len(df):
            fc.status = "rows held back"
            bad.append(df[problem != ""].assign(file=name, problem=problem[problem != ""]))
        fc.rows_loaded, fc.loaded_revenue = len(ok), round(float(ok["revenue"].sum()), 2)
        if abs(fc.gap) > abs(fc.control_revenue) * cfg["control_gap_tolerance_pct"] / 100:
            fc.needs_decision = True
            fc.findings.append({"rule": f"control total off by {fc.gap:,.2f}", "rows": 0})
        good.append(ok)

    empty = pd.DataFrame(columns=cfg["expected_columns"])
    return FeedCheck(results, pd.concat(good, ignore_index=True) if good else empty,
                     pd.concat(bad, ignore_index=True) if bad else empty.assign(file=None, problem=None))
