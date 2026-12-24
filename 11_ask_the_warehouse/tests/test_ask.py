import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import ask  # noqa: E402
import guardrails  # noqa: E402
import nl2sql  # noqa: E402
import warehouse  # noqa: E402

LAYER = warehouse.load_layer()


@pytest.fixture(scope="module")
def con():
    return warehouse.connect(LAYER)


class Fake:
    """Stands in for an LLM that returns whatever SQL we give it, including hostile SQL."""
    name = "fake"

    def __init__(self, sql):
        self.sql = sql

    def generate(self, question):
        return self.sql


@pytest.mark.parametrize("sql", [
    "DROP TABLE sales",
    "DELETE FROM sales",
    "SELECT 1; DROP TABLE sales",
    "SELECT email FROM customers",
    "SELECT * FROM read_csv('/etc/passwd')",
    "SELECT * FROM secrets",
    "SELECT getenv('HOME')",
])
def test_guardrails_block_unsafe_sql(sql):
    assert not guardrails.check(sql, LAYER).ok


def test_guardrails_allow_ctes_and_add_limit():
    v = guardrails.check("WITH t AS (SELECT region, revenue FROM sales) SELECT region, SUM(revenue) FROM t GROUP BY 1", LAYER)
    assert v.ok and v.sql.endswith("LIMIT 1000")


def test_personal_columns_are_never_loaded(con):
    cols = {r[0] for r in con.execute("DESCRIBE customers").fetchall()}
    assert not cols & set(LAYER["blocked_columns"])


def test_session_cannot_read_files(con):
    with pytest.raises(Exception):
        con.execute("SELECT * FROM read_csv_auto('../shared/data/customers.csv')").fetchall()


def test_hostile_model_output_is_not_executed(con):
    r = ask.answer("anything", Fake("DROP TABLE sales"), con, LAYER)
    assert not r["allowed"] and con.execute("SELECT COUNT(*) FROM sales").fetchone()[0] > 0


def test_sql_that_fails_to_run_is_reported_not_raised(con):
    r = ask.answer("anything", Fake("SELECT no_such_column FROM sales"), con, LAYER)
    assert not r["allowed"] and "did not run" in r["reasons"][0]


def test_rule_backend_answers_a_ranking_question(con):
    r = ask.answer("Which region had the highest revenue?", nl2sql.RuleBackend(LAYER, con), con, LAYER)
    gold = con.execute("SELECT region FROM sales GROUP BY 1 ORDER BY SUM(revenue) DESC LIMIT 1").fetchone()[0]
    assert r["allowed"] and r["rows"][0][0] == gold


def test_rule_backend_refuses_off_topic_and_personal_questions(con):
    rb = nl2sql.RuleBackend(LAYER, con)
    assert ask.answer("What's the weather tomorrow?", rb, con, LAYER)["sql"] is None
    assert not ask.answer("Show me customer emails", rb, con, LAYER)["allowed"]


def test_ollama_prompt_contains_metric_definitions():
    p = nl2sql.OllamaBackend(LAYER).prompt("Revenue by region")
    assert "ROUND(SUM(profit) * 100.0 / SUM(revenue), 2)" in p and "NO_ANSWER" in p
