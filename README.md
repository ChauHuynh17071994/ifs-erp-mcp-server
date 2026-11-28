# ifs-erp-mcp-server

> **v0.1** - demo-data server with guardrails, tests and CI. Next: real IFS Cloud OData connector (v0.2). See [ROADMAP.md](ROADMAP.md).

An MCP (Model Context Protocol) server that lets Claude and other LLM agents answer business
questions over IFS ERP data, **safely**: read-only tools, pydantic input validation, row
limits, a per-tool column allowlist, PII masking and a JSONL audit log of every call.
It ships with a deterministic SQLite demo database (fictional data) shaped like IFS Cloud
entities, so it runs offline without credentials.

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

## Architecture

```mermaid
flowchart LR
    C[Claude Desktop / MCP client] -- stdio --> S[FastMCP server]
    S --> R[ToolRunner]
    R --> K[Connector]
    K --> V[pydantic input models]
    V --> T[tool functions]
    T --> D[(ReadOnlyDatabase<br/>SQLite mode=ro)]
    T --> G[guardrails<br/>row cap · column allowlist · PII mask]
    G --> R
    R --> A[[audit.jsonl]]
    S -. resources .-> M[ifs://schema]
```

```
src/ifs_erp_mcp/
  server.py      FastMCP tools/resources + ToolRunner (validation errors, guardrails, audit)
  connectors.py  Connector interface + DemoConnector (IFS Cloud OData planned)
  tools.py       plain functions per tool, unit-testable without MCP
  models.py      pydantic input models
  guardrails.py  row cap, column allowlist, PII masking
  audit.py       JSONL audit log
  db.py          read-only SQLite access
  seed.py        deterministic demo data generator
  sql/           schema DDL and LLM-facing schema description
```

## Results (measured)

- 82 tests (unit, golden-value, and integration through a real MCP client session) pass
  in about 0.6 s; CI runs them on Python 3.11 and 3.12 plus a stdio smoke test.
- Demo database: 3 sites, 8 customers, 5 suppliers, 30 inventory parts, 60 customer orders
  (143 lines), 40 purchase orders. Known answers are pinned in `tests/test_golden.py`,
  e.g. supplier on-time ranking `S2002, S2004 (100%) > S2001 (71%) > S2005 (67%) > S2003 (57%)`.
- Agent-level evaluation (tool selection and answer accuracy with Claude) is planned for
  v0.3; no agent numbers are reported until they are measured.

## Quickstart

```bash
pip install -e ".[dev]"
python -m ifs_erp_mcp.seed --db data/demo.db   # build the demo database
pytest -q                                      # run the test suite
python scripts/smoke_stdio.py data/demo.db     # start the server over stdio and call a tool
```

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
| `IFS_MCP_CONNECTOR` | `demo` | Data source connector |
| `IFS_MCP_DB_PATH` | `data/demo.db` | SQLite database to serve |
| `IFS_MCP_AUDIT_LOG` | `logs/audit.jsonl` | Audit log file |

No secrets are needed for the demo. A real IFS Cloud connector (OData, credentials via
environment variables) is planned for v0.2; see `.env.example`.

## License

MIT
