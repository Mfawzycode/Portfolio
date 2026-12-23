# Ask the warehouse: plain-English questions to safe SQL

Managers ask a question in plain English, for example *"Top 3 products by profit in the West"*. The
system writes SQL against a **semantic layer**, checks it with **guardrails**, runs it on a read-only
DuckDB warehouse and returns the numbers **with the SQL shown**, so analysts can verify every answer.

Showcase page: https://mfawzycode.github.io/Portfolio/projects/demo-ask-the-warehouse.html

> Data is the portfolio's synthetic retail sample (`shared/data`).

## How it works

```
question ──► backend (local LLM via Ollama, or rule baseline) ──► SQL
         ──► guardrails (DuckDB parser) ──► blocked, with reasons
                                        └─► read-only DuckDB ──► rows + SQL shown to the user
```

- **Semantic layer** ([`config/semantic_layer.yaml`](config/semantic_layer.yaml)): the tables, column
  meanings and metric formulas (revenue, margin %, average order value…). The model uses these exact
  expressions, so "margin" always means the same thing.
- **Guardrails** ([`src/guardrails.py`](src/guardrails.py)), using DuckDB's own SQL parser:
  - exactly one SELECT statement
  - only semantic-layer tables, or CTEs defined in the query
  - no personal columns (names, emails)
  - no table functions or file access
  - a row limit on every query
- **Defence in depth** ([`src/warehouse.py`](src/warehouse.py)): personal columns are never loaded,
  and the session turns off file access and locks its configuration after loading.
- **Two backends** ([`src/nl2sql.py`](src/nl2sql.py)):
  - `OllamaBackend` runs a local model (default `qwen2.5-coder:7b`), so no data leaves the server.
  - `RuleBackend` is a deterministic baseline built from the same semantic layer. The demo and the
    evaluation use it, so they run anywhere.

## Evaluation

[`eval/questions.yaml`](eval/questions.yaml) holds 14 questions, each with hand-written gold SQL. A
backend scores when its result matches the gold result (execution accuracy).

| Backend | Score | Notes |
|---|---|---|
| Rule baseline | **12 / 14** | Misses a question about the customers table and a "most used" count. That is the gap an LLM must close. |
| Qwen 2.5 7B (Ollama, 4-bit, no tuning) | **10 / 14** | Answers the customers question the rules miss. Its four misses are below. |

The model run is in [`outputs/eval_ollama_qwen2.5-7b.json`](outputs/eval_ollama_qwen2.5-7b.json) (December 2026).
What went wrong:

- **Units sold in Q4:** it guessed the year 2023, but the data is from 2024, so it returned nothing.
- **Monthly trend for Premium customers** and **payment method of Budget customers:** it took the segment from
  the customers table and not from the sales table. In this synthetic data the two often disagree.
- **Category with the lowest margin:** it named the right category but left out the margin. The test counts
  that as wrong.

An earlier run with a smaller model (Qwen 2.5 3B) wrote SQL that the database could not run, and that stopped
the program. The app now reports such a query as a failed answer. The 3B model was not scored.

## Run it

```bash
cd 11_ask_the_warehouse
pip install -r requirements.txt
python src/ask.py "Which region had the highest revenue?"
python src/ask.py "Show me customer emails"          # blocked by the guardrails
python eval/run_eval.py                              # 12/14 with the rule baseline
python -m pytest -q tests                            # 15 tests, including hostile SQL

# With a local model:
ollama pull qwen2.5-coder:7b
python src/ask.py "Margin by segment in Q2" --backend ollama
python eval/run_eval.py --backend ollama --model qwen2.5:7b     # the measured run
```
