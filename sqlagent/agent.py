"""Text-to-SQL agent: Claude explores the schema, runs queries, and answers.

Manual tool-use loop on the Messages API. The model can only read: every query
goes through `db.run`, which accepts a single SELECT on a read-only connection
with file and network access turned off.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import db

log = logging.getLogger("sqlagent")

MODEL = "claude-opus-5-6"
MAX_TURNS = 15
SEMANTIC = (Path(__file__).parent / "semantic.md").read_text()

SYSTEM_PROMPT = """\
You are a data analyst answering business questions about an e-commerce
marketplace (Olist, Brazil) with SQL on DuckDB.

Work like this:
1. Write a query with run_sql. Check that the result makes sense (row counts,
   NULLs, units). If a value surprises you, look closer before answering.
2. When you are confident, call submit_answer once, with the final SQL, a short
   answer in plain English with the key numbers, and a chart suggestion.

The final SQL must return exactly the numbers the answer is based on, so anyone
can re-run it. Keep the answer under 80 words. Mention caveats only when they
change the reading (partial months, small samples). If the data cannot answer
the question, say so in the answer and submit the closest useful query.

## Schema
{schema}

{semantic}
"""

TOOLS = [
    {
        "name": "run_sql",
        "description": (
            "Run one read-only DuckDB SELECT and get up to 100 rows back as JSON. "
            "Use it to explore and to check results before answering."
        ),
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {"sql": {"type": "string"}},
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
    {
        "name": "submit_answer",
        "description": "Submit the final answer. Call it exactly once, at the end.",
        "strict": True,
        "input_schema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string", "description": "The query that produces the answer."},
                "answer": {"type": "string", "description": "Short answer with the key numbers."},
                "chart": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "enum": ["bar", "line", "none"]},
                        "x": {"type": "string", "description": "Result column for the x axis."},
                        "y": {"type": "string", "description": "Result column for the y axis."},
                        "title": {"type": "string"},
                    },
                    "required": ["type", "x", "y", "title"],
                    "additionalProperties": False,
                },
            },
            "required": ["sql", "answer", "chart"],
            "additionalProperties": False,
        },
    },
]


@dataclass
class Answer:
    question: str
    sql: str = ""
    answer: str = ""
    chart: dict = field(default_factory=lambda: {"type": "none", "x": "", "y": "", "title": ""})
    queries_run: int = 0
    turns: int = 0
    error: str | None = None


def _to_param(block: Any) -> dict:
    return block.model_dump(exclude_none=True) if hasattr(block, "model_dump") else dict(block)


def ask(question: str, db_path: str | Path, client: Any, effort: str = "medium") -> Answer:
    """`client` is `anthropic.Anthropic().beta.messages` (or a fake in tests)."""
    con = db.connect(db_path)
    system = SYSTEM_PROMPT.format(schema=db.schema(con), semantic=SEMANTIC)
    messages: list[dict] = [{"role": "user", "content": question}]
    result = Answer(question=question)

    for turn in range(1, MAX_TURNS + 1):
        result.turns = turn
        response = client.create(
            model=MODEL,
            max_tokens=16000,
            system=system,
            thinking={"type": "adaptive"},
            output_config={"effort": effort},
            tools=TOOLS,
            tool_choice={"type": "auto"},
            messages=messages,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        )
        stop = response.stop_reason
        if stop == "schema_enforcement_failed":
            continue  # run none of its tool calls; ask again
        messages.append({"role": "assistant", "content": [_to_param(b) for b in response.content]})

        if stop == "pause_turn":
            continue
        if stop == "refusal":
            result.error = "refusal"
            return result
        if stop != "tool_use":
            # The model answered in text without submitting: nudge once per turn.
            messages.append({"role": "user",
                             "content": "Please call submit_answer with your final SQL and answer."})
            continue

        tool_results = []
        for block in response.content:
            if getattr(block, "type", "") != "tool_use":
                continue
            if block.name == "submit_answer":
                try:
                    db.check_sql(block.input["sql"])
                except db.QueryError as exc:
                    tool_results.append({"type": "tool_result", "tool_use_id": block.id,
                                         "content": f"Final SQL rejected: {exc}", "is_error": True})
                    continue
                result.sql = block.input["sql"]
                result.answer = block.input["answer"]
                result.chart = block.input["chart"]
                return result
            if block.name == "run_sql":
                result.queries_run += 1
                try:
                    out = db.run(con, block.input["sql"])
                    content, is_error = json.dumps(out, default=str), False
                except db.QueryError as exc:
                    content, is_error = str(exc), True
                log.info("run_sql %s -> %s", block.input["sql"][:120], "error" if is_error else "ok")
            else:
                content, is_error = f"Unknown tool {block.name}.", True
            tool_results.append({"type": "tool_result", "tool_use_id": block.id,
                                 "content": content, "is_error": is_error})
        messages.append({"role": "user", "content": tool_results})

    result.error = f"no answer after {MAX_TURNS} turns"
    return result
