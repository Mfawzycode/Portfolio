"""Measure how a language model drafts reviews, on 20 review situations.

    python eval/run_model_eval.py --model qwen2.5:7b
    python eval/run_model_eval.py --rules            # the rule-based draft, for comparison

The situations are each month from March to November 2024 against the month before, once with every
region and once with one region missing, and December before and after the East file is fixed. February
was used to write the prompt, so it is not scored. For each situation it records:
  first try    the model's first draft passed every check
  after retry  it passed once it was shown what failed
  complete     the accepted draft covers the scope, revenue, margin, a category and a region
Server, model and key come from COPILOT_BASE_URL, COPILOT_MODEL and COPILOT_API_KEY, as in the app.
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from copilot import draft, feeds, kpis  # noqa: E402
from copilot.verify import FACT_ID  # noqa: E402


def situations(first_month: int = 3):
    """Yield a name, the review facts and the config for each situation."""
    config, history = feeds.load_config(), feeds.load_history()
    regions = sorted(history["region"].unique())
    for i in range(first_month, 12):
        month, prior = f"2024-{i:02d}", f"2024-{i - 1:02d}"
        rows, gone = kpis.month_rows(history, month), regions[i % len(regions)]
        cfg = {**config, "review_month": month, "compare_to": prior}
        yield f"{month}, all regions", kpis.build_review(rows, history, cfg), cfg
        yield f"{month}, {gone} missing", kpis.build_review(rows[rows["region"] != gone], history, cfg), cfg
    manifest, files = feeds.load_incoming()
    first = feeds.check_feeds(manifest, files, history, config)
    yield "2024-12, East quarantined", kpis.build_review(first.rows, history, config), config
    fixes = {f.file: f.suggested_mapping for f in first.files if f.suggested_mapping}
    fixed = feeds.check_feeds(manifest, files, history, config, fixes)
    yield "2024-12, East fixed", kpis.build_review(fixed.rows, history, config), config


def is_complete(text: str, review: dict) -> bool:
    cited = set(FACT_ID.findall(" ".join(re.findall(r"\[[^\]]*\]", text))))
    ids = {f.label: f.id for f in review["facts"]}
    regions = set(review["tables"]["region"]["region"])
    split = {True: set(), False: set()}
    for f in review["facts"]:
        if f.member:
            split[f.member in regions].add(f.id)
    return ({"SCOPE", ids["Revenue"], ids["Margin"]} <= cited
            and bool(cited & split[True]) and bool(cited & split[False]))


def kind(reason: str) -> str:
    """Group a failed check, so the report shows what the model gets wrong."""
    for pattern, label in [("is not a figure", "wrong figure"), ("says it went|, but it went", "wrong direction"),
                           ("no citation|says something moved", "missing citation"), ("does not name", "wrong KPI, region or category"),
                           ("is not about", "wrong KPI, region or category"), ("claims a cause", "claimed cause"),
                           ("left out|scope", "scope"), ("does not report", "left out a headline KPI"), ("does not exist", "invented citation")]:
        if re.search(pattern, reason):
            return label
    return "other"


def run(backend) -> dict:
    results = []
    for name, review, config in situations():
        attempts, problems = [], None
        for _ in range(1 if isinstance(backend, draft.RuleBackend) else 2):
            start = time.monotonic()
            text = backend.draft(review, config, problems)
            problems = draft.check_model_draft(text, review, config)
            attempts.append({"seconds": round(time.monotonic() - start, 1), "text": text,
                             "problems": [{"kind": kind(p.reason), "reason": p.reason, "text": p.text} for p in problems]})
            if text.strip() and not problems:
                break
        passed = bool(text.strip()) and not problems
        results.append({"situation": name, "passed": passed, "attempts": attempts,
                        "complete": passed and is_complete(text, review)})
        print(f"{'PASS' if passed else 'FAIL'} in {len(attempts)}  {'complete' if results[-1]['complete'] else '-':8}  "
              f"{sum(a['seconds'] for a in attempts):6.1f}s  {name}", flush=True)

    kinds: dict[str, int] = {}
    for r in results:
        for p in r["attempts"][0]["problems"]:
            kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    usage = [u for u in getattr(backend, "usage", []) if u]
    seconds = sorted(a["seconds"] for r in results for a in r["attempts"])
    return {"backend": backend.name, "situations": len(results),
            "passed_first_try": sum(r["passed"] and len(r["attempts"]) == 1 for r in results),
            "passed_after_retry": sum(r["passed"] and len(r["attempts"]) == 2 for r in results),
            "fell_back_to_rules": sum(not r["passed"] for r in results),
            "complete": sum(r["complete"] for r in results),
            "first_try_problems": dict(sorted(kinds.items(), key=lambda k: -k[1])),
            "median_seconds_per_draft": seconds[len(seconds) // 2],
            "mean_tokens_per_draft": {k: round(sum(u.get(k, 0) for u in usage) / len(usage))
                                      for k in ("prompt_tokens", "completion_tokens")} if usage else None,
            "results": results}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rules", action="store_true")
    ap.add_argument("--model")
    a = ap.parse_args()
    out = run(draft.RuleBackend() if a.rules else draft.LLMBackend(a.model))
    slug = re.sub(r"[^a-z0-9.]+", "-", out["backend"].lower())
    path = ROOT / "outputs" / f"eval_model_{slug}.json"
    path.write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: v for k, v in out.items() if k != "results"}, indent=2))


if __name__ == "__main__":
    main()
