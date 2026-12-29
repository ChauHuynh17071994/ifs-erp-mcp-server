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
- [x] Mapping layer from IFS projections to tool outputs
  - [x] Customer orders and inventory
  - [x] Purchase orders and supplier performance
  - [x] IfsODataConnector registered as `IFS_MCP_CONNECTOR=ifs`
- [x] Recorded-response tests for the OData client
- [x] Rate limiting and retries
  - [x] Retries with exponential backoff on 429/5xx, honouring Retry-After
  - [x] Client-side token-bucket rate limiter
- [x] README and .env.example for the IFS connector

## v0.3 — agent evaluation
- [x] Scenario set: business questions + expected tool calls
- [x] Eval harness that runs Claude against the server and scores tool selection and answer accuracy
  - [x] Scoring: tool selection, argument match and answer-fact recall per scenario
  - [x] Offline scripted agent so the harness runs in CI without an API key
  - [x] Claude agent runner over a real MCP session (needs ANTHROPIC_API_KEY, not in CI)
  - [x] Report: JSON + markdown table, measured numbers in README
- [x] Dockerfile
- [x] Demo GIF / transcript in README

## v0.4 — order fulfilment and shortages
v0.3 answers questions about one entity at a time. Planners ask cross-entity questions: "can we ship this order from stock?", "which parts are short and is a purchase order on the way?". These need new read-only tools, not more prompt work.
- [x] Tool `get_customer_order`: one order with its lines and, per line, stock available at the order's site and whether it can ship
- [x] Tool `inventory_shortages`: parts below safety stock per site, with open purchase order quantity, earliest planned receipt and whether the shortage is covered
- [x] OData mapping for both new tools (IFS connector parity)
- [x] MCP prompts: reusable prompt templates for overdue PO review and shortage check
- [x] `ifs-erp-mcp-audit` CLI: summary of the audit log (calls per tool, error rate, p50/p95 latency)
- [x] Eval scenarios for the new tools; offline baseline updated, CI gate stays at 100%
- [x] README and schema description: new tools, prompts, audit report, measured numbers
- [x] Release 0.4.0: version bump and changelog

## v0.5 — access control, paging and caching
A real deployment serves more than one kind of user: a buyer should not see sales order values, a sales rep does not need supplier performance. Result sets also grow past one page, and agents repeat the same lookups within a conversation.
- [x] Roles: `IFS_MCP_ROLE` (planner, buyer, sales, admin) decides which tools are registered; the runner refuses others and audits them as `denied`
- [x] Cursor paging for `search_customer_orders` and `list_open_purchase_orders` on the demo connector (`cursor` in, `next_cursor` out, bound to the filters)
- [x] Cursor paging on the IFS OData connector (`$skip`)
- [x] Tool `get_purchase_order`: one purchase order with its lines, received/open state and days late per line
- [ ] OData mapping for `get_purchase_order`
- [ ] Result cache in the runner with a TTL (`IFS_MCP_CACHE_TTL`, off by default); cache hits audited
- [ ] `ifs-erp-mcp-audit`: denied calls and cache hit rate in the summary
- [ ] Server CLI: `--role`, `--transport stdio|streamable-http`
- [ ] Eval scenarios for the purchase order tool and paging; offline baseline stays at 100%
- [ ] README and schema description for v0.5 with measured numbers
- [ ] Release 0.5.0: version bump and changelog
