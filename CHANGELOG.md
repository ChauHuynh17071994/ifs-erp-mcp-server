# Changelog

## 0.5.0 - 2026-12-29

Access control, paging and caching.

- Roles (`IFS_MCP_ROLE` / `--role`: `admin`, `planner`, `buyer`, `sales`): only the
  role's tools are registered, prompts that need other tools are hidden, and a direct
  call to another tool is refused and audited as `denied`. Default `admin` keeps every tool.
- Cursor paging for `search_customer_orders` and `list_open_purchase_orders`
  (`cursor` in, `next_cursor` out), bound to the filters; `LIMIT/OFFSET` on the demo,
  `$top/$skip` on IFS Cloud. Open PO lines now sort by line number as a final tiebreaker.
- `get_purchase_order`: one PO with its lines, `received`, `days_late` and `overdue` per
  line, on both connectors.
- Optional TTL result cache in the tool runner (`IFS_MCP_CACHE_TTL`, off by default);
  hits are audited with `cached: true`.
- `ifs-erp-mcp-audit` reports denied calls and the cache hit rate.
- Command line: `--role`, `--db`, `--transport stdio|streamable-http`, `--host`, `--port`.
- 3 new eval scenarios (22 in total); offline baseline 22/22.

## 0.4.0 - 2026-12-25

Order fulfilment and shortages.

- `get_customer_order`: one order with its lines; per line the stock at the order's site
  and whether it can ship, with lines for one part sharing that stock in line order.
- `inventory_shortages`: parts below safety stock per site with open PO cover, earliest
  planned receipt, `covered` and `receipt_overdue`.
- Both tools on the IFS Cloud OData connector too, with the same rules (shared helpers).
- MCP prompts: `overdue_po_review`, `shortage_check`, `order_fulfilment`.
- `ifs-erp-mcp-audit`: audit-log summary per tool (statuses, failure rate, p50/p95
  latency, average rows) with a `--max-failure-rate` gate; CI gates the eval run on it.
- Eval runs write `audit_<agent>.jsonl`, fresh per run.
- 5 new eval scenarios (19 in total, categories `ord` and `short`); offline baseline
  19/19. Demo transcript extended with both new tools.

## 0.3.0 - 2026-11-30

Agent evaluation and packaging.

- 14 business-question scenarios with expected tool calls and answer facts.
- Scoring: tool recall/precision, argument match, answer-fact recall, pass/fail.
- Offline scripted baseline agent; eval CLI with JSON/markdown reports and a pass-rate gate.
- Claude agent (`--agent claude`, optional `[claude]` extra) that runs a tool-use loop over
  a real in-memory MCP session; token usage recorded in reports.
- `compare` CLI: agents side by side with pass rate per scenario category.
- Multi-stage Docker image with a read-only seeded demo DB and non-root user; CI builds
  it and smoke tests it over stdio.
- Reproducible demo transcript (`docs/demo-transcript.md`), checked for drift in CI.

## 0.2.0 - 2026-11-29

IFS Cloud connectivity.

- `IfsODataConnector` (`IFS_MCP_CONNECTOR=ifs`) serving the same four tools from IFS Cloud
  OData projections, with the same input validation, guardrails and audit log.
- Settings from `IFS_*` env vars; client secret held as `SecretStr`; `https://` enforced.
- OAuth2 client-credentials token provider with expiry-aware caching and 401 refresh.
- OData query builder with literal escaping and field-name validation.
- HTTP client with `@odata.nextLink` paging and a row cap.
- Retries on 429/502/503/504 and transport errors (exponential backoff, `Retry-After`).
- Token-bucket rate limiter (`IFS_RATE_PER_S`, `IFS_BURST`).
- Record/replay cassette transports; recorder never writes tokens or credentials.
- Upstream failures returned as safe tool errors, audited as `upstream_error`.

## 0.1.0 - 2026-11-28

Demo server: four read-only tools over a seeded SQLite database, schema resources,
pydantic validation, output guardrails (row cap, column allowlist, PII masking), JSONL
audit log, MCP integration test and CI.
