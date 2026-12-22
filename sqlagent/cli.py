"""Command line.

    python -m sqlagent.data                       # download Olist and build data/olist.duckdb
    python -m sqlagent.cli ask "Top 5 categories by revenue?"
    python -m sqlagent.cli eval                   # run the eval set
"""

from __future__ import annotations

import argparse
import json
import logging
import time
from pathlib import Path

from . import chart, db, scoring

DB = Path("data/olist.duckdb")
EVAL = Path("eval/questions.jsonl")


def _client():
    import anthropic
    return anthropic.Anthropic().beta.messages


def cmd_ask(args):
    from . import agent
    logging.basicConfig(level=logging.INFO, format="  %(message)s")
    ans = agent.ask(args.question, DB, _client(), effort=args.effort)
    if ans.error:
        print("Error:", ans.error)
        return
    print("\n" + ans.answer + "\n")
    print(ans.sql)
    result = db.run(db.connect(DB), ans.sql)
    png = chart.render(result, ans.chart, args.chart)
    if png:
        print(f"\nChart saved to {png}")


def cmd_eval(args):
    from . import agent
    con = db.connect(DB)
    client = _client()
    items = [json.loads(l) for l in EVAL.read_text().splitlines() if l.strip()]
    if args.only:
        items = [q for q in items if q["id"] in args.only.split(",")]
    rows, correct = [], 0
    for q in items:
        t0 = time.time()
        ans = agent.ask(q["question"], DB, client, effort=args.effort)
        ok, err = False, ans.error
        if not err:
            try:
                gold = db.run(con, q["sql"], max_rows=1000)["rows"]
                pred = db.run(con, ans.sql, max_rows=1000)["rows"]
                ok = scoring.same_result(gold, pred, ordered=q.get("ordered", False))
            except db.QueryError as exc:
                err = str(exc)
        correct += ok
        rows.append({"id": q["id"], "ok": ok, "queries": ans.queries_run, "turns": ans.turns,
                     "seconds": round(time.time() - t0, 1), "error": err, "sql": ans.sql,
                     "answer": ans.answer})
        print(f"{'ok  ' if ok else 'MISS'} {q['id']} {q['question'][:70]}")
    print(f"\nExecution accuracy: {correct}/{len(items)} ({correct / len(items):.0%})")
    out = Path("eval/results.jsonl")
    out.write_text("\n".join(json.dumps(r, default=str) for r in rows) + "\n")
    print(f"Details in {out}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="sqlagent")
    p.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ask")
    a.add_argument("question")
    a.add_argument("--chart", default="chart.png")
    e = sub.add_parser("eval")
    e.add_argument("--only", help="comma-separated question ids")
    args = p.parse_args(argv)
    {"ask": cmd_ask, "eval": cmd_eval}[args.cmd](args)


if __name__ == "__main__":
    main()
