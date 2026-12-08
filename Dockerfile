# ecl-mcp server image, read-only, streamable HTTP on port 8000.
# Written for OpenShift: runs as any UID, writes nothing to disk.
FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE.txt /app/
COPY src /app/src
RUN pip install --no-cache-dir "/app[mcp]"

ENV PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    PORT=8000

EXPOSE 8000
USER 1001

# Credentials (ECL_USER, ECL_PASSWORD) and ECL_MCP_ALLOWED_HOSTS come from the
# environment. Writing stays off unless ECL_MCP_ALLOW_WRITE=1 is set.
CMD ["sh", "-c", "exec ecl-mcp --http --host 0.0.0.0 --port ${PORT}"]
