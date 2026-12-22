"""Offline tests. The model is a scripted fake; the database is a tiny fixture.

Tests marked `real_data` also run every gold query of the eval set against the
real Olist database when data/olist.duckdb exists, and are skipped otherwise.
"""

import json
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace as NS

import duckdb
import pytest

from sqlagent import agent, chart, db, scoring

REAL_DB = Path("data/olist.duckdb")
EVAL = Path("eval/questions.jsonl")


@pytest.fixture
def mini_db(tmp_path):
    path = tmp_path / "mini.duckdb"
    con = duckdb.connect(str(path))
    con.execute("CREATE TABLE orders (order_id VARCHAR, order_status VARCHAR, "
                "order_purchase_timestamp TIMESTAMP)")
    con.execute("INSERT INTO orders VALUES ('a','delivered','2017-01-05'), "
                "('b','delivered','2017-02-10'), ('c','canceled','2017-02-11')")
    con.execute("CREATE TABLE order_items (order_id VARCHAR, price DOUBLE)")
    con.execute("INSERT INTO order_items VALUES ('a', 10), ('b', 20), ('b', 5), ('c', 99)")
    con.close()
    return path


# --- guards -------------------------------------------------------------------

@pytest.mark.parametrize("sql", [
    "DROP TABLE orders",
    "SELECT 1; DELETE FROM orders",
    "SELECT * FROM read_csv_auto('/etc/passwd')",
    "COPY orders TO '/tmp/x.csv'",
    "ATTACH 'other.db'",
    "INSTALL httpfs",
])
def test_unsafe_sql_is_rejected(mini_db, sql):
    with pytest.raises(db.QueryError):
        db.run(db.connect(mini_db), sql)


def test_engine_blocks_file_access_even_without_the_regex(mini_db):
    con = db.connect(mini_db)
    with pytest.raises(duckdb.Error):
        con.execute("SELECT * FROM '/etc/hostname'").fetchall()


def test_connection_is_read_only(mini_db):
    with pytest.raises(duckdb.Error):
        db.connect(mini_db).execute("DELETE FROM orders")


def test_results_are_capped(mini_db):
    out = db.run(db.connect(mini_db), "SELECT * FROM range(500)", max_rows=100)
    assert len(out["rows"]) == 100 and out["truncated"]


# --- scoring ------------------------------------------------------------------

def test_same_numbers_different_column_names_and_order():
    gold = [("SP", 100.0), ("RJ", 50.0)]
    pred = [(100.004, "sp", "extra"), (50.0, "rj", "extra")]
    assert scoring.same_result(gold, pred, ordered=True)


def test_share_as_percentage_counts():
    assert scoring.same_result([(0.0811,)], [(8.11,)])


def test_wrong_number_fails():
    assert not scoring.same_result([(137.42,)], [(160.0,)])


def test_order_matters_only_for_rankings():
    gold = [("a", 3), ("b", 2)]
    swapped = [("b", 2), ("a", 3)]
    assert scoring.same_result(gold, swapped, ordered=False)
    assert not scoring.same_result(gold, [("b", 3), ("a", 2)], ordered=True)


def test_dates_compare_by_day():
    assert scoring.same_result([(datetime(2017, 1, 1), 1)], [("2017-01-01", 1)])


# --- agent loop with a scripted model ----------------------------------------

def tool_use(id_, name, input_):
    return NS(type="tool_use", id=id_, name=name, input=input_,
              model_dump=lambda **_: {"type": "tool_use", "id": id_, "name": name, "input": input_})


class FakeClient:
    def __init__(self, responses):
        self.responses, self.requests = list(responses), []

    def create(self, **kw):
        self.requests.append({**kw, "messages": list(kw["messages"])})
        return self.responses.pop(0)


GMV_SQL = ("SELECT SUM(i.price) AS gmv FROM order_items i JOIN orders o USING (order_id) "
           "WHERE o.order_status NOT IN ('canceled','unavailable')")
CHART = {"type": "none", "x": "", "y": "", "title": ""}


