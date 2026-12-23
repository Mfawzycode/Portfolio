"""Retail KPI review copilot.  Run:  streamlit run app.py"""
from __future__ import annotations

import hashlib
import json
import os

import altair as alt
import pandas as pd
import streamlit as st

from copilot import approval, draft, feeds, kpis
from copilot.verify import verify

INK, SLATE, HAIRLINE, FOREST, RUST = "#141413", "#575652", "#E2E0D8", "#1B4332", "#9E2A2B"

st.set_page_config(page_title="Retail KPI review copilot", layout="wide")
st.markdown("""<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600&family=JetBrains+Mono&family=Newsreader:opsz,wght@6..72,400&display=swap');
h1, h2, h3 { font-weight: 400 !important; }
[data-testid="stMetricValue"], [data-testid="stMetricDelta"] { font-family: "JetBrains Mono", monospace; }
.block-container { max-width: 72rem; padding-top: 3.5rem; }
</style>""", unsafe_allow_html=True)


@st.cache_data
def load_inputs():
    manifest, files = feeds.load_incoming()
    return feeds.load_history(), manifest, files


config = feeds.load_config()
history, manifest, files = load_inputs()
state = st.session_state
state.setdefault("mappings", {})       # column fixes the reviewer approved, by file
state.setdefault("decisions", {})      # gaps the reviewer accepted, by file, with a reason
state.setdefault("record", None)       # the approved review

# ------------------------------------------------------------------ sidebar
with st.sidebar:
    st.subheader("Who writes the draft")
    # The model and server come only from the environment. On a public site, a visitor must not be able
    # to choose which server this app calls, or where its API key is sent.
    model = os.getenv("COPILOT_MODEL")
    writer = st.radio("Who writes the draft", ["Rules (no model)"] + (["Language model"] if model else []),
                      label_visibility="collapsed", captions=["Runs anywhere"] + ([model] if model else []))
    if writer == "Language model":
        backend = draft.LLMBackend()
        st.caption("The model receives the KPI facts, never a transaction.")
    else:
        backend = draft.RuleBackend()
        if not model:
            st.caption("To use a language model, run the app on your own computer. The README shows how.")
    st.divider()
    st.subheader("Corrected files")
    for up in st.file_uploader("Replace a store file with a corrected one of the same name", type="csv",
                               accept_multiple_files=True) or []:
        if up.name in {f["file"] for f in manifest["files"]}:
            files = {**files, up.name: up.getvalue()}
        else:
            st.warning(f"{up.name} is not one of this month's files.")
    st.divider()
    st.caption("Synthetic retail data. No currency is implied.")

check = feeds.check_feeds(manifest, files, history, config, state.mappings)
month = pd.Period(config["review_month"]).strftime("%B %Y")
prior_month = pd.Period(config["compare_to"]).strftime("%B %Y")

st.title(f"{month} retail review")
if check.rows.empty:
    st.error("No region passed the feed checks, so there is nothing to review. Upload corrected files in the sidebar.")
    st.stop()
review = kpis.build_review(check.rows, history, config)
facts = {f.label: f for f in review["facts"]}

# Any change to the data or the writer makes the old draft and approval stale.
stamp = hashlib.sha256(json.dumps([[f.as_dict() for f in review["facts"]], review["excluded"],
                                   [f.sha256 for f in check.files], backend.name,
                                   getattr(backend, "base_url", "")], default=str).encode()).hexdigest()
if state.get("stamp") != stamp:
    with st.spinner("Writing the draft"):
        state.draft = draft.write_draft(backend, review, config)
    state.text, state.stamp, state.record = state.draft["text"], stamp, None

scope = f"{len(review['loaded'])} of {review['expected_regions']} regions"
st.markdown(f"Compared with {prior_month}, like for like, on **{scope}**.")
tab_feed, tab_moves, tab_draft, tab_approve = st.tabs(
    ["1 · Check the feed", "2 · See what moved", "3 · Review the draft", "4 · Approve"])

