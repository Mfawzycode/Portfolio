# Mohamed Fawzy — portfolio

Personal portfolio of Mohamed Fawzy: data platforms, Power BI and data governance, based in Dubai.
Live at **https://mfawzycode.github.io/Portfolio/**

The site is plain HTML and CSS. There is no build step, no framework and no JavaScript.
Every path is relative, so it works at a domain root (`username.github.io`) and in a project subpath (`username.github.io/Portfolio/`).

## File tree

```
./
├── index.html                 Home: rail, hero, selected work, services, experience, contact
├── cv.html                    Full CV
├── styles.css                 Design tokens, reset, grid and all components
├── projects/
│   ├── _template.html         Case study template (noindex)
│   ├── tdra-regulatory-kpis.html
│   ├── sara-retail-platform.html
│   └── alyasra-data-warehouse.html
├── assets/
│   └── favicon.svg
├── 01_… 09_…                  Demo projects on generated sample data
├── 10_telecom_kpi_pipeline/   Operator KPI validation pipeline (DuckDB, pytest)
├── 11_ask_the_warehouse/      Text-to-SQL with guardrails and an eval (DuckDB, Ollama, pytest)
├── 12_retail_kpi_review_copilot/  Monthly KPI review with human approval (Streamlit, DuckDB, pytest)
└── 13_whatsapp_sales_desk/  WhatsApp leads scored, approved in Slack and answered (n8n, Docker)
```

## Preview locally

Any static file server works. From the repository root:

```bash
python3 -m http.server 8000
# open http://localhost:8000/
```

Or with Node: `npx serve .`
Opening `index.html` directly from disk also works, because every path is relative.

## Deploy to GitHub Pages

1. Push to the default branch (`master`).
2. In the repository, open **Settings → Pages**.
3. Under **Build and deployment**, set **Source** to *Deploy from a branch*, then choose `master` and `/ (root)`. Save.
4. GitHub publishes the site within a minute or two at `https://<username>.github.io/<repo>/`.
   To serve it at `https://<username>.github.io/` instead, name the repository `<username>.github.io`.
5. Optional custom domain: add it under **Settings → Pages → Custom domain**, which creates a `CNAME` file, then point your DNS at GitHub Pages.

## Editing

- **Colours and type:** change the tokens at the top of `styles.css`. The accent is `--accent` (forest `#1B4332`; rust `#9E2A2B` also fits the palette).
- **New case study:** copy `projects/_template.html` to `projects/<slug>.html`, fill every field, delete the metrics block if you have no real numbers, then add a row to the `#work` index in `index.html`.

## Demo projects

The `01_` to `09_` folders are self-contained analytics demos built on **generated sample data**, not client data.

### Run the demos locally

```bash
# Clone the repository
git clone https://github.com/Mfawzycode/Portfolio.git
cd Portfolio

# Install dependencies
pip install -r requirements.txt

# Generate all dummy data
python shared/generate_all_data.py
python 04_financial_analysis/scripts/generate_financial_data.py
python 05_healthcare_analysis/scripts/generate_healthcare_data.py
python 06_inventory_analysis/scripts/generate_inventory_data.py
python 07_customer_analysis/scripts/generate_customer_analysis_data.py
python 08_predictive_analytics/scripts/generate_predictive_data.py
python 09_ai_rag_system/scripts/data_seeding.py

# Run ETL Pipeline
python 02_etl_pipeline/src/bronze_layer.py
python 02_etl_pipeline/src/silver_layer.py
python 02_etl_pipeline/src/gold_layer.py

# Launch Data Quality Web App
cd 02_etl_pipeline/data_quality_app
python app.py
# Open http://localhost:5000 in browser
```

### Power BI exports

Pre-generated data exports are available in `/powerbi_exports/` folder:
- `sales_data.csv` - Sales transactions
- `financial_transactions.csv` - Financial data
- `healthcare_visits.csv` - Patient visit data
- `telecom_kpi_data.csv` - Network performance KPIs
- `inventory_data.csv` - Inventory stock and KPIs
- `customer_segments.csv` - RFM Customer segmentation
- `cohort_matrix.csv` - Monthly retention rates
- `retail_financial_report.xlsx` - Formatted financial statements and ratios

Import these directly into Power BI Desktop to create dashboards.

## 📧 Contact

- **GitHub**: [@Mfawzycode](https://github.com/Mfawzycode)

---
*All data in this repository is synthetic/dummy data generated for demonstration purposes only.*