def test_agent_explores_recovers_from_error_and_submits(mini_db):
    client = FakeClient([
        NS(stop_reason="tool_use", content=[tool_use("t1", "run_sql", {"sql": "SELECT * FROM nope"})]),
        NS(stop_reason="tool_use", content=[tool_use("t2", "run_sql", {"sql": GMV_SQL})]),
        NS(stop_reason="tool_use", content=[tool_use("t3", "submit_answer",
                                                     {"sql": GMV_SQL, "answer": "GMV is 35.", "chart": CHART})]),
    ])
    ans = agent.ask("What is GMV?", mini_db, client)
    assert ans.answer == "GMV is 35." and ans.sql == GMV_SQL and ans.queries_run == 2
    # the SQL error went back to the model as an error result
    err = client.requests[1]["messages"][-1]["content"][0]
    assert err["tool_use_id"] == "t1" and err["is_error"] is True
    ok = json.loads(client.requests[2]["messages"][-1]["content"][0]["content"])
    assert ok["rows"] == [[35.0]]
    req = client.requests[0]
    assert req["model"] == "claude-opus-5-6" and req["fallbacks"] == "default"
    assert "orders(" in req["system"]  # schema is in the prompt


def test_unsafe_final_sql_is_sent_back(mini_db):
    client = FakeClient([
        NS(stop_reason="tool_use", content=[tool_use("t1", "submit_answer",
                                                     {"sql": "DELETE FROM orders", "answer": "x", "chart": CHART})]),
        NS(stop_reason="tool_use", content=[tool_use("t2", "submit_answer",
                                                     {"sql": GMV_SQL, "answer": "35", "chart": CHART})]),
    ])
    ans = agent.ask("GMV?", mini_db, client)
    assert ans.sql == GMV_SQL
    assert client.requests[1]["messages"][-1]["content"][0]["is_error"] is True


def test_chart_renders(tmp_path):
    res = {"columns": ["month", "gmv"], "rows": [[datetime(2017, m, 1), m * 10.0] for m in range(1, 13)]}
    out = chart.render(res, {"type": "line", "x": "month", "y": "gmv", "title": "GMV"}, tmp_path / "c.png")
    assert out and out.stat().st_size > 1000
    assert chart.render(res, {"type": "bar", "x": "nope", "y": "gmv", "title": ""}, tmp_path / "d.png") is None


# --- the eval set itself ------------------------------------------------------

@pytest.mark.skipif(not REAL_DB.exists(), reason="run `python -m sqlagent.data` first")
def test_every_gold_query_runs_and_scores_itself():
    con = db.connect(REAL_DB)
    for line in EVAL.read_text().splitlines():
        q = json.loads(line)
        rows = db.run(con, q["sql"], max_rows=1000)["rows"]
        assert rows, q["id"]
        assert scoring.same_result(rows, rows, ordered=q.get("ordered", False)), q["id"]


@pytest.mark.skipif(not REAL_DB.exists(), reason="run `python -m sqlagent.data` first")
def test_common_mistakes_are_caught():
    """The scorer must fail the classic text-to-SQL errors on real data."""
    con = db.connect(REAL_DB)
    gold = db.run(con, "SELECT ROUND(SUM(i.price), 2) FROM order_items i JOIN orders o USING (order_id) "
                       "WHERE o.order_status NOT IN ('canceled','unavailable') "
                       "AND year(o.order_purchase_timestamp) = 2017")["rows"]
    with_freight = db.run(con, "SELECT SUM(i.price + i.freight_value) FROM order_items i JOIN orders o "
                               "USING (order_id) WHERE o.order_status NOT IN ('canceled','unavailable') "
                               "AND year(o.order_purchase_timestamp) = 2017")["rows"]
    payments = db.run(con, "SELECT SUM(p.payment_value) FROM order_payments p JOIN orders o USING (order_id) "
                           "WHERE year(o.order_purchase_timestamp) = 2017")["rows"]
    assert not scoring.same_result(gold, with_freight)
    assert not scoring.same_result(gold, payments)
    customers_by_id = db.run(con, "SELECT COUNT(*) FROM (SELECT customer_id FROM orders GROUP BY 1 "
                                  "HAVING COUNT(*) > 1)")["rows"]
    repeat = db.run(con, "SELECT COUNT(*) FROM (SELECT c.customer_unique_id FROM orders o JOIN customers c "
                         "USING (customer_id) GROUP BY 1 HAVING COUNT(DISTINCT o.order_id) > 1)")["rows"]
    assert not scoring.same_result(repeat, customers_by_id)
