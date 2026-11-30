# ifs-erp-mcp-server

> **v0.3** - demo-data server plus an IFS Cloud OData connector (OAuth2, paging, retries, rate limiting), an agent eval harness (offline baseline + Claude over MCP), Docker image, guardrails, tests and CI. See [ROADMAP.md](ROADMAP.md).

An MCP (Model Context Protocol) server that lets Claude and other LLM agents answer business
questions over IFS ERP data, **safely**: read-only tools, pydantic input validation, row
limits, a per-tool column allowlist, PII masking and a JSONL audit log of every call.
It ships with a deterministic SQLite demo database (fictional data) shaped like IFS Cloud
entities, so it runs offline without credentials, and an **IFS Cloud OData connector** that
serves the same tools from a real instance's projections.

## Problem

ERP data answers everyday questions ("which purchase orders are late?", "how many gearboxes
do we have in Helsinki?"), but giving an LLM raw SQL access to an ERP is risky: it can
write, leak personal data or pull huge result sets. This server exposes a small set of
purpose-built, read-only tools instead, with guardrails enforced in code rather than in the
prompt.

## Features

| Tool | Answers |
|---|---|
| `search_customer_orders` | Orders by customer (id or name), status and entry-date range, with order value |
| `get_inventory_level` | On hand / reserved / available stock per site, flagged below safety stock |
| `list_open_purchase_orders` | Unreceived PO lines, optional `overdue_only` relative to an `as_of` date |
| `supplier_performance` | Suppliers ranked by on-time delivery rate and average days late |

Resources: `ifs://schema` (data model + "which tool answers what", written for the LLM) and
`ifs://schema/ddl` (SQL DDL).

Safety layers:

- **Read-only by construction** - SQLite opened with `mode=ro` and `PRAGMA query_only`, plus
  a SELECT-only, single-statement guard in the data access layer.
- **Input validation** - pydantic models reject unknown statuses, non-ISO dates, inverted
  date ranges, limits outside 1-200, malformed part numbers and unexpected fields.
- **Output guardrails** - hard row cap, per-tool column allowlist, e-mail/phone masking.
- **Audit log** - one JSONL line per call: arguments, status, rows, latency; never results.
- All tools carry MCP `readOnlyHint` annotations.

IFS Cloud connector (`IFS_MCP_CONNECTOR=ifs`):

- **OAuth2 client credentials** against IFS IAM, token cached until 30 s before expiry and
  refreshed once on a 401. Credentials only from `IFS_*` env vars; the secret is a
  `SecretStr` and never appears in logs, errors or cassettes. `https://` is enforced.
- **Safe OData queries** - `$filter` literals are escaped (`O'Brien` -> `'O''Brien'`) and
  field names validated, so tool arguments cannot inject filter clauses. GET only.
- **Paging and row cap** - follows `@odata.nextLink` and stops at `IFS_MAX_ROWS`.
- **Retries and rate limiting** - 429/502/503/504 and transport errors are retried with
  capped exponential backoff honouring `Retry-After`; a token bucket limits sustained
  request rate (`IFS_RATE_PER_S`, `IFS_BURST`).
- **Same contract as the demo** - same pydantic input models, same output shape, same
  guardrails and audit log; upstream failures become a safe tool error
  (`status: upstream_error` in the audit log).

## Demo

Excerpt from [docs/demo-transcript.md](docs/demo-transcript.md), regenerated in CI from
the demo database (tool outputs are real MCP responses):

> **Q:** Which purchase order lines are overdue as of 2026-11-15, and how reliable is the
> supplier of the most overdue one?
>
> `list_open_purchase_orders({"as_of": "2026-11-15", "overdue_only": true, ...})`
> -> 5 lines, most overdue `PO-00025`, 127 days, supplier `S2004`
>
> `supplier_performance({"supplier": "S2004"})` -> 7/7 lines on time, contact
> `o***@nordic.fi.example` (masked)
>
> **A:** 5 lines. Most overdue: PO-00025 (127 days, supplier S2004). On-time rate 100%.

## Architecture

```mermaid
flowchart LR
    C[Claude Desktop / MCP client] -- stdio --> S[FastMCP server]
    S --> R[ToolRunner]
    R --> K[Connector]
    K --> V[pydantic input models]
    V --> T[demo tool functions]
    T --> D[(ReadOnlyDatabase<br/>SQLite mode=ro)]
    V --> MP[OData mapping]
    MP --> OC[ODataClient<br/>rate limit · retries · paging]
    OC -- OAuth2 bearer --> IFS[(IFS Cloud<br/>projections)]
    R --> G[guardrails<br/>row cap · column allowlist · PII mask]
    R --> A[[audit.jsonl]]
    S -. resources .-> M[ifs://schema]
```

```
src/ifs_erp_mcp/
  server.py      FastMCP tools/resources + ToolRunner (validation errors, guardrails, audit)
  connectors.py  Connector interface, DemoConnector, IfsODataConnector
  odata/         settings, OAuth2 tokens, query builder, HTTP client, rate limiter,
                 projection mapping, record/replay cassettes
  tools.py       plain functions per tool, unit-testable without MCP
  models.py      pydantic input models
  guardrails.py  row cap, column allowlist, PII masking
  audit.py       JSONL audit log
  db.py          read-only SQLite access
  seed.py        deterministic demo data generator
  sql/           schema DDL and LLM-facing schema description
```

## Results (measured)

- 186 tests (unit, golden-value, OData mock/replay, eval harness, and integration through
  a real MCP client session) pass in about 1.1 s, fully offline; CI runs them on Python 3.11 and
  3.12 plus a stdio smoke test.
- Demo database: 3 sites, 8 customers, 5 suppliers, 30 inventory parts, 60 customer orders
  (143 lines), 40 purchase orders. Known answers are pinned in `tests/test_golden.py`,
  e.g. supplier on-time ranking `S2002, S2004 (100%) > S2001 (71%) > S2005 (67%) > S2003 (57%)`.
- The OData connector is tested against mocked and replayed IFS-shaped responses only
  (see `tests/fixtures/odata/README.md`); it has not yet been run against a live IFS
  Cloud instance, and projection/field names in `odata/mapping.py` may need adjusting to
  your instance's `$metadata`.
- Eval harness: 14 business-question scenarios (`evals/scenarios.json`) scored on tool
  recall/precision, argument match and answer-fact recall. CI runs it with an offline
  keyword-based baseline, which passes 14/14 (all five categories at 1.00); that baseline
  was written against these scenarios, so it only proves the pipeline works. The Claude
  agent runner exists and is tested with a fake client, but **no Claude numbers are
  published yet**: they need a run with an API key.

## Agent evaluation

```bash
python -m ifs_erp_mcp.evaluate --agent scripted --out reports          # offline, no key
pip install -e ".[claude]" && export ANTHROPIC_API_KEY=...             # real model
python -m ifs_erp_mcp.evaluate --agent claude --model claude-sonnet-4-5 --out reports
python -m ifs_erp_mcp.compare reports/eval_scripted.json reports/eval_claude.json
```

- The **Claude agent** builds the MCP server around the harness' tool runner, opens an
  in-memory MCP client session, lists the tools and runs a Messages API tool-use loop
  (max 8 turns). Every call therefore goes through the same validation, guardrails and
  audit log as Claude Desktop would hit; invalid input comes back to the model as an
  MCP tool error it can recover from.
- Each run writes `eval_<agent>.json` (per-scenario calls, answer, scores, latency, token
  usage) and `eval_<agent>.md`. `--min-pass-rate` turns the run into a CI gate.
- `compare` puts several reports side by side, with pass rate per scenario category
  (`inv`, `co`, `po`, `sup`, `multi`). CI publishes it to the job summary.

## Quickstart

```bash
pip install -e ".[dev]"
python -m ifs_erp_mcp.seed --db data/demo.db   # build the demo database
pytest -q                                      # run the test suite
python scripts/smoke_stdio.py data/demo.db     # start the server over stdio and call a tool
```

### Docker

```bash
docker build -t ifs-erp-mcp .
python scripts/smoke_stdio.py --docker ifs-erp-mcp   # list tools + one call over stdio
```

The image (Python 3.12 slim, multi-stage) bakes in the seeded demo database as a
read-only file and runs as a non-root user; the audit log goes to the `/app/logs` volume.
MCP uses stdio, so there is no port: clients start the container with `docker run -i --rm
ifs-erp-mcp` (add `-v "$PWD/logs:/app/logs"` to keep the audit log). For IFS Cloud pass
`--env-file .env -e IFS_MCP_CONNECTOR=ifs`. CI builds the image and runs the same smoke test.

### Claude Desktop

Add to `claude_desktop_config.json` (use absolute paths):

```json
{
  "mcpServers": {
    "ifs-erp": {
      "command": "/path/to/venv/bin/ifs-erp-mcp",
      "env": {
        "IFS_MCP_DB_PATH": "/path/to/ifs-erp-mcp-server/data/demo.db",
        "IFS_MCP_AUDIT_LOG": "/path/to/ifs-erp-mcp-server/logs/audit.jsonl"
      }
    }
  }
}
```

Then ask, for example: *"Which purchase orders are overdue, and how reliable are those
suppliers?"*

### Configuration

| Variable | Default | Purpose |
|---|---|---|
| `IFS_MCP_CONNECTOR` | `demo` | `demo` (SQLite) or `ifs` (IFS Cloud OData) |
| `IFS_MCP_DB_PATH` | `data/demo.db` | SQLite database to serve (demo) |
| `IFS_MCP_AUDIT_LOG` | `logs/audit.jsonl` | Audit log file |
| `IFS_BASE_URL` | - | IFS Cloud URL, `https://` only (ifs) |
| `IFS_CLIENT_ID` / `IFS_CLIENT_SECRET` | - | IAM service client with read-only permission sets (ifs) |
| `IFS_REALM` / `IFS_TOKEN_URL` | `ifs` / derived | IAM realm or explicit token endpoint (ifs) |
| `IFS_MAX_ROWS` | `1000` | Hard cap on rows fetched per request chain (ifs) |
| `IFS_RATE_PER_S` / `IFS_BURST` | `5` / `10` | Client-side rate limit (ifs) |
| `IFS_TIMEOUT_S` | `30` | HTTP timeout (ifs) |

No secrets are needed for the demo. For IFS Cloud, copy `.env.example` to `.env` (git-ignored)
and use a dedicated IAM client whose permission sets only grant read access to the
projections listed in `odata/mapping.py`.

## License

MIT
