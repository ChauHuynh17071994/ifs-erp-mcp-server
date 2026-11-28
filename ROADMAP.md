# Roadmap

Each item is one small, reviewable commit. Stack: Python 3.11+, official `mcp` Python SDK, SQLite demo DB, pytest.

## v0.1 — server with demo data
- [x] Repository setup, license, roadmap
- [x] pyproject, package layout, ruff + pytest config
- [x] Demo dataset: SQLite schema mirroring IFS entities (customer orders, purchase orders, inventory parts, suppliers)
- [x] Seed script with realistic fictional data
- [x] Data access layer with a read-only connection
- [x] MCP tool: search_customer_orders (filters: customer, status, date range)
- [x] MCP tool: get_inventory_level (part number, site)
- [x] MCP tool: list_open_purchase_orders (supplier, overdue flag)
- [ ] MCP tool: supplier_performance (on-time delivery rate)
- [ ] MCP resource: schema description for the LLM
- [ ] Input validation with pydantic models for every tool
- [ ] Guardrails: row limits, allowed columns, PII masking
- [ ] Audit log of every tool call (JSONL)
- [ ] Unit tests per tool
- [ ] Integration test driving the server through an MCP client session
- [ ] CI: lint + tests
- [ ] README: architecture diagram, tool list, Claude Desktop config example

## v0.2 — real IFS connectivity
- [ ] Connector interface: demo SQLite vs IFS Cloud OData REST API
- [ ] IFS OData client with auth via env vars (no secrets in repo)
- [ ] Mapping layer from IFS projections to tool outputs
- [ ] Recorded-response tests for the OData client
- [ ] Rate limiting and retries

## v0.3 — agent evaluation
- [ ] Scenario set: business questions + expected tool calls
- [ ] Eval harness that runs Claude against the server and scores tool selection and answer accuracy
- [ ] Dockerfile
- [ ] Demo GIF / transcript in README