# ------------------------------------------------------------------ 1 feed
with tab_feed:
    revenue = facts["Revenue"]
    if review["excluded"]:
        left_out = ", ".join(review["excluded"])
        a, b = st.columns(2)
        a.metric(f"Revenue change if {left_out} counted as zero", f"{review['naive_change_pct']:+.1f}%")
        b.metric(f"Revenue change, like for like, without {left_out}", f"{revenue.change_pct:+.1f}%")
        st.warning(f"{left_out} did not load. Counting it as zero would report the wrong result for the month.")
    st.dataframe(pd.DataFrame([{
        "Region": f.region, "Status": f.status, "Rows received": f.rows_received, "Rows loaded": f.rows_loaded,
        "Store total": f.control_revenue, "Loaded revenue": f.loaded_revenue, "Gap": f.gap,
        "Finding": "; ".join(f"{x['rule']} ({x['rows']} rows)" if x["rows"] else x["rule"] for x in f.findings) or "none",
    } for f in check.files]), hide_index=True, width="stretch", column_config={
        c: st.column_config.NumberColumn(format="%,.2f") for c in ("Store total", "Loaded revenue", "Gap")})

    for f in check.files:
        if f.file in state.mappings:
            fix = state.mappings[f.file]
            st.success(f"{f.region}: you approved reading `{fix['from']}` as `{fix['to']}`.")
            if st.button("Undo this fix", key=f"undo-{f.file}"):
                del state.mappings[f.file]
                st.rerun()
        if not f.needs_decision:
            continue
        st.subheader(f"{f.region} needs your decision")
        if f.suggested_mapping:
            fix = f.suggested_mapping
            st.markdown(f"`{fix['from']}` equals quantity × price × (1 − discount) on **{fix['match']:.0%}** of rows, "
                        f"so it looks like `{fix['to']}` under a new name.")
            if st.button(f"Read {fix['from']} as {fix['to']}", key=f"map-{f.file}", type="primary"):
                state.mappings[f.file] = fix
                state.decisions.pop(f.file, None)
                st.rerun()
        accepted = state.decisions.get(f.file, {}).get("reason", "")
        with st.form(f"gap-{f.file}", border=False):
            reason = st.text_input("Or accept the gap, and say why", accepted, key=f"reason-{f.file}")
            if st.form_submit_button("Accept the gap") and reason.strip():
                state.decisions[f.file] = {"region": f.region, "reason": reason.strip()}
                state.record = None
                st.rerun()
        if accepted:
            st.info(f"Gap accepted: {accepted}")

    if len(check.held_back):
        with st.expander(f"{len(check.held_back)} rows held back"):
            st.dataframe(check.held_back[["region", "transaction_id", "problem", "product_name", "quantity",
                                          "unit_price", "discount_percent", "revenue"]], hide_index=True, width="stretch")

