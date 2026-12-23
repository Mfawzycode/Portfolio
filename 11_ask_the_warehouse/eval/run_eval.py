"""Execution-accuracy evaluation: does the backend's SQL return the same rows as the gold SQL?

    python eval/run_eval.py                 # rule baseline, runs anywhere
    python eval/run_eval.py --backend ollama --model qwen2.5-coder:7b
"""
import argparse
import json
import os
import sys

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import ask  # noqa: E402
import nl2sql  # noqa: E402
import warehouse  # noqa: E402


def normalise(rows):
    out = []
    for r in rows:
        out.append(tuple(round(float(v), 2) if isinstance(v, (int, float)) else str(v) for v in r))
    return sorted(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", choices=["rules", "ollama"], default="rules")
    ap.add_argument("--model", default="qwen2.5-coder:7b")
    a = ap.parse_args()
    layer = warehouse.load_layer()
    con = warehouse.connect(layer)
    backend = nl2sql.RuleBackend(layer, con) if a.backend == "rules" else nl2sql.OllamaBackend(layer, a.model)
    cases = yaml.safe_load(open(os.path.join(HERE, "questions.yaml")))
    results = []
    for c in cases:
        r = ask.answer(c["q"], backend, con, layer)
        gold = normalise(con.execute(c["gold"]).fetchall())
        got = normalise(r["rows"]) if r["allowed"] else None
        results.append({"question": c["q"], "sql": r["sql"], "correct": got == gold, "reasons": r["reasons"]})
    score = sum(x["correct"] for x in results)
    out = {"backend": backend.name, "score": score, "total": len(results), "results": results}
    name = backend.name if a.backend == "rules" else f"{backend.name}_{a.model.replace(':', '-')}"
    path = os.path.join(HERE, "..", "outputs", f"eval_{name}.json")
    json.dump(out, open(path, "w"), indent=2)
    for x in results:
        print(("PASS " if x["correct"] else "FAIL ") + x["question"])
    print(f"\n{backend.name}: {score}/{len(results)} correct")


if __name__ == "__main__":
    main()
