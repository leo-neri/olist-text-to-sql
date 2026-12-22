# Text-to-SQL Analytics Agent (Olist e-commerce data)

Ask a business question in plain English, get an answer with the numbers, the
SQL behind it, and a chart. Claude explores a DuckDB copy of the public Olist
dataset (about 100k real, anonymized orders from a Brazilian marketplace,
2016 to 2018), checks its own results, and submits a query anyone can re-run.

An eval set of 20 questions with hand-written gold SQL measures how often the
agent gets the data right.

```bash
python -m sqlagent.cli ask "Which 5 categories bring the most revenue?"
```

![Example chart](docs/monthly-gmv.png)

*Chart drawn by `sqlagent/chart.py` from one of the eval's reference queries.*

## How it works

```mermaid
flowchart LR
    Q[Question] --> C{Claude}
    C -->|run_sql| G[SQL guard] --> D[(DuckDB<br/>read-only)]
    D -->|rows or error| C
    C -->|submit_answer| A[Answer + SQL + chart spec]
    A --> R[Re-run SQL] --> P[chart.png]
```

- **Context:** the system prompt carries the schema (read from the database) and a
  short semantic layer, `sqlagent/semantic.md`, with the business definitions a
  new analyst gets wrong: GMV excludes freight, valid orders exclude canceled
  ones, a customer is `customer_unique_id` and not `customer_id`, what "late" means.
- **Tools:** `run_sql` to explore and check, `submit_answer` to finish with the
  final SQL, a short answer and a chart suggestion (`bar`, `line` or `none`).
- **Self-correction:** SQL errors go back to the model as tool errors, so it fixes
  its own queries. An unsafe final query is sent back too.
- **Model:** `claude-opus-5-6`, adaptive thinking, `effort` set explicitly
  (`--effort`, default `medium`), strict tool schemas, server-side fallbacks
  (`fallbacks="default"`). Manual tool-use loop on the Messages API.

### Safety

The model writes SQL, so the SQL is treated as untrusted:

1. Only a single `SELECT`/`WITH` statement passes the guard; `COPY`, `ATTACH`,
   `INSTALL`, `PRAGMA`, `SET`, file readers and the like are rejected.
2. The database is opened read-only.
3. DuckDB runs with `enable_external_access = false` and a locked configuration,
   so even a query that gets past the guard cannot read files or the network.
4. Results are capped at 100 rows per call.

Each layer is tested on its own.

## Eval

`eval/questions.jsonl` has 20 questions, from simple counts to the classic traps:
revenue with and without freight, repeat customers by person and not by order,
reviews per category without double counting, month-over-month growth for Black
Friday, late deliveries and their effect on review scores.

Scoring is **execution accuracy**: the agent's SQL and the gold SQL are both run
and their results compared, because two different queries can be equally right.
Column names and order don't matter, extra columns are allowed, numbers match
within 0.5%, a share given as a percentage counts, and row order matters only
for rankings. Details in `sqlagent/scoring.py`.

```bash
python -m sqlagent.cli eval              # all 20 questions
python -m sqlagent.cli eval --only q03,q10
```

It prints the accuracy and writes every answer, query count, time and SQL to
`eval/results.jsonl`. Run it before and after a prompt change to see whether the
change helped.

The tests also check the eval itself: every gold query runs on the real data,
and the scorer fails the classic mistakes (adding freight to revenue, using
payments instead of item prices, counting repeat customers by `customer_id`).

## Run it

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python -m sqlagent.data          # downloads the CSVs and builds data/olist.duckdb
```

Then, with Anthropic API access:

```bash
ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart
python -m sqlagent.cli ask "What share of delivered orders arrived late?"
```

## Tests

```bash
pytest -q
```

19 tests, no API key needed: the model is a scripted fake. They cover the SQL
guard and read-only engine, the scorer, the agent loop (error recovery, unsafe
final SQL, tool results matched by id), chart rendering, and the eval set against
the real data when it has been downloaded.

## Data

[Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce),
CC BY-NC-SA 4.0. It is not stored in this repository: `sqlagent/data.py` downloads
it from Olist's public GitHub repository.

## Layout

```
sqlagent/
  data.py       download and build the DuckDB file
  db.py         read-only connection, SQL guard, schema for the prompt
  semantic.md   business definitions given to the model
  agent.py      the tool-use loop
  scoring.py    execution accuracy
  chart.py      bar and line charts with matplotlib
  cli.py        ask / eval
eval/questions.jsonl
tests/
```

## License

Code: MIT. Data: see above.
