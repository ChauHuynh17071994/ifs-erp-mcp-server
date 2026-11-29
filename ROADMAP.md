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
- [x] MCP tool: supplier_performance (on-time delivery rate)
- [x] MCP resource: schema description for the LLM
- [x] Input validation with pydantic models for every tool
- [x] Guardrails: row limits, allowed columns, PII masking
- [x] Audit log of every tool call (JSONL)
- [x] Unit tests per tool
- [x] Integration test driving the server through an MCP client session
- [x] CI: lint + tests
- [x] README: architecture diagram, tool list, Claude Desktop config example

## v0.2 — real IFS connectivity
- [x] Connector interface: demo SQLite vs IFS Cloud OData REST API
- [x] IFS OData client with auth via env vars (no secrets in repo)
  - [x] Settings loaded from env vars, secret never printed
  - [x] OAuth2 client-credentials token provider with caching
  - [x] OData query builder ($filter, $select, $orderby, $top) with safe literal escaping
  - [x] HTTP client with server-driven paging (@odata.nextLink) and a row cap
- [ ] Mapping layer from IFS projections to tool outputs
  - [ ] Customer orders and inventory
  - [ ] Purchase orders and supplier performance
  - [ ] IfsODataConnector registered as `IFS_MCP_CONNECTOR=ifs`
- [ ] Recorded-response tests for the OData client
- [ ] Rate limiting and retries
  - [ ] Retries with exponential backoff on 429/5xx, honouring Retry-After
  - [ ] Client-side token-bucket rate limiter
- [ ] README and .env.example for the IFS connector

## v0.3 — agent evaluation
- [ ] Scenario set: business questions + expected tool calls
- [ ] Eval harness that runs Claude against the server and scores tool selection and answer accuracy
- [ ] Dockerfile
- [ ] Demo GIF / transcript in README
