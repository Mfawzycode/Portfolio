"""Score the verifier on labelled drafts:  python eval/run_eval.py"""
import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from copilot import draft, feeds, kpis  # noqa: E402
from copilot.verify import verify  # noqa: E402


def run() -> dict:
    config, history = feeds.load_config(), feeds.load_history()
    check = feeds.check_feeds(*feeds.load_incoming(), history, config)
    review = kpis.build_review(check.rows, history, config)
    ids = {f.label: f.id for f in review["facts"]}
    results = []
    for case in yaml.safe_load((ROOT / "eval" / "cases.yaml").read_text()):
        text = re.sub(r"\{F:([^}]+)\}", lambda m: ids[m.group(1)], case["text"])
        problems = verify(f"{draft.scope_line(review)}\n{text}", review, config)
        results.append({"why": case["why"], "want": case["want"], "text": text,
                        "correct": bool(problems) == (case["want"] == "wrong"),
                        "reasons": [p.reason for p in problems]})
    score = {w: [sum(r["correct"] for r in results if r["want"] == w), sum(r["want"] == w for r in results)]
             for w in ("wrong", "right")}
    return {"wrong_drafts_caught": score["wrong"], "right_drafts_passed": score["right"], "results": results}


if __name__ == "__main__":
    out = run()
    (ROOT / "outputs" / "eval_verifier.json").write_text(json.dumps(out, indent=2) + "\n")
    print("Wrong drafts caught: {} of {}".format(*out["wrong_drafts_caught"]))
    print("Right drafts passed: {} of {}".format(*out["right_drafts_passed"]))
    for r in out["results"]:
        if not r["correct"]:
            print(f"  missed: {r['why']}: {r['text']}")
