import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from copilot import approval, draft, feeds, kpis  # noqa: E402
from copilot.verify import verify  # noqa: E402

CONFIG, HISTORY = feeds.load_config(), feeds.load_history()
MANIFEST, FILES = feeds.load_incoming()
EAST, NORTH, WEST = (f"sales_{r}_2024-12.csv" for r in ("East", "North", "West"))
FIX = {EAST: {"from": "net_sales", "to": "revenue"}}


def run(files=None, mappings=None):
    check = feeds.check_feeds(MANIFEST, files or FILES, HISTORY, CONFIG, mappings)
    return check, kpis.build_review(check.rows, HISTORY, CONFIG)


def by_region(check):
    return {f.region: f for f in check.files}


# ---------------------------------------------------------------- feed checks
def test_planted_problems_are_found():
    check, _ = run()
    f = by_region(check)
    assert {r: x.status for r, x in f.items()} == {
        "Central": "rows held back", "East": "quarantined", "North": "accepted",
        "South": "accepted", "West": "rows held back"}
    assert f["Central"].gap == 0                       # repeated rows removed, control total met
    assert f["West"].rows_loaded == f["West"].rows_received - 3
    assert [r for r, x in f.items() if x.needs_decision] == ["East"]


def test_mapping_is_suggested_only_when_the_numbers_prove_it():
    check, _ = run()
    assert by_region(check)["East"].suggested_mapping == {"from": "net_sales", "to": "revenue", "match": 1.0}
    wrong = FILES[NORTH].replace(b"revenue", b"net_sales", 1).replace(b"cost", b"revenue_x", 1)
    check, _ = run({**FILES, NORTH: wrong})
    assert by_region(check)["North"].suggested_mapping is None


def test_approved_mapping_reconciles_to_the_store_total():
    check, _ = run(mappings=FIX)
    east = by_region(check)["East"]
    assert (east.status, east.gap, east.needs_decision) == ("accepted", 0, False)


@pytest.mark.parametrize("content", [None, b"", b"\xff\xfe\x00bad", b"a,b\n1,2\n"])
def test_missing_or_broken_file_needs_a_decision(content):
    files = {k: v for k, v in FILES.items() if k != NORTH}
    if content is not None:
        files[NORTH] = content
    check, review = run(files)
    assert by_region(check)["North"].needs_decision
    assert "North" in review["excluded"]


def test_control_gap_above_tolerance_needs_a_decision():
    lines = FILES[NORTH].splitlines(keepends=True)
    check, _ = run({**FILES, NORTH: b"".join(lines[:-20])})
    assert by_region(check)["North"].needs_decision


# ---------------------------------------------------------------- KPIs
def test_missing_region_is_left_out_of_both_months():
    _, review = run()
    prior = kpis.month_rows(HISTORY, "2024-11")
    assert review["excluded"] == ["East"]
    assert review["facts"][0].prior == pytest.approx(prior[prior.region != "East"].revenue.sum())
    assert review["naive_change_pct"] < 0 < review["facts"][0].change_pct


def test_revenue_splits_add_up():
    _, review = run(mappings=FIX)
    total = review["facts"][0].change
    assert review["from_orders"] + review["from_basket"] == pytest.approx(total)
    for table in review["tables"].values():
        assert table["change"].sum() == pytest.approx(total)


# ---------------------------------------------------------------- draft and verifier
@pytest.mark.parametrize("mappings", [None, FIX])
def test_rule_draft_passes_its_own_checks(mappings):
    _, review = run(mappings=mappings)
    assert verify(draft.RuleBackend().draft(review, CONFIG), review, CONFIG) == []


def test_draft_must_say_what_is_left_out():
    _, review = run()
    text = draft.RuleBackend().draft(review, CONFIG).replace("East", "one region")
    assert any("left out" in p.reason or "does not say" in p.reason for p in verify(text, review, CONFIG))


def test_verifier_evaluation_has_not_regressed():
    sys.path.insert(0, str(ROOT / "eval"))
    import run_eval
    out = run_eval.run()
    assert out["right_drafts_passed"] == [7, 7]
    assert out["wrong_drafts_caught"][0] >= 13


def test_one_statement_can_cite_several_facts():
    _, review = run()
    scope = draft.scope_line(review) + "\n"
    assert verify(scope + "Revenue and profit rose, revenue by 11.8% [F1, F2].", review, CONFIG) == []
    assert verify(scope + "Revenue and profit rose [F1][F2].", review, CONFIG) == []
    assert verify(scope + "Revenue and margin rose [F1, F3].", review, CONFIG)       # margin fell
    assert verify(scope + "Revenue and profit rose 14% [F1, F2].", review, CONFIG)


