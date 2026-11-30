# MCP server over stdio with the seeded demo database baked in.
#   docker build -t ifs-erp-mcp .
#   docker run -i --rm ifs-erp-mcp            # speaks MCP on stdin/stdout
# For IFS Cloud: docker run -i --rm --env-file .env -e IFS_MCP_CONNECTOR=ifs ifs-erp-mcp
FROM python:3.12-slim AS build
WORKDIR /src
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    IFS_MCP_DB_PATH=/app/data/demo.db \
    IFS_MCP_AUDIT_LOG=/app/logs/audit.jsonl
COPY --from=build /install /usr/local
RUN useradd --create-home --uid 10001 mcp \
    && mkdir -p /app/data /app/logs \
    && python -m ifs_erp_mcp.seed --db /app/data/demo.db \
    && chmod 0444 /app/data/demo.db \
    && chown -R mcp:mcp /app/logs
WORKDIR /app
USER mcp
# stdio transport: no port; audit log volume optional (-v $PWD/logs:/app/logs)
VOLUME ["/app/logs"]
ENTRYPOINT ["ifs-erp-mcp"]
