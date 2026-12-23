"""Calculate KPIs and turn them into numbered facts, the only thing a draft may quote."""
from __future__ import annotations

from dataclasses import asdict, dataclass

import duckdb
import pandas as pd


@dataclass
class Fact:
    id: str
    label: str                  # "Revenue", "Revenue in East"
    unit: str                   # number | count | pct
    value: float
    prior: float
    terms: list[str]            # a sentence citing this fact must use one of these words
    member: str = ""            # region or category the fact is about, if any
    share: float | None = None  # part of the total change this member adds, %
    material: bool = False

    @property
    def change(self) -> float:
        return self.value - self.prior

    @property
    def change_pct(self) -> float | None:
        return self.change / self.prior * 100 if self.prior else None

    @property
    def direction(self) -> str:
        return "up" if self.change > 0 else "down" if self.change < 0 else "flat"

    def as_dict(self) -> dict:
        return asdict(self) | {"change": round(self.change, 4), "direction": self.direction,
                               "change_pct": None if self.change_pct is None else round(self.change_pct, 4)}


def metric_values(df: pd.DataFrame, config: dict, by: str | None = None) -> pd.DataFrame:
    """Every KPI, from its one definition in review.yaml, in total or for each value of `by`."""
    exprs = ", ".join(f"{m['sql']} AS {k}" for k, m in config["metrics"].items())
    con = duckdb.connect()
    con.register("sales", df)
    sql = f"SELECT {by}, {exprs} FROM sales GROUP BY 1 ORDER BY 1" if by else f"SELECT {exprs} FROM sales"
    return con.execute(sql).df()


def month_rows(df: pd.DataFrame, month: str) -> pd.DataFrame:
    return df[df["date"].astype(str).str[:7] == month]


def drivers(now: pd.DataFrame, then: pd.DataFrame, by: str) -> pd.DataFrame:
    """Revenue change for each value of `by`. The changes add up to the total change."""
    out = pd.DataFrame({"now": now.groupby(by)["revenue"].sum(),
                        "then": then.groupby(by)["revenue"].sum()}).fillna(0.0)
    out["change"] = out["now"] - out["then"]
    return out.sort_values("change", ascending=False).rename_axis(by).reset_index()


def order_basket_split(now: dict, then: dict) -> tuple[float, float]:
    """Split the revenue change exactly into more orders and bigger baskets (midpoint method)."""
    d_orders = now["orders"] - then["orders"]
    d_basket = now["avg_order_value"] - then["avg_order_value"]
    return (d_orders * (now["avg_order_value"] + then["avg_order_value"]) / 2,
            d_basket * (now["orders"] + then["orders"]) / 2)


def _material(fact: Fact, limits: dict) -> bool:
    if fact.unit == "pct":
        return abs(fact.change) >= limits["pct_points"]
    return fact.change_pct is not None and abs(fact.change_pct) >= limits[f"{fact.unit}_pct"]


def build_review(rows: pd.DataFrame, history: pd.DataFrame, config: dict) -> dict:
    """Compare the review month with the prior month, using only regions whose file was loaded.

    Without that rule, a file that failed its checks would look like a fall in sales.
    """
    prior_all = month_rows(history, config["compare_to"])
    loaded = sorted(rows["region"].unique())
    expected = sorted(prior_all["region"].unique())
    if not loaded:
        raise ValueError("no region passed the feed checks, so there is nothing to review")
    prior = prior_all[prior_all["region"].isin(loaded)]
    now = metric_values(rows, config).iloc[0].to_dict()
    then = metric_values(prior, config).iloc[0].to_dict()

    facts: list[Fact] = []

    def add(**kw):
        fact = Fact(id=f"F{len(facts) + 1}", **kw)
        fact.material = _material(fact, config["materiality"])
        facts.append(fact)

    for key, m in config["metrics"].items():
        add(label=m["label"], unit=m["unit"], value=float(now[key]), prior=float(then[key]), terms=m["terms"])
    total_change = now["revenue"] - then["revenue"]
    revenue_terms = config["metrics"]["revenue"]["terms"]
    tables = {}
    for by in ("product_category", "region"):
        tables[by] = drivers(rows, prior, by)
        for r in tables[by].itertuples(index=False):
            name = getattr(r, by)
            add(label=f"Revenue in {name}", unit="number", value=float(r.now), prior=float(r.then),
                terms=revenue_terms, member=name, share=float(r.change / total_change * 100) if total_change else None)

    from_orders, from_basket = order_basket_split(now, then)
    naive_then = float(prior_all["revenue"].sum())
    return {"facts": facts, "tables": tables, "loaded": loaded,
            "excluded": [r for r in expected if r not in loaded],
            "expected_regions": len(expected), "from_orders": from_orders, "from_basket": from_basket,
            "naive_change_pct": (now["revenue"] / naive_then - 1) * 100}
