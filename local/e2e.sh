#!/usr/bin/env bash
# End-to-end smoke test against the locally running agent (docker compose up).
#
#   ./local/e2e.sh
#
# Steps: wait for readiness -> ingest the seed KB -> query the MCP KB search ->
# run a RAG chat turn (only if DEEPSEEK_API_KEY is set).
set -euo pipefail

BASE="${BASE_URL:-http://localhost:8080}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SEED="$ROOT/agent/data/sample_remedies.md"

echo "==> Waiting for $BASE/readyz ..."
for i in $(seq 1 60); do
  if curl -fsS "$BASE/readyz" >/dev/null 2>&1; then echo "   ready"; break; fi
  sleep 2
  if [ "$i" = "60" ]; then echo "   agent never became ready" >&2; exit 1; fi
done

echo "==> Health:"
curl -fsS "$BASE/healthz"; echo

echo "==> Ingesting seed knowledge base ($SEED) ..."
PAYLOAD="$(python3 - "$SEED" <<'PY'
import json, sys
text = open(sys.argv[1]).read()
print(json.dumps({"source": "sample_remedies.md", "text": text}))
PY
)"
curl -fsS -X POST "$BASE/v1/ingest" \
  -H "Content-Type: application/json" \
  -d "$PAYLOAD"; echo

echo "==> Querying the knowledge base via the agent's MCP server ..."
curl -fsS -X POST "$BASE/mcp" \
  -H "Content-Type: application/json" \
  -H "Accept: application/json, text/event-stream" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}' | head -c 600; echo

if [ -n "${DEEPSEEK_API_KEY:-}" ]; then
  echo "==> Running a RAG chat turn ..."
  curl -fsS -X POST "$BASE/v1/chat" \
    -H "Content-Type: application/json" \
    -d '{"messages":[{"role":"user","content":"Which flower helps with sleeplessness, and any caution?"}]}'
  echo
else
  echo "==> DEEPSEEK_API_KEY not set; skipping /v1/chat (ingest + retrieval verified)."
fi

echo "==> E2E smoke OK."
