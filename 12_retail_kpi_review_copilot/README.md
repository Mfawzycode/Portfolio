# Retail KPI review copilot

A Streamlit app that takes a retail team from raw store files to an approved monthly review. It checks
the files, shows what moved, drafts the text, tests every figure in the draft against the data, and
leaves the approval to a person.

![The copilot, from feed check to approval](docs/copilot-demo.gif)

Showcase page: [`projects/demo-retail-kpi-copilot.html`](../projects/demo-retail-kpi-copilot.html)

Live app: https://retail-kpi-copilot-t7he.onrender.com (free hosting, so the first load can take about a minute)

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
python -m pytest -q                # 23 tests, including the app from quarantine to approval
python eval/run_eval.py            # scores the draft checker
```

### Use a language model (optional)

It works with any server that has an OpenAI-compatible chat API. The default server is a local Ollama:

```bash
ollama pull qwen2.5:7b
COPILOT_MODEL=qwen2.5:7b streamlit run app.py      # Windows PowerShell: $env:COPILOT_MODEL="qwen2.5:7b"
```

Then choose **Language model** in the sidebar. The option appears only when `COPILOT_MODEL` is set. For another
server, also set `COPILOT_BASE_URL` and `COPILOT_API_KEY`. On a computer without a graphics card, set
`COPILOT_TIMEOUT=600`, because a draft can take a few minutes. The model receives the KPI facts and never a
transaction.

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

[`eval/cases.yaml`](eval/cases.yaml) holds 22 hand-written drafts. The checker catches **13 of 15** wrong
drafts and passes **7 of 7** right ones. It misses:

- a size written in words ("nearly doubled")
- a cause that avoids the usual phrases ("holiday shoppers lifted revenue")

It also cannot judge tone, or claims such as "the largest gain". This is why a person approves the text.
The set is small and written by the same author as the checker, so treat the score as a regression test.

## How well does a real model write the review?

Measured in December 2026 with Qwen 2.5 7B (4-bit) in Ollama, on a 4-core machine with no graphics card. The 20
situations are nine months, each with all regions and with one missing, plus December before and after the fix.

| Result | Situations |
|---|---|
| First draft passed every check | **15 of 20** |
| Passed after one retry | 5 of 20 |
| Rule-based draft used instead | 0 of 20 |

A draft took about 72 seconds, with 714 tokens in and 235 out. Every draft and every failed check is in
[`outputs/eval_model_llm-qwen2.5-7b.json`](outputs/eval_model_llm-qwen2.5-7b.json).

What the runs taught, in order:

1. **The model invented figures.** On the practice month (February), one prompt had a heading that asked for more
   regions than the facts covered. The model filled the space with made-up revenue for three regions. The checker
   caught all three. Now the app picks the facts for each heading and writes the scope line itself.
2. **The checker was too strict.** In the first scored run only 4 of 11 drafts passed. Most failures were fair
   questions such as "How can we sustain the growth in Home & Garden?". A question may now mention a
   direction, if the data agrees with it.
3. **The checker was too loose.** In the next run, two drafts passed without reporting revenue, profit or margin.
   A model's draft must now report all three.

The model's meeting questions are true to the data but often generic, so expect to edit them.

The prompt was written on February only, which is not scored. The checks were improved after seeing drafts from
these 20 situations, so expect a somewhat lower score on new data.

```bash
python eval/run_model_eval.py --model qwen2.5:7b      # 20 situations; about 30 minutes without a graphics card
```

## Where the data and ideas come from

- The sales rows come from the portfolio's shared synthetic sample, the same one demo D8 uses. They are
  copied into `data/` without customer identifiers.
- The seven KPI formulas are the same as in D8. The quarantine, row rules and file hashes follow ideas from D7.
- Nothing is imported from those folders. `scripts/generate_feeds.py` rebuilds the files if you need it.

## Put it online

The app runs on any host that can run Python. It needs about 240 MB of memory and no secrets.

| Setting | Value |
|---|---|
| Root directory | `12_retail_kpi_review_copilot` |
| Build command | `pip install -r requirements.txt` |
| Start command | `streamlit run app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true` |
| Health check | `/_stcore/health` |

Leave `COPILOT_MODEL` unset on a public site, so visitors get the rule-based draft and cannot run up a model
bill. The model and server are never editable on screen. Each visitor's uploads and edits stay in their own
session and are not saved.

## What a real deployment would add

Sign-in, so the reviewer's name is proven and not typed; scheduled delivery of the store files; a database for
audit records; and an evaluation of the chosen model on the client's own past reviews.
