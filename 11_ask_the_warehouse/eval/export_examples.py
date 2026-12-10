"""Write outputs/examples.json: a few questions answered end to end, for the showcase page."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))
import ask  # noqa: E402
import nl2sql  # noqa: E402
import warehouse  # noqa: E402

QUESTIONS = [
    "Which region had the highest revenue?",
    "Top 3 products by profit in the West",
    "Margin by segment in Q2",
    "Monthly revenue trend for Premium customers",
    "Show me customer emails",
]

layer = warehouse.load_layer()
con = warehouse.connect(layer)
rb = nl2sql.RuleBackend(layer, con)
out = []
for q in QUESTIONS:
    r = ask.answer(q, rb, con, layer)
    r["rows"] = r["rows"][:6]
    out.append(r)
json.dump(out, open(os.path.join(HERE, "..", "outputs", "examples.json"), "w"), indent=2, default=str)
print(f"wrote {len(out)} examples")
