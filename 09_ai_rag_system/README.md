# Chat with your data — RAG demo

**Live demo:** https://mfawzycode.github.io/Portfolio/09_ai_rag_system/app/

An interactive demo of retrieval-augmented question answering over business documents.
It covers five use cases: retail operations, a telecom KPI desk, finance and reporting,
an HR and policy helpdesk, and data governance. Questions can be in English or Arabic.

## How to demo it

1. Pick a use case in the left bar, or leave it on *All use cases*.
2. Tap a sample question, or type your own.
3. Read the answer and its numbered sources, then open **Retrieval trace** to see the search
   terms, the top 3 passages and how each one scored.
4. Ask something off-topic, such as the weather. The demo refuses instead of inventing an answer.

## How the browser demo works

- `app/knowledge-base.js` holds 27 short passages (all invented) with their source document and use case.
- `app/index.html` tokenises English and Arabic text (Arabic letters are normalised and the
  article "ال" is stripped), expands a few synonyms, and ranks passages with **BM25**.
- An answer is given only when the top passage scores 2.2 or more **and** contains at least half
  of the question's terms. Otherwise the demo says it can't find the answer.
- Answers quote the best one or two passages and cite them. No language model runs in the page,
  and nothing is sent anywhere.

## How a production version differs

| Step | This demo | Production (on-premises) |
|---|---|---|
| Index | BM25 over passages in the browser | Embeddings stored in **Qdrant** |
| Retrieve | Keyword scoring | Vector search, filtered by use case and user access |
| Answer | Quotes the best passages | A local model via **Ollama** writes the answer from those passages |
| Serve | Static page | **FastAPI** service with an audit log |

---

## Original Python prototype

The `scripts/` folder holds the first prototype, which answers questions over `data/knowledge_base.csv`
and `data/warehouse.db`.

### Project structure

```
09_ai_rag_system/
├── README.md
├── app/
│   ├── index.html           # Interactive demo page
│   └── knowledge-base.js    # Sample passages for the demo
├── scripts/
│   ├── rag_engine.py        # ⚙️ retrieval & logic engine
│   └── data_seeding.py      # 🛠️ database preparation
├── data/
│   ├── knowledge_base.csv   # Structured knowledge
│   └── warehouse.db         # SQLite instance
└── outputs/
    └── sample_queries.json  # Pre-baked demonstration results
```

## 🚀 Technical Methodology

### 🔍 1. Knowledge Base Seeding
We use a high-fidelity synthetic generator to create complex business entries across finance, sales, and clinical departments.

### ⚙️ 2. The RAG Engine
- **Search Logic**: Uses semantic mapping to link user keywords to specific data columns.
- **Simulated LLM**: Provides deterministic, high-quality responses that showcase how a real LLM (like GPT-4 or Gemini) would interpret the data.

### 🌐 3. Interactive Showcase
The web page is designed as a standalone "Product Mockup" to demonstrate the potential of AI-driven business intelligence.

---

*This project is a demonstration of AI engineering and data retrieval architecture.*
