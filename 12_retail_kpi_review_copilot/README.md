# Retail KPI review copilot

A Streamlit app that takes a retail team from raw store files to an approved monthly review. It checks
the files, shows what moved, drafts the text, tests every figure in the draft against the data, and
leaves the approval to a person.

![The copilot, from feed check to approval](docs/copilot-demo.gif)

Showcase page: [`projects/demo-retail-kpi-copilot.html`](../projects/demo-retail-kpi-copilot.html)

> All data is synthetic and no currency is implied. The December file problems were planted on purpose.

## Run it locally

You need Python 3.10 or newer. No API key and no model are required.

```bash
cd 12_retail_kpi_review_copilot
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py               # opens http://localhost:8501
```

Then try this:

1. **Check the feed.** The East file was quarantined. Counted as zero, it would turn an 11.8% rise into a 4.7% fall.
2. Press **Read net_sales as revenue**. East loads, matches its store total, and revenue is up 19.0%.
3. **Review the draft.** Change `19.0%` to `29.0%` and click outside the box. The check fails and approval is locked.
4. Undo the edit, enter a name under **Approve**, and download the review and its audit record.

Run the tests and the evaluation:

```bash
python -m pytest -q                # 19 tests, including the app from quarantine to approval
python eval/run_eval.py            # scores the draft checker
```

### Use a language model (optional)

Choose **Language model** in the sidebar. It works with any server that has an OpenAI-compatible chat API.
The default is a local Ollama:

```bash
ollama pull qwen2.5:7b
streamlit run app.py
```

For another server, set `COPILOT_BASE_URL`, `COPILOT_MODEL` and `COPILOT_API_KEY` before starting the app.
The model receives the KPI facts and never a transaction. This path is tested against a stand-in server;
**it has not been measured with a real model yet**.

## How it works

```
data/incoming/*.csv ──► feeds.py     columns, rows, control totals ──► held back, with the rule that stopped it
                    ──► kpis.py      KPIs from one definition file ──► numbered facts [F1], [F2] …
                    ──► draft.py     rules or a language model, quoting only those facts
                    ──► verify.py    every figure and direction checked against the fact it cites
                    ──► approval.py  a named person approves ──► review + audit record
```

| Check on the files | What happens |
|---|---|
| Columns missing or renamed | The whole file is quarantined. A fix is suggested only if the numbers prove it, and a person must approve it. |
| File missing or unreadable | The region is left out of **both** months until a person accepts the gap with a reason. |
| Repeated transaction, unknown product, wrong month or region, revenue that does not match quantity × price × (1 − discount) | Those rows are held back and the rest of the file is kept. |
| Loaded revenue more than 0.5% away from the store's control total | A person must decide. |

KPI definitions, thresholds and banned wording are in [`config/review.yaml`](config/review.yaml).

## How good is the draft checker?

[`eval/cases.yaml`](eval/cases.yaml) holds 19 hand-written drafts. The checker catches **11 of 13** wrong
drafts and passes **6 of 6** right ones. It misses:

- a size written in words ("nearly doubled")
- a cause that avoids the usual phrases ("holiday shoppers lifted revenue")

It also cannot judge tone, or claims such as "the largest gain". This is why a person approves the text.
The set is small and written by the same author as the checker, so treat the score as a regression test.

## Where the data and ideas come from

- The sales rows come from the portfolio's shared synthetic sample, the same one demo D8 uses. They are
  copied into `data/` without customer identifiers.
- The seven KPI formulas are the same as in D8. The quarantine, row rules and file hashes follow ideas from D7.
- Nothing is imported from those folders. `scripts/generate_feeds.py` rebuilds the files if you need it.

## What a real deployment would add

Sign-in, so the reviewer's name is proven and not typed; scheduled delivery of the store files; a database for
audit records; and an evaluation of the chosen model on the client's own past reviews.