def test_look_up_answers_from_facts_or_not_at_all():
    _, review = run()
    assert [f.label for f in draft.look_up("How did margin move?", review)] == ["Margin"]
    assert [f.label for f in draft.look_up("what happened in the south", review)] == ["Revenue in South"]
    assert len(draft.look_up("sales by region", review)) == 4
    assert draft.look_up("margin in South", review) == []          # margin is not split by region
    assert draft.look_up("Who is our best supplier?", review) == []


@pytest.fixture
def model_server():
    """A stand-in chat server that returns queued replies and records what it was sent."""
    replies, seen = [], []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps({"choices": [{"message": {"content": replies.pop(0)}}]}).encode()
            self.send_response(200)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield draft.LLMBackend("test", f"http://127.0.0.1:{server.server_port}/v1"), replies, seen
    server.shutdown()


def test_model_gets_one_chance_to_fix_its_draft(model_server):
    backend, replies, seen = model_server
    _, review = run()
    good = f"- {draft.scope_line(review)}\n- Revenue rose 11.8% [F1].\n- Profit rose 11.3% [F2].\n- Margin fell 0.2 pp [F3]."
    replies += [good.replace("11.8", "18.1"), good]
    out = draft.write_draft(backend, review, CONFIG)
    assert out["backend"] == "llm:test" and out["text"] == good
    assert "18.1% is not a figure in F1" in seen[1]["messages"][0]["content"]
    assert "TXN-" not in json.dumps(seen)                          # no transaction leaves the app


def test_model_may_not_leave_out_a_headline_kpi():
    _, review = run()
    text = f"{draft.scope_line(review)}\nRevenue rose 11.8% [F1]. Profit rose 11.3% [F2]."
    assert [p.reason for p in draft.check_model_draft(text, review, CONFIG)] == ["does not report Margin [F3]"]
    assert verify(text, review, CONFIG) == []                      # a person may shorten the review


def test_model_that_keeps_failing_or_is_down_falls_back_to_rules(model_server):
    backend, replies, _ = model_server
    _, review = run()
    replies += ["Revenue rose 50% [F1]."] * 2
    assert draft.write_draft(backend, review, CONFIG)["backend"] == "rules"
    down = draft.LLMBackend("test", "http://127.0.0.1:9/v1")
    assert draft.write_draft(down, review, CONFIG)["backend"] == "rules"


# ---------------------------------------------------------------- approval
def test_approval_is_refused_while_anything_is_open():
    check, review = run()
    d = draft.write_draft(draft.RuleBackend(), review, CONFIG)
    accepted = {EAST: {"region": "East", "reason": "Resend due Monday"}}
    for decisions, text, who in [({}, d["text"], "A"), (accepted, d["text"], " "),
                                 (accepted, d["text"].replace("11.8%", "21.8%"), "A"), (accepted, "", "A")]:
        with pytest.raises(ValueError):
            approval.approve(check, decisions, {}, d, text, review, CONFIG, who)
    record = approval.approve(check, accepted, {}, d, d["text"], review, CONFIG, "A")
    assert record["regions_excluded"] == ["East"]
    assert len({f["sha256"] for f in record["files"]}) == 5
    assert "Regions left out: East" in approval.to_markdown(record)


# ---------------------------------------------------------------- the app itself
def button(app, label):
    return next(b for b in app.button if b.label == label)


def test_app_from_quarantine_to_approval():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not app.exception
    assert button(app, "Approve this review").disabled
    button(app, "Read net_sales as revenue").click().run()
    assert "all 5 regions" in app.text_area[0].value
    next(t for t in app.text_input if t.label == "Reviewer").set_value("Demo Reviewer").run()
    assert not button(app, "Approve this review").disabled

    good = app.text_area[0].value
    app.text_area[0].set_value(good.replace("19.0%", "29.0%")).run()
    assert button(app, "Approve this review").disabled
    app.text_area[0].set_value(good).run()
    button(app, "Approve this review").click().run()
    assert not app.exception
    assert any("Approved by Demo Reviewer" in s.value for s in app.success)

    app.text_area[0].set_value(good + "\n- What next?").run()      # an edit withdraws the approval
    assert not any("Approved by" in s.value for s in app.success)


def test_a_visitor_cannot_choose_the_model_server(monkeypatch):
    monkeypatch.delenv("COPILOT_MODEL", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert app.sidebar.radio[0].options == ["Rules (no model)"]
    monkeypatch.setenv("COPILOT_MODEL", "test")
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert app.sidebar.radio[0].options == ["Rules (no model)", "Language model"]
    assert not app.sidebar.text_input


def test_a_question_may_ask_for_growth_but_not_claim_it():
    _, review = run()
    scope = draft.scope_line(review) + "\n"
    assert verify(scope + "How can we improve margin and increase orders?", review, CONFIG) == []
    assert verify(scope + "How do we sustain the growth in orders?", review, CONFIG) == []
    assert verify(scope + "What explains the drop in orders?", review, CONFIG)       # orders rose