# ------------------------------------------------------------------ 2 moves
with tab_moves:
    cols = st.columns(4)
    for col, key in zip(cols, ("revenue", "margin_pct", "orders", "avg_order_value")):
        f = facts[config["metrics"][key]["label"]]
        delta = f"{f.change:+.1f} pp" if f.unit == "pct" else f"{f.change_pct:+.1f}%"
        col.metric(f.label, draft.fmt(f.value, f.unit), delta, delta_color="normal" if f.material else "off")
    limits = config["materiality"]
    st.caption(f"Colour marks a move of {limits['number_pct']:g}% or more, or {limits['pct_points']:g} pp or more. "
               "Smaller moves stay grey.")

    st.subheader("Where revenue changed")
    split = st.radio("Split by", ["Category", "Region"], horizontal=True, label_visibility="collapsed")
    by = "product_category" if split == "Category" else "region"
    table = review["tables"][by].assign(label=lambda d: d["change"].map("{:+,.0f}".format))
    # Room on both sides for the value labels.
    pad = table["change"].abs().max() * 0.22
    domain = [min(table["change"].min(), 0) - (pad if table["change"].min() < 0 else 0), table["change"].max() + pad]
    base = alt.Chart(table).encode(
        y=alt.Y(f"{by}:N", sort=None, title=None, axis=alt.Axis(labelLimit=200, ticks=False, domain=False)),
        x=alt.X("change:Q", title=f"Revenue change from {prior_month}", scale=alt.Scale(domain=domain, nice=False),
                axis=alt.Axis(format=",.0f", tickCount=5)),
        tooltip=[alt.Tooltip(f"{by}:N", title=split), alt.Tooltip("now:Q", format=",.0f", title=month),
                 alt.Tooltip("then:Q", format=",.0f", title=prior_month),
                 alt.Tooltip("change:Q", format="+,.0f", title="Change")])
    bars = base.mark_bar(size=18, cornerRadiusEnd=4).encode(
        color=alt.condition("datum.change >= 0", alt.value(FOREST), alt.value(RUST)))
    text = {"baseline": "middle", "color": INK, "font": "JetBrains Mono"}
    up = base.transform_filter("datum.change >= 0").mark_text(align="left", dx=6, **text).encode(text="label:N")
    down = base.transform_filter("datum.change < 0").mark_text(align="right", dx=-6, **text).encode(text="label:N")
    chart = (bars + up + down).properties(height=230, background="transparent")
    st.altair_chart(chart.configure_axis(labelColor=SLATE, titleColor=SLATE, gridColor=HAIRLINE, labelFontSize=13)
                    .configure_view(stroke=None), width="stretch", theme=None)
    st.markdown(f"The number of orders accounts for **{review['from_orders']:+,.0f}** of the change, "
                f"and the average order value for **{review['from_basket']:+,.0f}**.")
    with st.expander("Every fact the draft may quote"):
        st.dataframe(pd.DataFrame([{
            "Fact": f.id, "KPI": f.label, month: draft.fmt(f.value, f.unit), prior_month: draft.fmt(f.prior, f.unit),
            "Change": f"{f.change:+.2f} pp" if f.unit == "pct" else f"{f.change_pct:+.1f}%",
            "Needs attention": "yes" if f.material else "no"} for f in review["facts"]]), hide_index=True, width="stretch")

    st.subheader("Ask a follow-up")
    question = st.text_input("Ask about a KPI, a region or a category", placeholder="How did margin move?")
    if question:
        found = draft.look_up(question, review)
        for f in found:
            st.markdown(f"- {f.label} {draft._move(f)} `{f.id}`")
        if not found:
            st.info("No fact in this review answers that. It covers the KPIs above, and revenue by region and category.")

# ------------------------------------------------------------------ 3 draft
with tab_draft:
    for note in state.draft["log"]:
        st.caption(note)
    left, right = st.columns([3, 2], gap="large")
    with left:
        text = st.text_area("Edit the draft. Each citation in brackets points to a fact.", key="text", height=420)
    problems = verify(text, review, config)
    with right:
        if problems:
            st.error(f"{len(problems)} statement check{'s' if len(problems) != 1 else ''} failed")
            for p in problems:
                st.markdown(f"**Line {p.line}** {p.reason}" if p.line else f"**Whole draft** {p.reason}")
        else:
            st.success("Every figure and direction matches the fact it cites")
        st.caption("Checked as you edit: figures, direction, KPI and region names, missing citations and claimed causes. "
                   "Tone and judgement are yours to check.")

# ------------------------------------------------------------------ 4 approve
with tab_approve:
    if state.record and state.record["text"] != text:
        state.record = None                      # edited after approval
    reviewer = st.text_input("Reviewer")
    still_open = approval.blockers(check, state.decisions, text, review, config, reviewer)
    if still_open:
        st.markdown("**Before you can approve**\n" + "\n".join(f"- {b}" for b in still_open))
    if st.button("Approve this review", type="primary", disabled=bool(still_open)):
        state.record = approval.approve(check, state.decisions, state.mappings, state.draft, text, review, config, reviewer)
    if state.record:
        st.success(f"Approved by {state.record['approved_by']}. Nothing has been sent; download the files to share them.")
        a, b, _ = st.columns([1, 1, 2])
        a.download_button("Download the review", approval.to_markdown(state.record),
                          f"review_{config['review_month']}.md", on_click="ignore")
        b.download_button("Download the audit record", approval.to_json(state.record),
                          f"audit_{config['review_month']}.json", on_click="ignore")
        with st.expander("What the audit record holds"):
            st.json(state.record, expanded=1)
